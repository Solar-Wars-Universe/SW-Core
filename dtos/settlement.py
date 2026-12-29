from dataclasses import dataclass
from typing import List, Optional


@dataclass(frozen=True, slots=True)
class Settlement:
    """A nation on one world: its people, its capital there and which hexes it lit differently."""

    faction_id: int
    faction_name: str
    formal_name: Optional[str]
    world_id: int
    capital: Optional[tuple[int, int]]
    capital_name: Optional[str]
    is_national: bool
    lights: bytes
    population: int
    population_capacity: int

    @classmethod
    def from_row(cls, row) -> "Settlement":
        has_capital = row["capital_q"] is not None
        return cls(
            faction_id=row["faction_id"],
            faction_name=row["faction_name"],
            formal_name=row["formal_name"],
            world_id=row["world_id"],
            capital=(row["capital_q"], row["capital_r"]) if has_capital else None,
            capital_name=row["capital_name"],
            is_national=has_capital and row["capital_world_id"] == row["world_id"],
            lights=bytes(row["lights"] or b""),
            population=int(row["population"]),
            population_capacity=int(row["population_capacity"]),
        )

    @classmethod
    def from_rows(cls, rows) -> List["Settlement"]:
        return [cls.from_row(row) for row in rows]
