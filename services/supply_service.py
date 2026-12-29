# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import logging
from datetime import datetime, timezone
from itertools import combinations
from typing import Optional

from database.static_cache import static_cache
from repositories import transfer_repo, treasury_repo
from services import transfer_service
from services.national_spirit_service import get_time_factor
from services.travel_time_service import calculate_travel_time

logger = logging.getLogger(__name__)

TRANSPORTABLE_RESOURCES = ('CM', 'EL', 'CS', 'U-CM', 'U-EL', 'U-CS')
MAX_EXACT_SOURCES = 3


def _covers(stocks: list, missing: dict) -> bool:
    return all(sum(s['stock'].get(name, 0) for s in stocks) >= amount for name, amount in missing.items())


def choose_sources(candidates: list, missing: dict) -> list:
    if not missing or not _covers(candidates, missing):
        return []
    for size in range(1, min(MAX_EXACT_SOURCES, len(candidates)) + 1):
        for group in combinations(candidates, size):
            if _covers(group, missing):
                return list(group)

    chosen = []
    pool = list(candidates)
    remaining = dict(missing)
    while remaining:
        best = max(pool, key=lambda c: sum(min(c['stock'].get(n, 0), a) / a for n, a in remaining.items()))
        pool.remove(best)
        chosen.append(best)
        remaining = {
            n: a - best['stock'].get(n, 0) for n, a in remaining.items() if a > best['stock'].get(n, 0)
        }
    return chosen


def allocate_shipments(sources: list, missing: dict) -> list:
    remaining = dict(missing)
    shipments = []
    for source in sources:
        cargo = {}
        for name in list(remaining):
            take = min(remaining[name], source['stock'].get(name, 0))
            if take > 0:
                cargo[name] = take
                remaining[name] -= take
        if cargo:
            shipments.append({
                'world_id': source['world_id'], 'world_name': source['world_name'],
                'travel_time': source['travel_time'], 'resources': cargo,
            })
    return shipments


async def survey_supply(faction_id: int, world: dict, costs: dict) -> dict:
    from repositories.econ_repo import get_global_resource_amount

    local_costs = {name: int(amount) for name, amount in costs.items() if name in TRANSPORTABLE_RESOURCES and amount > 0}
    lacking = {}
    for name, amount in costs.items():
        if name in local_costs or amount <= 0:
            continue
        resource_id = static_cache.get_resource_id(name)
        if resource_id is None:
            available = 0
        elif name in ('Population', 'Military'):
            available = await treasury_repo.get_local_amount(faction_id, world['id'], resource_id) or 0
        else:
            available = await get_global_resource_amount(faction_id, resource_id) or 0
        if available < amount:
            lacking[name] = int(amount - available)

    names_by_id = {static_cache.get_resource_id(name): name for name in local_costs}
    rows = await treasury_repo.get_local_amounts_for_resources(faction_id, list(names_by_id)) if names_by_id else []
    stocks = {}
    for row in rows:
        if row.amount and row.amount > 0:
            stocks.setdefault(row.world_id, {})[names_by_id[row.resource_id]] = int(row.amount)

    on_site = stocks.pop(world['id'], {})
    short = {name: amount - on_site.get(name, 0) for name, amount in local_costs.items() if amount > on_site.get(name, 0)}

    incoming = {}
    arrival = None
    if short:
        for row in await transfer_repo.get_incoming_rows(faction_id, world['id']):
            if row['name'] in short:
                incoming[row['name']] = incoming.get(row['name'], 0) + int(row['amount'])
                arrival = max(arrival or row['arrival_time'], row['arrival_time'])

    missing = {name: amount - incoming.get(name, 0) for name, amount in short.items() if amount > incoming.get(name, 0)}
    for name, amount in missing.items():
        elsewhere = sum(stock.get(name, 0) for stock in stocks.values())
        if elsewhere < amount:
            lacking[name] = amount - elsewhere
    return {'short': short, 'missing': missing, 'lacking': lacking, 'arrival': arrival, 'stocks': stocks}


async def plan_supply(faction_id: int, world: dict, costs: dict, survey: Optional[dict] = None) -> Optional[dict]:
    survey = survey or await survey_supply(faction_id, world, costs)
    missing, stocks = survey['missing'], survey['stocks']
    if survey['lacking'] or not missing:
        return None

    now = datetime.now(timezone.utc)
    time_factor = await get_time_factor(faction_id, 'travel_time', now)
    candidates = []
    for world_id, stock in stocks.items():
        useful = {name: amount for name, amount in stock.items() if name in missing}
        source = static_cache.get_world_by_id(world_id)
        if not useful or not source:
            continue
        candidates.append({
            'world_id': world_id, 'world_name': source['name'], 'stock': useful,
            'travel_time': await calculate_travel_time(source['name'], world['name'], now) * time_factor,
        })
    candidates.sort(key=lambda c: (c['travel_time'], c['world_id']))

    sources = choose_sources(candidates, missing)
    if not sources:
        return None
    return {'missing': missing, 'arrival': survey['arrival'], 'shipments': allocate_shipments(sources, missing)}


async def send_supply(faction_id: int, world: dict, plan: dict) -> dict:
    await transfer_service.ensure_world_presence(world['id'], faction_id)
    now = datetime.now(timezone.utc)
    sent = []
    failed = []
    for shipment in plan['shipments']:
        cargo = [{'resource': name, 'amount': amount} for name, amount in shipment['resources'].items()]
        try:
            result = await transfer_service.execute_physical_transfer(
                faction_id, faction_id, shipment['world_id'], world['id'],
                shipment['world_name'], world['name'], cargo, {}, now
            )
        except ValueError as e:
            logger.warning(f"Supply shipment from {shipment['world_name']} failed: {e}")
            failed.append(shipment)
            continue
        interception = await transfer_service.apply_blockade_interception(
            result['transfer_id'], faction_id, faction_id, shipment['world_id'], world['id']
        )
        sent.append({
            **shipment, 'transfer_id': result['transfer_id'], 'arrival_time': result['arrival_time'],
            'intercepted': interception is not None,
        })
    return {'sent': sent, 'failed': failed}
