# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import json
from typing import List, Optional

from database.db_manager import FLEET_STOCK, NATION_STOCK, db, take_turn
from dtos.refit import VehicleBatch

UNKNOWN_PRICE = 'unknown'


def get_connection():
    return db.get_connection()


async def lock_vehicles(conn, faction_id: int, fleet_id: int, vehicle_id: int) -> Optional[dict]:
    """Holds the unit's vehicles and the design's price still until the transaction ends."""
    await conn.execute("SELECT 1 FROM vehicles WHERE id = $1 FOR SHARE", vehicle_id)
    row = await conn.fetchrow("""
        SELECT fv.amount, f.position, f.moving_to, fs.name AS status_name
        FROM fleet_vehicles fv
        JOIN fleets f ON f.id = fv.fleet_id
        JOIN fleet_status fs ON fs.id = f.status_id
        WHERE f.faction_id = $1 AND fv.fleet_id = $2 AND fv.vehicle_id = $3
        FOR UPDATE OF fv, f
    """, faction_id, fleet_id, vehicle_id)
    return dict(row) if row else None


async def get_unit_costs(vehicle_id: int, conn=None) -> dict:
    rows = await (conn or db).fetch("""
        SELECT r.name, vc.amount FROM vehicle_costs vc JOIN resources r ON r.id = vc.resource_id
        WHERE vc.vehicle_id = $1
    """, vehicle_id)
    return {row['name']: int(row['amount']) for row in rows}


async def get_batches(fleet_id: int, vehicle_id: int, conn=None) -> List[VehicleBatch]:
    rows = await (conn or db).fetch("""
        SELECT unit_costs, amount FROM vehicle_batches
        WHERE fleet_id = $1 AND vehicle_id = $2 ORDER BY unit_costs
    """, fleet_id, vehicle_id)
    return [VehicleBatch(unit_costs=json.loads(row['unit_costs']), amount=row['amount']) for row in rows]


async def get_replaced_prices(vehicle_id: int, limit: int = 5) -> List[dict]:
    rows = await db.fetch("""
        SELECT unit_costs FROM vehicle_price_history WHERE vehicle_id = $1 ORDER BY id DESC LIMIT $2
    """, vehicle_id, limit)
    return [json.loads(row['unit_costs']) for row in rows]


async def order_refit(conn, faction_id: int, fleet_id: int, vehicle_id: int, amount: int, world_id: int,
                      factory_space: int, completion, cost_deltas: list, old_costs: Optional[dict], new_costs: dict) -> int:
    """`old_costs` picks the vehicles by the price on record; None takes those without one."""
    await take_turn(conn, (NATION_STOCK, faction_id), (FLEET_STOCK, fleet_id))
    taken = UNKNOWN_PRICE if old_costs is None else json.dumps(old_costs)
    await conn.execute(
        "SELECT set_config('sw.refit_costs', $1, true), set_config('sw.unit_costs', $2, true)",
        taken, json.dumps(new_costs)
    )
    return await conn.fetchval(
        "SELECT sp_refit_vehicle($1,$2,$3,$4,$5,$6,$7,$8::jsonb)",
        faction_id, fleet_id, vehicle_id, amount, world_id, factory_space, completion, json.dumps(cost_deltas)
    )
