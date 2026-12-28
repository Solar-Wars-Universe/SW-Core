# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
from typing import Optional

from database.db_manager import db

# A unit that is out of action can neither stop a shipment nor hold one.
USABLE_UNIT = "f.moving_to IS NULL AND LOWER(fs.name) NOT IN ('debris', 'mothballed', 'travelling')"

# Shipments are stopped at the end of their way they are nearest to.
NEAR_WORLD = """
    CASE WHEN now() < rt.start_time + (rt.arrival_time - rt.start_time) / 2 THEN rt.from_world_id ELSE rt.to_world_id END
"""

# War with either side of the shipment, or a blockade of one's own there against either.
CAUSE = f"""
    EXISTS (
        SELECT 1 FROM war_participants mine
        JOIN war_participants foe ON foe.war_id = mine.war_id AND foe.side <> mine.side
        WHERE mine.faction_id = $1 AND foe.faction_id IN (rt.from_faction_id, rt.to_faction_id)
    ) OR EXISTS (
        SELECT 1 FROM blockades b
        JOIN blockade_targets bt ON bt.blockade_id = b.id
        JOIN blockade_fleets bf ON bf.blockade_id = b.id
        JOIN fleets held ON held.id = bf.fleet_id
        WHERE b.world_id = {NEAR_WORLD} AND held.faction_id = $1
          AND bt.faction_id IN (rt.from_faction_id, rt.to_faction_id)
    )
"""


def get_connection():
    return db.get_connection()


async def lock_in_transit(conn, faction_id: int, transfer_id: int):
    return await conn.fetchrow(
        f"""
        SELECT rt.id, rt.from_faction_id, rt.to_faction_id, rt.escort_fleet_id,
               fw.name AS from_world_name, tw.name AS to_world_name,
               {NEAR_WORLD} AS near_world_id, ({CAUSE}) AS has_cause
        FROM resource_transfers rt
        JOIN transfer_statuses ts ON ts.id = rt.status_id
        JOIN worlds fw ON fw.id = rt.from_world_id
        JOIN worlds tw ON tw.id = rt.to_world_id
        WHERE rt.id = $2 AND ts.name = 'in_transit' AND rt.arrival_time > now()
        FOR UPDATE OF rt
        """,
        faction_id, transfer_id,
    )


async def lock_intercepted(conn, faction_id: int, transfer_id: int):
    return await conn.fetchrow(
        """
        SELECT rt.id, rt.interception_world_id
        FROM resource_transfers rt JOIN transfer_statuses ts ON ts.id = rt.status_id
        WHERE rt.id = $2 AND ts.name = 'intercepted' AND rt.intercepting_faction_id = $1
        FOR UPDATE OF rt
        """,
        faction_id, transfer_id,
    )


async def usable_units_at(conn, faction_id: int, world_id: int) -> list:
    return await conn.fetch(
        f"""
        SELECT f.id FROM fleets f JOIN fleet_status fs ON fs.id = f.status_id
        WHERE f.faction_id = $1 AND f.position = $2 AND {USABLE_UNIT}
        ORDER BY f.faction_fleet_number FOR UPDATE OF f
        """,
        faction_id, world_id,
    )


async def get_world_name(conn, world_id: int) -> Optional[str]:
    return await conn.fetchval("SELECT name FROM worlds WHERE id = $1", world_id)


async def intercept(conn, transfer_id: int, fleet_id: int, world_id: int) -> None:
    await conn.execute("SELECT sp_intercept_transfer($1, $2, $3)", transfer_id, fleet_id, world_id)


async def seize(conn, transfer_id: int, faction_id: int, world_id: int) -> None:
    await conn.execute("SELECT sp_seize_transfer($1, $2, $3)", transfer_id, faction_id, world_id)


async def destroy(conn, transfer_id: int) -> None:
    await conn.execute("SELECT sp_destroy_transfer($1)", transfer_id)


async def release(conn, transfer_id: int, new_arrival) -> None:
    await conn.execute("SELECT sp_release_transfer($1, $2)", transfer_id, new_arrival)
    # Otherwise the shipment would go on showing as one its former holder has stopped.
    await conn.execute(
        "UPDATE resource_transfers SET intercepting_faction_id = NULL, interception_world_id = NULL, interception_time = NULL WHERE id = $1",
        transfer_id,
    )


async def interceptable_ids(faction_id: int) -> list[int]:
    rows = await db.fetch(
        f"""
        SELECT rt.id FROM resource_transfers rt
        JOIN transfer_statuses ts ON ts.id = rt.status_id
        WHERE ts.name = 'in_transit' AND rt.arrival_time > now()
          AND $1 NOT IN (rt.from_faction_id, rt.to_faction_id)
          AND EXISTS (
              SELECT 1 FROM fleets f JOIN fleet_status fs ON fs.id = f.status_id
              WHERE f.faction_id = $1 AND f.position = {NEAR_WORLD} AND {USABLE_UNIT}
          )
          AND ({CAUSE})
        """,
        faction_id,
    )
    return [row["id"] for row in rows]
