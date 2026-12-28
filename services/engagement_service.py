# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
import logging
from typing import List, Optional

import asyncpg

from dtos.battle_result import BattleResult
from repositories import battle_repo, engagement_repo
from services import notification_service

logger = logging.getLogger(__name__)

NOT_READY = "Engagements are not ready yet. Try again later."
RESULT_WAITING = "A result is waiting for an answer."
OUT_OF_ACTION = {"debris", "mothballed", "travelling"}


async def is_ready() -> bool:
    return await engagement_repo.is_ready()


async def require_ready() -> None:
    if not await is_ready():
        raise ValueError(NOT_READY)


async def require_war(faction_id: int, foe_id: int) -> None:
    async with engagement_repo.get_connection() as conn:
        if await engagement_repo.find_war(conn, faction_id, foe_id) is None:
            raise ValueError("You are not at war with them.")


async def engage(fleet_id: int, target_id: int) -> int:
    await require_ready()
    async with engagement_repo.get_connection() as conn:
        async with conn.transaction():
            fleets = await engagement_repo.lock_fleets(conn, [fleet_id, target_id])
            if len(fleets) < 2:
                raise LookupError("Unit not found.")
            unit, target = fleets[fleet_id], fleets[target_id]
            if unit["moving_to"] or unit["status"] in OUT_OF_ACTION:
                raise ValueError("This unit cannot fight now.")
            if target["moving_to"] or target["status"] in OUT_OF_ACTION or unit["position"] != target["position"]:
                raise ValueError("The enemy is not there.")
            battle = await engagement_repo.find_battle(conn, target_id)
            own_battle = await engagement_repo.find_battle(conn, fleet_id)
            if own_battle:
                if battle and battle["id"] == own_battle["id"]:
                    return battle["id"]
                raise ValueError("This unit is already fighting.")
            war = await engagement_repo.find_war(conn, unit["faction_id"], target["faction_id"], battle["war_id"] if battle else None)
            if war is None:
                raise ValueError("The enemy is fighting in another war." if battle else "You are not at war with them.")
            if battle:
                await engagement_repo.join_battle(conn, battle["id"], fleet_id, war["side"])
                return battle["id"]
            battle_id = await engagement_repo.open_battle(conn, war["war_id"], fleet_id, war["side"], unit["position"])
            await engagement_repo.join_battle(conn, battle_id, target_id, war["foe_side"])
            return battle_id


async def carry_out_orders() -> None:
    """Units that arrived where they were sent to engage somebody do so. An enemy that is gone is let go."""
    if not await engagement_repo.is_ready():
        return
    for order in await engagement_repo.take_arrived_orders():
        if order["position"] != order["world_id"]:
            continue
        try:
            await engage(order["fleet_id"], order["target_id"])
        except (ValueError, LookupError) as e:
            logger.info(f"Fleet {order['fleet_id']} could not engage fleet {order['target_id']}: {e}")


async def order_on_arrival(fleet_id: int, target_id: int, world_id: int) -> None:
    await require_ready()
    await engagement_repo.save_order(fleet_id, target_id, world_id)
    await carry_out_orders()


def _side_of(participants: list, faction_id: int) -> str:
    side = next((row["side"] for row in participants if row["faction_id"] == faction_id), None)
    if side is None:
        raise PermissionError("Your nation has no unit in this battle.")
    return side


async def _lock(conn, battle_id: int):
    battle = await engagement_repo.lock_battle(conn, battle_id)
    if battle is None:
        raise LookupError("Battle not found.")
    return battle


