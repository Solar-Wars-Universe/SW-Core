# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
"""Stopping other nations' shipments, with one set of rules for the bot and the site."""
import logging
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import asyncpg

from repositories import interception_repo, transfer_repo
from services import notification_service

logger = logging.getLogger(__name__)

RELEASE_DELAY = timedelta(hours=1)
NOT_YOURS = "Transfer not found, not intercepted, or you are not the intercepting faction."


async def intercept(faction_id: int, transfer_id: int, fleet_id: Optional[int] = None) -> dict:
    async with interception_repo.get_connection() as conn:
        async with conn.transaction():
            transfer = await interception_repo.lock_in_transit(conn, faction_id, transfer_id)
            if transfer is None:
                raise LookupError("Transfer not found or not in transit.")
            if faction_id in (transfer["from_faction_id"], transfer["to_faction_id"]):
                raise ValueError("You cannot intercept your own transfer.")
            if not transfer["has_cause"]:
                raise ValueError("You must be at war with the sender or receiver, or be blockading them there.")
            world_id = transfer["near_world_id"]
            world_name = await interception_repo.get_world_name(conn, world_id)
            fleet_id = _choose([row["id"] for row in await interception_repo.usable_units_at(conn, faction_id, world_id)], fleet_id, world_name)
            await _run(interception_repo.intercept(conn, transfer_id, fleet_id, world_id))
    try:
        await notification_service.notify_transfer_intercepted(
            transfer["from_faction_id"], transfer_id, transfer["from_world_name"], transfer["to_world_name"], interception_world_id=world_id,
        )
    except Exception:
        logger.exception(f"Transfer {transfer_id} interception notification failed")
    return {"transfer_id": transfer_id, "fleet_id": fleet_id, "interception_world_id": world_id, "interception_world_name": world_name}


async def seize(faction_id: int, transfer_id: int) -> None:
    async with interception_repo.get_connection() as conn:
        async with conn.transaction():
            world_id = await _require_held(conn, faction_id, transfer_id)
            await _run(interception_repo.seize(conn, transfer_id, faction_id, world_id))


async def destroy(faction_id: int, transfer_id: int) -> None:
    async with interception_repo.get_connection() as conn:
        async with conn.transaction():
            await _require_held(conn, faction_id, transfer_id)
            await _run(interception_repo.destroy(conn, transfer_id))


async def release(faction_id: int, transfer_id: int) -> datetime:
    """Always allowed, so cargo is never stuck with a nation whose units have left."""
    new_arrival = datetime.now(timezone.utc) + RELEASE_DELAY
    async with interception_repo.get_connection() as conn:
        async with conn.transaction():
            if await interception_repo.lock_intercepted(conn, faction_id, transfer_id) is None:
                raise LookupError(NOT_YOURS)
            await _run(interception_repo.release(conn, transfer_id, new_arrival))
    return new_arrival


async def list_interceptable(faction_id: int) -> List:
    """Foreign shipments a nation could stop now, with units where they are."""
    ids = await interception_repo.interceptable_ids(faction_id)
    return await transfer_repo.get_pending_transfers_rows("rt.id = ANY($1::int[])", [ids]) if ids else []


def _choose(units: List[int], wanted: Optional[int], world_name: str) -> int:
    if not units:
        raise ValueError(f"You need a unit at {world_name} to intercept this transfer.")
    if wanted is None:
        if len(units) > 1:
            raise ValueError(f"You have several units at {world_name}. Choose one.")
        return units[0]
    if wanted not in units:
        raise ValueError(f"That unit is not at {world_name}, or is out of action.")
    return wanted


async def _require_held(conn, faction_id: int, transfer_id: int) -> int:
    transfer = await interception_repo.lock_intercepted(conn, faction_id, transfer_id)
    if transfer is None:
        raise LookupError(NOT_YOURS)
    world_id = transfer["interception_world_id"]
    if not await interception_repo.usable_units_at(conn, faction_id, world_id):
        world_name = await interception_repo.get_world_name(conn, world_id)
        raise ValueError(f"You no longer have a unit at {world_name} to hold this transfer.")
    return world_id


async def _run(call) -> None:
    try:
        await call
    except asyncpg.exceptions.RaiseError as e:
        raise ValueError(str(e)) from e
