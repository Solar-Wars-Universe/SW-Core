"""
Lights are stored as the hexes a nation changed, never as a picture. All numbers are LEB128 varints: first the
height of the map's grid, then one pair per run of neighbouring hexes with the same level, counted down each
column in turn: (hexes skipped since the last run) * 4 + level, and (hexes in the run) - 1.
Levels: 0 dark, 1 villages, 2 towns, 3 a great city. Hexes without a run keep the lights the map gives them.
"""

from typing import Optional

from dtos.settlement import Settlement
from repositories import map_repo, settlement_repo
from services import building_site_service, light_price_service, spend_service
from services.faction_service import get_faction_row_by_id

MAX_LIGHT_BYTES = 2048
MAX_CAPITAL_NAME = 40
MAX_GRID = 1000
MAX_CELLS = MAX_GRID * MAX_GRID
MAX_VARINT_SHIFT = 21
DAMAGED = "The light map is damaged."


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


def decode_lights(data: bytes) -> dict[tuple[int, int], int]:
    """Level of every changed hex. Raises ValueError for anything that is not a light map."""
    if not data:
        return {}
    if len(data) > MAX_LIGHT_BYTES:
        raise ValueError("That is more detail than a light map can hold. Use larger strokes.")
    height, *runs = _read_varints(data)
    if not 0 < height <= MAX_GRID or len(runs) % 2:
        raise ValueError(DAMAGED)
    levels = {}
    at = 0
    for head, extra in zip(runs[::2], runs[1::2]):
        start = at + (head >> 2)
        at = start + extra + 1
        if at > min(height * MAX_GRID, MAX_CELLS):
            raise ValueError("The light map reaches beyond the map.")
        for cell in range(start, at):
            levels[divmod(cell, height)] = head & 3
    return levels


async def get_world_settlements(world_id: int) -> list[Settlement]:
    return await settlement_repo.get_world_settlements(world_id)


async def _require_land(faction_id: int, world_id: int) -> None:
    held = await map_repo.get_world_faction_territory(world_id, faction_id)
    if not held or held["territory"] <= 0:
        raise ValueError("You hold no land on this world.")


async def set_lights(faction_id: int, world_id: int, lights: bytes, expected_net: Optional[dict[str, int]] = None) -> None:
    """
    Charges the difference to what is saved now and keeps the new lights, or does neither.
    expected_net is the price the player agreed to, refund taken off; a different one is refused, never charged.
    """
    levels = decode_lights(lights)
    async with settlement_repo.changing_lights(faction_id, world_id) as (conn, territory, saved):
        if territory <= 0:
            raise ValueError("You hold no land on this world.")
        costs, refunds = light_price_service.price_change(decode_lights(saved), levels)
        net = {name: costs.get(name, 0) - refunds.get(name, 0) for name in costs.keys() | refunds.keys()}
        net = {name: amount for name, amount in net.items() if amount != 0}
        if expected_net is not None and net != {name: amount for name, amount in expected_net.items() if amount != 0}:
            raise ValueError("Your lights were changed elsewhere meanwhile, so the price is different. Open them again.")
        await settlement_repo.pay_from_world(conn, faction_id, world_id, net)
        await settlement_repo.save_lights(conn, faction_id, world_id, lights if levels else None)
    await spend_service.record_spend(faction_id, costs, spend_service.SPEND)
    await spend_service.record_spend(faction_id, refunds, spend_service.REFUND)


def clean_name(name: str) -> Optional[str]:
    """None when nothing was written."""
    cleaned = " ".join(name.split())
    if len(cleaned) > MAX_CAPITAL_NAME:
        raise ValueError(f"A capital's name can have {MAX_CAPITAL_NAME} characters at most.")
    if not cleaned.isprintable():
        raise ValueError("That name holds characters that cannot be shown.")
    return cleaned or None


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
