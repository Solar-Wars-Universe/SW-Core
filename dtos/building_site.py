from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BuildingSite:
    """The hex one building stands on for good."""

    building_id: int
    level: int
    q: int
    r: int

    @classmethod
    def from_row(cls, row) -> "BuildingSite":
        return cls(building_id=row["building_id"], level=row["level"], q=row["q"], r=row["r"])

    @property
    def cell(self) -> tuple[int, int]:
        return self.q, self.r
