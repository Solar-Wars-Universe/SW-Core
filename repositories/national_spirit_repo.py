# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import datetime
from typing import Optional

from database.db_manager import db
from dtos.national_spirit import NationalSpirit


async def get_modifier_total(faction_id: Optional[int], effect_types: list[str], when: datetime) -> float:
    total = await db.fetchval(
        "SELECT COALESCE(SUM(modifier_value), 0) FROM sp_active_spirits($1, $2) WHERE effect_type = ANY($3)",
        faction_id, when, effect_types,
    )
    return float(total or 0)


async def get_national_spirits(faction_id: int, when: datetime) -> list[NationalSpirit]:
    rows = await db.fetch(
        """
        SELECT display_name, effect_type, modifier_value, granted_at, expires_at, season_end
        FROM sp_active_spirits($1, $2)
        ORDER BY granted_at NULLS LAST, display_name
        """,
        faction_id, when,
    )
    return NationalSpirit.from_rows(rows)
