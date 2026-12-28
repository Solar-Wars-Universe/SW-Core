# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
import random

import asyncpg

from repositories import interception_repo, salvage_repo

MOST_RECOVERED = 10


async def salvage_wreck(faction_id: int, debris_fleet_id: int) -> dict:
    """Empties a wreck for up to a tenth of what its vehicles cost, which may come to nothing."""
    async with salvage_repo.get_connection() as conn:
        async with conn.transaction():
            wreck = await salvage_repo.lock_wreck(conn, debris_fleet_id)
            if wreck is None:
                raise LookupError("Debris not found. It may have been salvaged already.")
            if not await interception_repo.usable_units_at(conn, faction_id, wreck["world_id"]):
                raise ValueError(f"You need a unit at {wreck['world_name']} to salvage this debris.")
            try:
                costs = (await salvage_repo.empty_wreck(conn, faction_id, debris_fleet_id))["costs"]
                found = {name: random.randint(0, int(worth) // MOST_RECOVERED) for name, worth in costs.items()}
                salvaged = {name: amount for name, amount in found.items() if amount > 0}
                if salvaged:
                    await salvage_repo.add_resources(conn, faction_id, wreck["world_id"], salvaged)
            except asyncpg.exceptions.RaiseError as e:
                raise ValueError(str(e)) from e
    return {"world_id": wreck["world_id"], "world_name": wreck["world_name"], "salvaged": salvaged}
