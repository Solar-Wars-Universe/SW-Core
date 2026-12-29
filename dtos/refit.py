# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class VehicleBatch:
    """Vehicles of one design in one unit that were built at the same price."""
    unit_costs: Dict[str, int]
    amount: int


@dataclass
class RefitLot:
    """`old_costs` is None for vehicles without a price on record."""
    old_costs: Optional[Dict[str, int]]
    amount: int
    cost_deltas: List[dict]
    days: float


@dataclass
class RefitPlan:
    lots: List[RefitLot]
    outdated: int
    unpriced: int
    charged: Dict[str, int] = field(default_factory=dict)
    credited: Dict[str, int] = field(default_factory=dict)

    @property
    def amount(self) -> int:
        return sum(lot.amount for lot in self.lots)

    @property
    def days(self) -> float:
        return max((lot.days for lot in self.lots), default=0.0)
