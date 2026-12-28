# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

import asyncpg

from dtos.refit import RefitLot, RefitPlan, VehicleBatch
from repositories import fleet_repo, refit_repo
from services import spend_service
from services.national_spirit_service import get_time_factor
from services.vehicle_service import build_days, compute_refit, get_vehicle_definition
from utils.economy_errors import InsufficientResources, economy_error

REFITTABLE_STATUSES = ('idle', 'defence', 'patrol')
REFIT_TIME_SHARE = 0.75
NOT_SET_UP = "Refits are not available yet."


def plan_refit(total: int, batches: List[VehicleBatch], new_costs: dict, base_days: float,
               amount: Optional[int] = None, typed_costs: Optional[dict] = None) -> RefitPlan:
    """What refitting `amount` vehicles takes, or all that can be refitted.

    Each vehicle is measured against the price it was built or last refitted at. With `typed_costs`, which only staff
    may give, the vehicles without a price on record are refitted instead.
    """
    if not new_costs:
        raise ValueError("This design has no price.")
    outdated = [batch for batch in batches if batch.unit_costs != new_costs]
    unpriced = total - sum(batch.amount for batch in batches)
    plan = RefitPlan(lots=[], outdated=sum(batch.amount for batch in outdated), unpriced=unpriced)
    if typed_costs is not None:
        sources = [(None, typed_costs, unpriced)]
    else:
        sources = [(batch.unit_costs, batch.unit_costs, batch.amount) for batch in outdated]
    available = sum(count for _, _, count in sources)
    left = available if amount is None else amount
    if amount is not None and amount < 1:
        raise ValueError("Amount must be at least 1.")
    if left > available:
        raise ValueError(_shortage(available, plan, typed_costs is not None))

    for recorded, old_costs, count in sources:
        taken = min(left, count)
        if taken == 0:
            continue
        left -= taken
        cost_deltas, ratio = compute_refit(new_costs, old_costs)
        plan.lots.append(RefitLot(recorded, taken, cost_deltas, base_days * REFIT_TIME_SHARE * ratio))
        for delta in cost_deltas:
            side = plan.charged if delta['amount'] > 0 else plan.credited
            side[delta['name']] = side.get(delta['name'], 0) + abs(delta['amount']) * taken
    return plan


def _shortage(available: int, plan: RefitPlan, is_typed: bool) -> str:
    if is_typed:
        return f"Only {available:,} have no price on record." if available else "All of these vehicles have a price on record."
    if available:
        return f"Only {available:,} of these vehicles can be refitted."
    if plan.unpriced:
        return "These vehicles have no price on record. Ask staff to refit them."
    return "These vehicles already match the design."


async def _base_days(faction_id: int, definition: dict) -> float:
    return build_days(definition['length']) * await get_time_factor(faction_id, 'build_time')


async def _definition(vehicle_id: int) -> dict:
    definition = await get_vehicle_definition(vehicle_id)
    if not definition:
        raise LookupError("Vehicle not found.")
    return definition


async def quote_refit(faction_id: int, fleet_id: int, vehicle_id: int, amount: Optional[int] = None) -> RefitPlan:
    definition = await _definition(vehicle_id)
    total = next((row['amount'] for row in await fleet_repo.get_fleet_vehicles_rows(fleet_id)
                  if row['vehicle_id'] == vehicle_id), 0)
    if not total:
        raise LookupError("Vehicle not found in unit.")
    try:
        batches = await refit_repo.get_batches(fleet_id, vehicle_id)
    except asyncpg.exceptions.UndefinedTableError as error:
        raise ValueError(NOT_SET_UP) from error
    return plan_refit(total, batches, definition['costs'], await _base_days(faction_id, definition), amount)


async def get_replaced_prices(vehicle_id: int) -> List[dict]:
    try:
        return await refit_repo.get_replaced_prices(vehicle_id)
    except asyncpg.exceptions.UndefinedTableError as error:
        raise ValueError(NOT_SET_UP) from error


