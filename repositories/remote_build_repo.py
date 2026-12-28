# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from repositories import fleet_repo
from database.db_manager import db


async def get_factory_world_ids(faction_id: int, building_name: str) -> list:
    rows = await db.fetch("""
        SELECT DISTINCT fwb.world_id
        FROM faction_world_buildings fwb
        JOIN buildings b ON b.id = fwb.building_id
        WHERE fwb.faction_id = $1 AND b.name = $2
    """, faction_id, building_name)
    return [row['world_id'] for row in rows]


async def add_waiting(fleet_id: int, world_id: int, vehicle_id: int, amount: int) -> None:
    await db.execute(
        "INSERT INTO remote_builds (fleet_id, world_id, vehicle_id, amount) VALUES ($1, $2, $3, $4)",
        fleet_id, world_id, vehicle_id, amount
    )


async def get_waiting(world_id: int) -> list:
    return await db.fetch("""
        SELECT rb.fleet_id, rb.world_id, rb.vehicle_id, rb.amount, f.faction_id,
               (f.position = rb.world_id AND f.moving_to IS NULL) AS is_in_place
        FROM remote_builds rb
        JOIN fleets f ON f.id = rb.fleet_id
        WHERE rb.world_id = $1
        ORDER BY rb.created_at
    """, world_id)


async def delete_abandoned(faction_id: int, max_age_days: int) -> None:
    await db.execute("""
        DELETE FROM fleets f
        USING remote_builds rb
        WHERE rb.fleet_id = f.id AND f.faction_id = $1
          AND rb.created_at < now() - make_interval(days => $2)
          AND NOT EXISTS (SELECT 1 FROM fleet_vehicles fv WHERE fv.fleet_id = f.id AND fv.amount > 0)
          AND NOT EXISTS (SELECT 1 FROM vehicle_construction vc WHERE vc.fleet_id = f.id)
          AND NOT EXISTS (
              SELECT 1 FROM resource_transfers t
              JOIN transfer_statuses s ON s.id = t.status_id
              WHERE t.to_faction_id = $1 AND t.to_world_id = rb.world_id AND s.name = 'in_transit'
          )
    """, faction_id, max_age_days)


async def delete_waiting(fleet_id: int) -> None:
    await db.execute("DELETE FROM remote_builds WHERE fleet_id = $1", fleet_id)


async def start_waiting(row, factory_space: int, completion, costs_json: str):
    async with db.get_connection() as conn:
        async with conn.transaction():
            claimed = await conn.fetchval(
                "DELETE FROM remote_builds WHERE fleet_id = $1 RETURNING fleet_id", row['fleet_id']
            )
            if claimed is None:
                return None
            order = await fleet_repo.buy_vehicle_on(
                conn, row['faction_id'], row['world_id'], row['fleet_id'], row['vehicle_id'], row['amount'],
                factory_space, completion, costs_json
            )
            return order['order_id']


async def get_departure(fleet_id: int):
    return await db.fetchrow("""
        SELECT f.faction_id, f.position AS world_id, w.name AS world_name,
               COALESCE(t.moving_to, t.position) AS target_world_id, tw.name AS target_world_name
        FROM fleets f
        JOIN fleets t ON t.id = f.merge_into_fleet_id
        JOIN fleet_status s ON s.id = t.status_id
        JOIN worlds w ON w.id = f.position
        JOIN worlds tw ON tw.id = COALESCE(t.moving_to, t.position)
        WHERE f.id = $1 AND f.moving_to IS NULL AND LOWER(s.name) <> 'debris'
          AND EXISTS (SELECT 1 FROM fleet_vehicles fv WHERE fv.fleet_id = f.id AND fv.amount > 0)
          AND NOT EXISTS (SELECT 1 FROM vehicle_construction vc WHERE vc.fleet_id = f.id)
    """, fleet_id)
