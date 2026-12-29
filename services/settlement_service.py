"""
Lights are stored as the hexes a nation changed, never as a picture. All numbers are LEB128 varints: first the
height of the map's grid, then one pair per run of neighbouring hexes with the same level, counted down each
column in turn: (hexes skipped since the last run) * 4 + level, and (hexes in the run) - 1.
Levels: 0 dark, 1 villages, 2 towns, 3 a great city. Hexes without a run keep the lights the map gives them.
With roads there is a 0 before the height and the count of light runs after it, and behind the light runs one pair
per run of road hexes: hexes skipped since the last run, and (hexes in the run) - 1.
"""

import math
from dataclasses import dataclass, field
from typing import Iterator, Optional

from dtos.settlement import Settlement
from repositories import city_name_repo, map_repo, settlement_repo
from services import building_site_service, light_price_service, spend_service
from services.faction_service import get_faction_row_by_id

MAX_LIGHT_BYTES = 2048
MAX_NAME = 40
MAX_CITY_NAMES = 100
TOWN_LEVEL = 2
MAX_GRID = 1000
MAX_CELLS = MAX_GRID * MAX_GRID
MAX_VARINT_SHIFT = 21
DAMAGED = "The light map is damaged."
ROADS_MARK = 0
# From the emptiest land that counts to land that is full.
GROWTH_DOUBLINGS = 8
GROWTH_STEPS = 20


@dataclass(frozen=True)
class Lights:
    """What a nation lit on a world: the level of every changed hex, and the hexes its roads run over."""
    levels: dict[tuple[int, int], int] = field(default_factory=dict)
    roads: set[tuple[int, int]] = field(default_factory=set)


def _read_varints(data: bytes) -> list[int]:
    numbers = []
    value = shift = 0
    for byte in data:
        value |= (byte & 0x7F) << shift
        if byte & 0x80:
            shift += 7
            if shift > MAX_VARINT_SHIFT:
                raise ValueError(DAMAGED)
            continue
        numbers.append(value)
        value = shift = 0
    if shift:
        raise ValueError(DAMAGED)
    return numbers


def _read_runs(pairs: list[int], height: int, level_bits: int) -> Iterator[tuple[tuple[int, int], int]]:
    """Every hex of the runs with what is written in the lowest bits of its run."""
    at = 0
    for head, extra in zip(pairs[::2], pairs[1::2]):
        start = at + (head >> level_bits)
        at = start + extra + 1
        if at > min(height * MAX_GRID, MAX_CELLS):
            raise ValueError("The light map reaches beyond the map.")
        for cell in range(start, at):
            yield divmod(cell, height), head & ((1 << level_bits) - 1)


def decode_lights(data: bytes) -> Lights:
    """Raises ValueError for anything that is not a light map."""
    if not data:
        return Lights()
    if len(data) > MAX_LIGHT_BYTES:
        raise ValueError("That is more detail than a light map can hold. Use larger strokes.")
    height, *runs = _read_varints(data)
    light_runs = len(runs) // 2
    if height == ROADS_MARK:
        if len(runs) < 2:
            raise ValueError(DAMAGED)
        height, light_runs, *runs = runs
    if not 0 < height <= MAX_GRID or len(runs) % 2 or light_runs * 2 > len(runs):
        raise ValueError(DAMAGED)
    return Lights(
        levels=dict(_read_runs(runs[: light_runs * 2], height, 2)),
        roads={cell for cell, _ in _read_runs(runs[light_runs * 2 :], height, 0)},
    )


def light_growth(population: int, capacity: int) -> float:
    """
    How far a nation's lights on a world have grown, 0 to 1, from how full its land there is. Every doubling counts
    the same, so even a sudden change of population moves the lights only a little. Coarse on purpose: everybody
    may see it, and it must not give the population away.
    """
    if population <= 0 or capacity <= 0:
        return 0.0
    growth = 1 + math.log2(min(1.0, population / capacity)) / GROWTH_DOUBLINGS
    return max(0, round(growth * GROWTH_STEPS)) / GROWTH_STEPS


async def get_world_settlements(world_id: int) -> list[Settlement]:
    return await settlement_repo.get_world_settlements(world_id)


