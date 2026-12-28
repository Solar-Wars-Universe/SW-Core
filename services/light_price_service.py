"""
What a change of a nation's lights costs. Every saved light was paid for, so the saved light map is itself the record
of what was paid: a brighter hex pays the difference, a dimmer one gives part of it back. Lights the map gives by
itself were never paid for and count as nothing, whichever way they are changed.
"""

from collections import Counter

Levels = dict[tuple[int, int], int]
Amounts = dict[str, int]

# Per hex, by level: 0 dark, 1 villages, 2 towns, 3 a great city.
LIGHT_PRICES: tuple[Amounts, ...] = (
    {"CM": 0, "EL": 0},
    {"CM": 20, "EL": 10},
    {"CM": 60, "EL": 40},
    {"CM": 200, "EL": 120},
)
# For taking down lights the map gave; never paid back.
CLEARING_PRICE: Amounts = {"CM": 10, "EL": 0}
REFUND_PERCENT = 50


def price_change(before: Levels, after: Levels) -> tuple[Amounts, Amounts]:
    """What is paid and what comes back, by resource."""
    costs, returns = Counter(), Counter()
    for cell in before.keys() | after.keys():
        old, new = before.get(cell), after.get(cell)
        if old == new:
            continue
        if old is None and new == 0:
            costs.update(CLEARING_PRICE)
        for resource, worth in LIGHT_PRICES[new or 0].items():
            difference = worth - LIGHT_PRICES[old or 0][resource]
            (costs if difference > 0 else returns)[resource] += abs(difference)
    refunds = {resource: amount * REFUND_PERCENT // 100 for resource, amount in returns.items()}
    return _without_zeros(costs), _without_zeros(refunds)


def _without_zeros(amounts: Amounts) -> Amounts:
    return {resource: amount for resource, amount in sorted(amounts.items()) if amount > 0}
