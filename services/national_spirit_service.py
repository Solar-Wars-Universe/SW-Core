# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from datetime import datetime, timezone
from typing import Optional

from dtos.national_spirit import NationalSpirit
from repositories import national_spirit_repo

ALL_TIMES_EFFECT = 'time'
MIN_TIME_FACTOR = 0.1


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def get_active_efficiency_bonus(faction_id: int) -> float:
    return await national_spirit_repo.get_modifier_total(faction_id, ['efficiency'], _now())


async def get_active_factory_efficiency_bonus(faction_id: int) -> float:
    return await national_spirit_repo.get_modifier_total(faction_id, ['efficiency_factory'], _now())


async def get_time_factor(faction_id: Optional[int], effect_type: str, when: Optional[datetime] = None) -> float:
    modifier = await national_spirit_repo.get_modifier_total(faction_id, [effect_type, ALL_TIMES_EFFECT], when or _now())
    return max(MIN_TIME_FACTOR, 1 + modifier)


async def get_national_spirits(faction_id: int) -> list[NationalSpirit]:
    return await national_spirit_repo.get_national_spirits(faction_id, _now())
