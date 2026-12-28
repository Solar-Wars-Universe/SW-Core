# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from typing import Optional
from database.db_manager import db


async def get_gift(gift_key: str, faction_id: int, when) -> Optional[dict]:
    row = await db.fetchrow(
        """
        SELECT g.title, g.season_start, g.season_end,
               season_contains(g.season_start, g.season_end, $3) AS is_open,
               EXISTS (
                   SELECT 1 FROM gift_claims gc
                   WHERE gc.gift_id = g.id AND gc.faction_id = $2
                     AND gc.season_year = season_year(g.season_start, g.season_end, $3)
               ) AS is_claimed
        FROM gifts g
        WHERE g.key = $1
        """,
        gift_key, faction_id, when,
    )
    return dict(row) if row else None


async def claim_gift(
    gift_key: str, user_id: int, faction_id: int, er_delta, influence_delta,
    local_deltas: str, population_deltas: str, transfers_payload: str,
) -> None:
    await db.execute(
        "SELECT sp_claim_gift($1, $2, $3, $4, $5, $6::jsonb, $7::jsonb, $8::jsonb)",
        gift_key, user_id, faction_id, er_delta, influence_delta,
        local_deltas, population_deltas, transfers_payload,
    )
