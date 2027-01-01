# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import datetime, timedelta, timezone
from typing import List, Optional

import asyncpg

from dtos.land_claim import LandClaim, LandPaint
from repositories import land_claim_repo
from services import map_service

CLAIM_HOURS = 24
CONQUEST_INFLUENCE = 10


async def request_claim(faction_id: int, world: dict, hexes: int, cells: list) -> dict:
    price = await map_service.price_claim(faction_id, world['id'], world['name'], world['hex_count'], hexes)
    try:
        claim_id = await land_claim_repo.request_claim(faction_id, world['id'], hexes, cells, price['influence_cost'])
    except asyncpg.exceptions.RaiseError as e:
        raise ValueError(str(e)) from e
    return {'claim_id': claim_id, 'influence_cost': price['influence_cost'], 'hours': CLAIM_HOURS}


async def request_conquest(faction_id: int, from_faction_id: int, world_id: int, hexes: int, cells: list) -> dict:
    influence_cost = hexes * CONQUEST_INFLUENCE
    try:
        claim_id = await land_claim_repo.request_conquest(faction_id, from_faction_id, world_id, hexes, cells, influence_cost)
    except asyncpg.exceptions.RaiseError as e:
        raise ValueError(str(e)) from e
    return {'claim_id': claim_id, 'influence_cost': influence_cost, 'hours': CLAIM_HOURS}


async def cancel_claim(claim_id: int) -> int:
    try:
        return await land_claim_repo.cancel_claim(claim_id)
    except asyncpg.exceptions.RaiseError as e:
        raise ValueError(str(e)) from e


async def get_claim(claim_id: int) -> Optional[LandClaim]:
    return await land_claim_repo.get_claim(claim_id)


async def get_cancellable_claims(user_id: int, is_staff: bool) -> List[LandClaim]:
    return await land_claim_repo.get_cancellable_claims(user_id, is_staff)


async def get_unposted_claims(limit: int) -> List[LandClaim]:
    return await land_claim_repo.get_unposted_claims(limit)


def next_deadline() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=CLAIM_HOURS)


async def mark_claim_posted(claim_id: int, due_at: datetime) -> None:
    await land_claim_repo.mark_claim_posted(claim_id, due_at)


async def complete_due_claims() -> int:
    return await land_claim_repo.complete_due_claims()


async def record_land_change(faction_id: Optional[int], from_faction_id: int, world_id: int, cells: list) -> None:
    if cells:
        await land_claim_repo.record_land_change(faction_id, from_faction_id, world_id, cells)


async def get_paints(limit: int) -> List[LandPaint]:
    return await land_claim_repo.get_paints(limit)


async def finish_paint(paint_id: int) -> None:
    await land_claim_repo.delete_paint(paint_id)
