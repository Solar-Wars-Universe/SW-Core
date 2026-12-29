# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
import json

from database.db_manager import db


def get_connection():
    return db.get_connection()


async def lock_wreck(conn, fleet_id: int):
    """The world a wreck lies at, held so that only one nation can empty it."""
    return await conn.fetchrow(
        """
        SELECT f.position AS world_id, w.name AS world_name
        FROM fleets f JOIN fleet_status fs ON fs.id = f.status_id JOIN worlds w ON w.id = f.position
        WHERE f.id = $1 AND LOWER(fs.name) = 'debris' FOR UPDATE OF f
        """,
        fleet_id,
    )


async def empty_wreck(conn, faction_id: int, fleet_id: int) -> dict:
    result = await conn.fetchval("SELECT sp_salvage_fleet($1, $2)", faction_id, fleet_id)
    return json.loads(result) if isinstance(result, str) else dict(result)


async def add_resources(conn, faction_id: int, world_id: int, resources: dict) -> None:
    rows = [{"name": name, "amount": amount} for name, amount in resources.items()]
    await conn.execute("SELECT sp_add_resources($1, $2, $3::jsonb)", faction_id, world_id, json.dumps(rows))
