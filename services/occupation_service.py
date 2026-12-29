"""Land taken in a war stays its owner's until the war ends. Then the winners keep what they hold, at the usual price."""

import logging

from database.db_manager import db
from repositories import occupation_repo

logger = logging.getLogger(__name__)

CONQUEST_INFLUENCE = 10


async def end_war(war_id: int, faction_id: int, sides: dict[int, str], winning_sides: list[str]) -> list[dict]:
    """
    Ends a war and hands land held by the winners over to them, as far as their Influence reaches, the first taken
    first. The rest goes back to its owners. All of it happens, or none.
    :param sides: the side each nation is on
    """
    await db._ensure_connected()
    async with db.get_connection() as conn:
        async with conn.transaction():
            if not await occupation_repo.hold_war(conn, war_id):
                raise ValueError(f"War #{war_id} is already over.")
            taken = await occupation_repo.take_occupied(conn, war_id) if await occupation_repo.is_ready(conn) else []
            annexed = [
                handed_over for land in taken
                if sides.get(land["occupier_id"]) in winning_sides and sides.get(land["owner_id"]) not in winning_sides
                if (handed_over := await _hand_over(conn, land))
            ]
            await occupation_repo.end_war(conn, war_id, faction_id)
    return annexed


async def _hand_over(conn, land: dict) -> dict | None:
    winner_id, loser_id, world_id = land["occupier_id"], land["owner_id"], land["world_id"]
    affordable = await occupation_repo.get_influence(conn, winner_id) // CONQUEST_INFLUENCE
    hexes = min(len(land["cells"]), await occupation_repo.get_territory(conn, world_id, loser_id), affordable)
    if hexes < 1:
        return None
    influence = await occupation_repo.conquer(conn, winner_id, loser_id, world_id, hexes)
    return {**land, "cells": land["cells"][:hexes], "influence": int(influence)}


async def announce(annexed: list[dict]) -> None:
    """The maps are painted by hand, so whoever paints them has to hear which hexes changed owner."""
    for taken in annexed:
        winner = await occupation_repo.get_nation(taken["occupier_id"])
        loser = await occupation_repo.get_nation(taken["owner_id"])
        try:
            await occupation_repo.announce(taken["occupier_id"], {
                "faction": winner["name"], "color": winner["color"], "from": loser["name"], "world": taken["world_name"],
                "hexes": len(taken["cells"]), "cells": taken["cells"], "influence": taken["influence"],
            })
        except Exception as error:
            logger.error(f"{winner['name']} annexed {taken['cells']} on {taken['world_name']}, but it was not announced: {error}")


async def withdraw(war_id: int, faction_id: int) -> None:
    """A nation that leaves a war gives back what it holds and gets back what it lost."""
    if await occupation_repo.is_ready():
        await occupation_repo.give_back(war_id, faction_id)