async def _require_land(faction_id: int, world_id: int) -> None:
    held = await map_repo.get_world_faction_territory(world_id, faction_id)
    if not held or held["territory"] <= 0:
        raise ValueError("You hold no land on this world.")


async def set_lights(faction_id: int, world_id: int, lights: bytes, expected_costs: Optional[dict[str, int]] = None) -> None:
    """
    Charges the difference to what is saved now and keeps the new lights, or does neither.
    expected_costs is the price the player agreed to; a different one is refused, never charged.
    """
    wanted = decode_lights(lights)
    async with settlement_repo.changing_lights(faction_id, world_id) as (conn, territory, saved):
        if territory <= 0:
            raise ValueError("You hold no land on this world.")
        before = decode_lights(saved)
        costs = light_price_service.price_change(before.levels, wanted.levels, before.roads, wanted.roads)
        if expected_costs is not None and costs != {name: amount for name, amount in expected_costs.items() if amount != 0}:
            raise ValueError("Your lights were changed elsewhere meanwhile, so the price is different. Open them again.")
        await settlement_repo.pay_from_world(conn, faction_id, world_id, costs)
        await settlement_repo.save_lights(conn, faction_id, world_id, lights if wanted.levels or wanted.roads else None)
        if await city_name_repo.is_ready(conn):
            await city_name_repo.keep_only(conn, faction_id, world_id, _towns(wanted))
    await spend_service.record_spend(faction_id, costs, spend_service.SPEND)


def clean_name(name: str) -> Optional[str]:
    """None when nothing was written."""
    cleaned = " ".join(name.split())
    if len(cleaned) > MAX_NAME:
        raise ValueError(f"A name can have {MAX_NAME} characters at most.")
    if not cleaned.isprintable():
        raise ValueError("That name holds characters that cannot be shown.")
    return cleaned or None


def _towns(lights: Lights) -> list[tuple[int, int]]:
    return [cell for cell, level in lights.levels.items() if level >= TOWN_LEVEL]


async def set_city_name(
    faction_id: int, world_id: int, cell: tuple[int, int], name: str, expected_costs: Optional[dict[str, int]] = None
) -> None:
    """Names a town or great city the nation lit, for a price each time; an empty name takes the old one away for nothing."""
    cleaned = clean_name(name)
    costs: dict[str, int] = {}
    async with settlement_repo.changing_lights(faction_id, world_id) as (conn, territory, saved):
        if territory <= 0:
            raise ValueError("You hold no land on this world.")
        level = decode_lights(saved).levels.get(cell, 0)
        if level < TOWN_LEVEL:
            raise ValueError("Only towns and great cities can be named.")
        names = await city_name_repo.get_names(conn, faction_id, world_id)
        if names.get(cell) == cleaned:
            return
        if cleaned:
            if cell not in names and len(names) >= MAX_CITY_NAMES:
                raise ValueError(f"You can name {MAX_CITY_NAMES} places on one world at most.")
            costs = light_price_service.NAME_PRICES[level]
        if expected_costs is not None and costs != {resource: amount for resource, amount in expected_costs.items() if amount != 0}:
            raise ValueError("The price has changed. Open the place again.")
        await settlement_repo.pay_from_world(conn, faction_id, world_id, costs)
        await city_name_repo.save_name(conn, faction_id, world_id, cell, cleaned)
    await spend_service.record_spend(faction_id, costs, spend_service.SPEND)


async def set_capital(faction_id: int, world_id: int, q: int, r: int, name: str, is_national: bool) -> None:
    """Every world can have a capital of its own; the national one also becomes the nation's capital world."""
    faction = await get_faction_row_by_id(faction_id)
    if not faction or faction.faction_type != 0:
        raise ValueError("Only nations have a capital.")
    if not (0 <= q < MAX_GRID and 0 <= r < MAX_GRID):
        raise ValueError("That hex is not on the map.")
    cleaned = clean_name(name)
    await _require_land(faction_id, world_id)
    if any(site.cell == (q, r) for site in await building_site_service.list_sites(faction_id, world_id)):
        raise ValueError("A building stands on that hex.")
    await settlement_repo.save_capital(faction_id, world_id, q, r, cleaned, is_national)
