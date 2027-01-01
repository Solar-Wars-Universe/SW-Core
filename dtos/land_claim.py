# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import json
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional


def _cells(value) -> list:
    return json.loads(value) if isinstance(value, str) else list(value or [])


@dataclass(frozen=True, slots=True)
class LandClaim:
    id: int
    faction_id: int
    faction_name: str
    from_name: Optional[str]
    color: Optional[str]
    world_name: str
    hexes: int
    cells: list
    influence_cost: int
    due_at: Optional[datetime]

    @classmethod
    def from_row(cls, row) -> "LandClaim":
        return cls(
            id=row["id"],
            faction_id=row["faction_id"],
            faction_name=row["faction_name"],
            from_name=row["from_name"],
            color=row["color"],
            world_name=row["world_name"],
            hexes=row["hexes"],
            cells=_cells(row["cells"]),
            influence_cost=row["influence_cost"],
            due_at=row["due_at"],
        )

    @classmethod
    def from_rows(cls, rows) -> List["LandClaim"]:
        return [cls.from_row(row) for row in rows]


@dataclass(frozen=True, slots=True)
class LandPaint:
    id: int
    names: list
    from_names: list
    color: Optional[str]
    world_name: str
    cells: list

    @classmethod
    def from_row(cls, row) -> "LandPaint":
        return cls(
            id=row["id"],
            names=[name for name in (row["formal_name"], row["name"]) if name],
            from_names=[name for name in (row["from_formal_name"], row["from_name"]) if name],
            color=row["color"],
            world_name=row["world_name"],
            cells=_cells(row["cells"]),
        )

    @classmethod
    def from_rows(cls, rows) -> List["LandPaint"]:
        return [cls.from_row(row) for row in rows]
