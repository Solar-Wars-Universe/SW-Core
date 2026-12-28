# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import json
import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Optional

import asyncpg

from database.static_cache import static_cache
from repositories import fleet_repo, remote_build_repo
from services import fleet_service, spend_service, supply_service
from services.event_queue import event_queue
from services.national_spirit_service import get_time_factor
from services.travel_time_service import calculate_faction_travel_time
from services.vehicle_service import build_days, get_vehicle_definition

logger = logging.getLogger(__name__)

LARGE_VEHICLE_LENGTH = 1000


def factory_runs(space: float, capacity: int, used: int, is_large: bool) -> int:
    """How many build times the order takes. 0 when the factories cannot take it now."""
    free = capacity - used
    if free <= 0:
        return 0
    if space <= free:
        return 1
    return math.ceil(space / capacity) if is_large else 0


ABANDONED_AFTER_DAYS = 14


async def _build_time(faction_id: int, world_id: int, length: float, amount: int) -> Optional[timedelta]:
    is_large = length > LARGE_VEHICLE_LENGTH
    capacity, used = await fleet_service.get_factory_info(world_id, faction_id, is_large)
    runs = factory_runs(length * amount, capacity, used, is_large)
    if not runs:
        return None
    return timedelta(days=build_days(length) * runs * await get_time_factor(faction_id, 'build_time'))


async def _plan_at(faction_id: int, world: dict, target_world: dict, vehicle: dict, amount: int) -> Optional[dict]:
    build_time = await _build_time(faction_id, world['id'], vehicle['length'], amount)
    if build_time is None:
        return None
    now = datetime.now(timezone.utc)
    costs = {name: cost * amount for name, cost in vehicle['costs'].items()}
    survey = await supply_service.survey_supply(faction_id, world, costs)
    supply = None if survey['lacking'] else await supply_service.plan_supply(faction_id, world, costs, survey)
    waits = [s['travel_time'] for s in supply['shipments']] if supply else []
    if survey['arrival']:
        waits.append(max(survey['arrival'] - now, timedelta(0)))
    supply_time = max(waits, default=timedelta(0))
    convoy_time = await calculate_faction_travel_time(world['name'], target_world['name'], faction_id, now)
    return {
        'world': world, 'costs': costs, 'lacking': survey['lacking'], 'supply': supply,
        'is_waiting': bool(survey['short']), 'supply_time': supply_time, 'build_time': build_time,
        'convoy_time': convoy_time, 'total_time': supply_time + build_time + convoy_time,
    }


async def plan_remote_build(faction_id: int, target_world: dict, vehicle: dict, amount: int,
                            world_id: Optional[int] = None) -> Optional[dict]:
    """The quickest world to build on. A plan with 'lacking' cannot be paid for on any world."""
    is_large = vehicle['length'] > LARGE_VEHICLE_LENGTH
    if world_id is None:
        world_ids = await remote_build_repo.get_factory_world_ids(faction_id, 'Mega Factory' if is_large else 'Factory')
    else:
        world_ids = [world_id]
    plans = []
    for candidate in world_ids:
        world = static_cache.get_world_by_id(candidate)
        if not world or candidate == target_world['id']:
            continue
        plan = await _plan_at(faction_id, world, target_world, vehicle, amount)
        if plan:
            plans.append(plan)
    return min(plans, key=lambda p: (bool(p['lacking']), p['total_time'], p['world']['id']), default=None)


def _costs_list(costs: dict) -> list:
    return [{'name': name, 'amount': amount} for name, amount in costs.items()]


async def start_remote_build(faction_id: int, target_unit, target_world: dict, vehicle: dict, amount: int,
                             world_id: int) -> dict:
    plan = await plan_remote_build(faction_id, target_world, vehicle, amount, world_id)
    if plan is None:
        raise ValueError("The factories there are no longer free.")
    if plan['lacking']:
        raise ValueError("The resources for this order are no longer available.")

    world = plan['world']
    target_name = target_unit['name'] or f"Unit #{target_unit['faction_fleet_number']}"
    unit = await fleet_service.create_fleet(faction_id, f"Build for {target_name}", world['id'])
    sent = []
    try:
        await fleet_repo.set_merge_target(unit['id'], target_unit['id'])
        if plan['is_waiting']:
            await remote_build_repo.delete_abandoned(faction_id, ABANDONED_AFTER_DAYS)
            await remote_build_repo.add_waiting(unit['id'], world['id'], vehicle['id'], amount)
            if plan['supply']:
                result = await supply_service.send_supply(faction_id, world, plan['supply'])
                sent = result['sent']
                if result['failed']:
                    raise ValueError("Some of the resources could not be sent, so nothing will be built.")
        else:
            await fleet_service.buy_vehicle(
                faction_id, world['id'], unit['id'], vehicle['id'], amount, int(vehicle['length'] * amount),
                datetime.now(timezone.utc) + plan['build_time'], _costs_list(vehicle['costs'])
            )
    except asyncpg.exceptions.UndefinedTableError as e:
        await fleet_repo.delete_fleet(unit['id'])
        raise ValueError("Building on another world is not available yet when resources have to be sent there.") from e
    except Exception:
        await fleet_repo.delete_fleet(unit['id'])
        raise
    return {**plan, 'unit_number': unit['faction_fleet_number'], 'sent': sent}


async def _start_one(row) -> bool:
    if not row['is_in_place']:
        await remote_build_repo.delete_waiting(row['fleet_id'])
        return False
    vehicle = await get_vehicle_definition(row['vehicle_id'])
    build_time = await _build_time(row['faction_id'], row['world_id'], vehicle['length'], row['amount'])
    if build_time is None:
        return False
    completion = datetime.now(timezone.utc) + build_time
    try:
        order_id = await remote_build_repo.start_waiting(
            row, int(vehicle['length'] * row['amount']), completion, json.dumps(_costs_list(vehicle['costs']))
        )
    except asyncpg.exceptions.RaiseError:
        return False
    if order_id is None:
        return False
    await event_queue.push(completion, 'construction_complete', {
        'order_id': order_id, 'fleet_id': row['fleet_id'], 'vehicle_id': row['vehicle_id'], 'quantity': row['amount'],
        'world_id': row['world_id'],
    })
    spent = {name: cost * row['amount'] for name, cost in vehicle['costs'].items()}
    await spend_service.record_spend(row['faction_id'], spent, spend_service.SPEND)
    return True


async def start_waiting_builds(world_id: int) -> int:
    """Starts every order on the world that now has its resources and factory space."""
    try:
        rows = await remote_build_repo.get_waiting(world_id)
    except asyncpg.exceptions.UndefinedTableError:
        return 0
    started = 0
    for row in rows:
        try:
            started += await _start_one(row)
        except Exception:
            logger.exception(f"Remote build for unit {row['fleet_id']} could not start")
    return started


async def send_finished_build(fleet_id: int) -> bool:
    """Sends a finished remote build on its way to the unit it was ordered for."""
    departure = await remote_build_repo.get_departure(fleet_id)
    if departure is None:
        return False
    now = datetime.now(timezone.utc)
    arrival = now + await calculate_faction_travel_time(
        departure['world_name'], departure['target_world_name'], departure['faction_id'], now
    )
    await fleet_service.move_fleet(fleet_id, departure['target_world_id'], now, arrival)
    await event_queue.push(arrival, 'fleet_arrival', {
        'fleet_id': fleet_id, 'to_world_id': departure['target_world_id'],
    })
    return True
