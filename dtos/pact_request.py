# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional


@dataclass(frozen=True, slots=True)
class PactRequest:
    id: int
    pact_id: int
    pact_name: str
    pact_type: str
    leader_id: int
    leader_name: str
    faction_id: int
    faction_name: str
    status: str
    requested_at: datetime
    resolved_at: Optional[datetime]

    @classmethod
    def from_row(cls, row) -> "PactRequest":
        return cls(**{field: row[field] for field in cls.__dataclass_fields__})

    @classmethod
    def from_rows(cls, rows) -> List["PactRequest"]:
        return [cls.from_row(row) for row in rows]
