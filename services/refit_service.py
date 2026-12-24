# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import datetime, timedelta, timezone
from typing import Optional

from repositories import fleet_repo
from services.fleet_service import refit_vehicle
from services.national_spirit_service import get_time_factor
from services.vehicle_service import build_days, compute_refit, get_vehicle_definition

REFITTABLE_STATUSES = ('idle', 'defence', 'patrol')


async def plan_refit_all(faction_id: int, vehicle_id: int, old_costs: dict) -> Optional[dict]:
    definition = await get_vehicle_definition(vehicle_id)
    if not definition:
        return None
    cost_deltas, ratio = compute_refit(definition['costs'], old_costs)
    if not cost_deltas:
        return None
    rows = await fleet_repo.get_refit_candidates(faction_id, vehicle_id)
    if not rows:
        return None

    ready = []
    busy = []
    for row in rows:
        unit = {
            'id': row['id'], 'name': row['name'] or f"Unit #{row['faction_fleet_number']}",
            'world_id': row['position'], 'world_name': row['world_name'],
            'status': row['status_name'], 'amount': row['amount'],
        }
        is_ready = row['status_name'].lower() in REFITTABLE_STATUSES and row['moving_to'] is None
        (ready if is_ready else busy).append(unit)

    vehicle_count = sum(u['amount'] for u in ready)
    time_factor = await get_time_factor(faction_id, 'build_time')
    return {
        'faction_id': faction_id, 'vehicle_id': vehicle_id, 'old_costs': dict(old_costs),
        'cost_deltas': cost_deltas, 'days': build_days(definition['length']) * 0.75 * ratio * time_factor,
        'length': definition['length'], 'ready': ready, 'busy': busy, 'vehicle_count': vehicle_count,
        'charged': {d['name']: d['amount'] * vehicle_count for d in cost_deltas if d['amount'] > 0},
        'credited': {d['name']: -d['amount'] * vehicle_count for d in cost_deltas if d['amount'] < 0},
    }


async def execute_refit_all(plan: dict) -> dict:
    completion = datetime.now(timezone.utc) + timedelta(days=plan['days'])
    ordered = []
    skipped = [{'unit': unit, 'reason': f"busy ({unit['status']})"} for unit in plan['busy']]
    for unit in plan['ready']:
        try:
            await refit_vehicle(
                plan['faction_id'], unit['id'], plan['vehicle_id'], unit['amount'], unit['world_id'],
                max(1, int(plan['length'] * unit['amount'])), completion, plan['cost_deltas']
            )
        except ValueError as e:
            reason = "not enough resources" if 'RESOURCE_INSUFFICIENT' in str(e) else str(e)
            skipped.append({'unit': unit, 'reason': reason})
            continue
        ordered.append(unit)
    return {'ordered': ordered, 'skipped': skipped, 'completion': completion}