async def enter_result(battle_id: int, faction_id: int, holder_side: Optional[str], damage: dict) -> None:
    await require_ready()
    async with engagement_repo.get_connection() as conn:
        async with conn.transaction():
            battle = await _lock(conn, battle_id)
            participants = await engagement_repo.get_participants(conn, battle_id)
            side = _side_of(participants, faction_id)
            sides = {row["side"] for row in participants}
            if len(sides) < 2:
                raise ValueError("Nobody is left to confirm a result. End the battle instead.")
            if holder_side is not None and holder_side not in sides:
                raise ValueError("That side is not in this battle.")
            health = {row["fleet_id"]: row["health"] for row in participants}
            for fleet_id, amount in damage.items():
                if fleet_id not in health:
                    raise ValueError("One of these units is not in this battle.")
                if amount < 0 or amount > health[fleet_id]:
                    raise ValueError("A unit cannot lose more health than it has.")
            lost = {fleet_id: amount for fleet_id, amount in damage.items() if amount}
            if await engagement_repo.insert_result(conn, battle, faction_id, side, holder_side, lost) is None:
                raise ValueError(RESULT_WAITING)
    foes = {row["faction_id"] for row in participants if row["side"] != side}
    await _notify(battle_id, foes, "Battle Result Entered", "Accept or dispute it with `/battle answer`.")


async def answer_result(battle_id: int, faction_id: int, accept: bool) -> None:
    await require_ready()
    try:
        async with engagement_repo.get_connection() as conn:
            async with conn.transaction():
                await _lock(conn, battle_id)
                result = await engagement_repo.get_pending(conn, battle_id)
                if result is None:
                    raise ValueError("There is no result to answer.")
                participants = await engagement_repo.get_participants(conn, battle_id)
                if _side_of(participants, faction_id) == result.proposer_side:
                    raise PermissionError("The other side has to answer this result.")
                if not accept:
                    await engagement_repo.close_result(conn, result.id, "disputed")
                else:
                    sides = {row["fleet_id"]: row["side"] for row in participants}
                    await engagement_repo.close_result(conn, result.id, "accepted", sides)
                    await engagement_repo.end_battle(conn, battle_id, faction_id)
                    for fleet_id, amount in sorted(result.damage.items()):
                        if fleet_id in sides:
                            await engagement_repo.damage_fleet(conn, fleet_id, amount)
    except asyncpg.exceptions.DeadlockDetectedError as e:
        raise ValueError("The battle was changing at that moment. Try again.") from e
    friends = {row["faction_id"] for row in participants if row["side"] == result.proposer_side}
    if accept:
        await _notify(battle_id, friends, "Battle Result Accepted", "The battle is over.")
    else:
        await _notify(battle_id, friends, "Battle Result Disputed", "The battle goes on.")


async def withdraw_result(battle_id: int, faction_id: int) -> None:
    await require_ready()
    async with engagement_repo.get_connection() as conn:
        async with conn.transaction():
            await _lock(conn, battle_id)
            result = await engagement_repo.get_pending(conn, battle_id)
            if result is None:
                raise ValueError("There is no result to withdraw.")
            if result.proposer_id != faction_id:
                raise PermissionError("Only the nation that entered the result can withdraw it.")
            await engagement_repo.close_result(conn, result.id, "withdrawn")


async def get_result(battle_id: int) -> Optional[BattleResult]:
    """The last result entered for a battle that is still going on."""
    if not await engagement_repo.is_ready():
        return None
    result = await engagement_repo.get_latest(battle_id)
    return result if result and result.status in ("pending", "disputed") else None


async def get_position(fleet_id: int) -> Optional[int]:
    return await engagement_repo.get_position(fleet_id)


async def get_battle_of(fleet_id: int) -> Optional[int]:
    return await engagement_repo.get_battle_of(fleet_id)


async def list_units(battle_id: int) -> list:
    return await engagement_repo.list_units(battle_id)


async def list_waiting_for(faction_id: int) -> List[dict]:
    if not await engagement_repo.is_ready():
        return []
    return await engagement_repo.list_waiting_for(faction_id)


async def _notify(battle_id: int, faction_ids: set, title: str, description: str) -> None:
    try:
        battle = await battle_repo.get_battle(battle_id)
        where = f"Battle #{battle_id}" + (f" at {battle.world_name}" if battle else "")
        await notification_service.notify_battle_result(sorted(faction_ids), title, f"{where}. {description}")
    except Exception as e:
        logger.warning(f"Result notification failed for battle {battle_id}: {e}")