async def order_refit(faction_id: int, fleet_id: int, vehicle_id: int, amount: Optional[int] = None,
                      world_id: Optional[int] = None, typed_costs: Optional[dict] = None,
                      expected: Optional[Tuple[dict, dict]] = None) -> dict:
    """Refits vehicles, paid on `world_id` or where the unit stands. `typed_costs` must come from staff.

    `expected` is what the player was shown to pay and to get back; nothing is ordered if the price has changed since.
    """
    from services.event_queue import event_queue

    definition = await _definition(vehicle_id)
    base_days = await _base_days(faction_id, definition)
    now = datetime.now(timezone.utc)
    orders = []
    plan = None
    try:
        async with refit_repo.get_connection() as conn:
            async with conn.transaction():
                unit = await refit_repo.lock_vehicles(conn, faction_id, fleet_id, vehicle_id)
                if not unit:
                    raise LookupError("Vehicle not found in unit.")
                if unit['status_name'].lower() not in REFITTABLE_STATUSES or unit['moving_to'] is not None:
                    raise ValueError(f"The unit cannot refit while its status is {unit['status_name']}.")
                new_costs = await refit_repo.get_unit_costs(vehicle_id, conn)
                batches = await refit_repo.get_batches(fleet_id, vehicle_id, conn)
                plan = plan_refit(unit['amount'], batches, new_costs, base_days, amount, typed_costs)
                if not plan.lots:
                    raise ValueError(_shortage(0, plan, typed_costs is not None))
                if expected and (plan.charged, plan.credited) != expected:
                    raise ValueError("The price has changed. Check it and try again.")
                for lot in plan.lots:
                    completion = now + timedelta(days=lot.days)
                    order_id = await refit_repo.order_refit(
                        conn, faction_id, fleet_id, vehicle_id, lot.amount, world_id or unit['position'],
                        max(1, int(definition['length'] * lot.amount)), completion, lot.cost_deltas,
                        lot.old_costs, new_costs
                    )
                    orders.append((order_id, completion, lot.amount))
    except asyncpg.exceptions.UndefinedTableError as error:
        raise ValueError(NOT_SET_UP) from error
    except asyncpg.exceptions.RaiseError as error:
        if 'REFIT_PRICE_CHANGED' in str(error):
            raise ValueError("The unit's vehicles have changed. Check the price and try again.") from error
        raise economy_error(error, plan.charged if plan else {}) from error

    for order_id, completion, count in orders:
        await event_queue.push(completion, 'construction_complete', {
            'order_id': order_id, 'fleet_id': fleet_id, 'vehicle_id': vehicle_id, 'quantity': count
        })
    await spend_service.record_spend(faction_id, plan.charged, spend_service.SPEND)
    await spend_service.record_spend(faction_id, plan.credited, spend_service.REFUND)
    return {
        'order_ids': [order_id for order_id, _, _ in orders],
        'completion': max(completion for _, completion, _ in orders),
        'plan': plan,
    }


async def plan_refit_all(faction_id: int, vehicle_id: int) -> Optional[dict]:
    """Every unit of the nation that holds outdated vehicles of a design. None if there is nothing to refit."""
    ready = []
    busy = []
    unpriced = 0
    charged: dict = {}
    credited: dict = {}
    days = 0.0
    for row in await fleet_repo.get_refit_candidates(faction_id, vehicle_id):
        plan = await quote_refit(faction_id, row['id'], vehicle_id)
        unpriced += plan.unpriced
        if not plan.lots:
            continue
        unit = {
            'id': row['id'], 'name': row['name'] or f"Unit #{row['faction_fleet_number']}",
            'world_name': row['world_name'], 'status': row['status_name'], 'amount': plan.amount,
        }
        if row['status_name'].lower() not in REFITTABLE_STATUSES or row['moving_to'] is not None:
            busy.append(unit)
            continue
        ready.append(unit)
        days = max(days, plan.days)
        for totals, part in ((charged, plan.charged), (credited, plan.credited)):
            for name, value in part.items():
                totals[name] = totals.get(name, 0) + value
    if not ready and not busy and not unpriced:
        return None
    return {
        'faction_id': faction_id, 'vehicle_id': vehicle_id, 'days': days, 'ready': ready, 'busy': busy,
        'unpriced': unpriced, 'vehicle_count': sum(unit['amount'] for unit in ready),
        'charged': charged, 'credited': credited,
    }


async def execute_refit_all(plan: dict) -> dict:
    ordered = []
    skipped = [{'unit': unit, 'reason': f"busy ({unit['status']})"} for unit in plan['busy']]
    completion = None
    for unit in plan['ready']:
        try:
            order = await order_refit(plan['faction_id'], unit['id'], plan['vehicle_id'], unit['amount'])
        except (ValueError, LookupError) as e:
            reason = "not enough resources" if isinstance(e, InsufficientResources) else str(e)
            skipped.append({'unit': unit, 'reason': reason})
            continue
        ordered.append(unit)
        completion = max(completion, order['completion']) if completion else order['completion']
    return {'ordered': ordered, 'skipped': skipped, 'completion': completion}
