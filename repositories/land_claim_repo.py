# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import json
from datetime import datetime
from typing import List, Optional

from database.db_manager import db
from dtos.land_claim import LandClaim, LandPaint

_CLAIM_QUERY = """
    SELECT c.id, c.faction_id, COALESCE(f.formal_name, f.name) as faction_name, f.color,
           COALESCE(loser.formal_name, loser.name) as from_name,
           w.name as world_name, c.hexes, c.cells, c.influence_cost, c.due_at
    FROM pending_land_claims c
    JOIN factions f ON f.id = c.faction_id
    JOIN worlds w ON w.id = c.world_id
    LEFT JOIN factions loser ON loser.id = c.from_faction_id
"""


async def request_claim(faction_id: int, world_id: int, hexes: int, cells: list, influence_cost: int) -> int:
    return await db.fetchval(
        "SELECT sp_request_land_claim($1, $2, $3, $4::jsonb, $5)",
        faction_id, world_id, hexes, json.dumps(cells), influence_cost,
    )


async def request_conquest(faction_id: int, from_faction_id: int, world_id: int, hexes: int, cells: list, influence_cost: int) -> int:
    return await db.fetchval(
        "SELECT sp_request_land_conquest($1, $2, $3, $4, $5::jsonb, $6)",
        faction_id, from_faction_id, world_id, hexes, json.dumps(cells), influence_cost,
    )


async def cancel_claim(claim_id: int) -> int:
    return await db.fetchval("SELECT sp_cancel_land_claim($1)", claim_id)


async def complete_due_claims() -> int:
    return await db.fetchval("SELECT sp_complete_due_land_claims()")


async def get_claim(claim_id: int) -> Optional[LandClaim]:
    row = await db.fetchrow(_CLAIM_QUERY + " WHERE c.id = $1", claim_id)
    return LandClaim.from_row(row) if row else None


async def get_cancellable_claims(user_id: int, is_staff: bool) -> List[LandClaim]:
    rows = await db.fetch(_CLAIM_QUERY + " WHERE $2 OR f.leader_id = $1 ORDER BY c.id DESC LIMIT 100", user_id, is_staff)
    return LandClaim.from_rows(rows)


async def get_unposted_claims(limit: int) -> List[LandClaim]:
    rows = await db.fetch(_CLAIM_QUERY + " WHERE c.posted_at IS NULL ORDER BY c.id LIMIT $1", limit)
    return LandClaim.from_rows(rows)


async def mark_claim_posted(claim_id: int, due_at: datetime) -> None:
    await db.execute("UPDATE pending_land_claims SET posted_at = now(), due_at = $2 WHERE id = $1", claim_id, due_at)


async def record_land_change(faction_id: Optional[int], from_faction_id: int, world_id: int, cells: list) -> None:
    await db.execute(
        "SELECT sp_record_land_change($1, $2, $3, $4::jsonb)", faction_id, from_faction_id, world_id, json.dumps(cells)
    )


async def get_paints(limit: int) -> List[LandPaint]:
    rows = await db.fetch("""
        SELECT p.id, f.name, f.formal_name, f.color, w.name as world_name, p.cells,
               before.name as from_name, before.formal_name as from_formal_name
        FROM land_map_paints p
        LEFT JOIN factions f ON f.id = p.faction_id
        LEFT JOIN factions before ON before.id = p.from_faction_id
        JOIN worlds w ON w.id = p.world_id
        ORDER BY p.id LIMIT $1
    """, limit)
    return LandPaint.from_rows(rows)


async def delete_paint(paint_id: int) -> None:
    await db.execute("DELETE FROM land_map_paints WHERE id = $1", paint_id)
