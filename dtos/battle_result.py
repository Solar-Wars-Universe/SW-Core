# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass(frozen=True, slots=True)
class BattleResult:
    id: int
    battle_id: int
    proposer_id: int
    proposer_name: str
    proposer_side: str
    holder_side: Optional[str]
    damage: dict
    status: str
    entered_at: datetime

    @classmethod
    def from_row(cls, row) -> "BattleResult":
        fields = {field: row[field] for field in cls.__dataclass_fields__}
        raw = json.loads(fields["damage"]) if isinstance(fields["damage"], str) else fields["damage"]
        fields["damage"] = {int(fleet_id): amount for fleet_id, amount in raw.items()}
        return cls(**fields)
