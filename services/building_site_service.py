"""
A building is put on a hex once and stays there. The game itself only counts buildings, and the bot can raise, sell or
transfer them without knowing about hexes, so places are always read against what stands: see settle().
"""

from collections import Counter
from dataclasses import replace

from dtos.building_site import BuildingSite
from repositories import building_site_repo, map_repo, settlement_repo

Cell = tuple[int, int]
Counts = dict[tuple[int, int], int]


def settle(sites: list[BuildingSite], standing: Counts) -> tuple[list[BuildingSite], Counts]:
    """
    Places that still have a building, at the level it has now, and how many buildings have no place yet.
    A place whose level is gone goes to a building of the same kind that was raised, so upgrades stay where they are.
    """
    left = Counter(standing)
    kept, orphans = [], []
    for site in sites:
        kind = (site.building_id, site.level)
        if left[kind] > 0:
            left[kind] -= 1
            kept.append(site)
        else:
            orphans.append(site)
    for site in orphans:
        levels = [level for (building_id, level), amount in left.items() if building_id == site.building_id and amount > 0]
        if not levels:
            continue
        level = min(levels, key=lambda other: (other < site.level, abs(other - site.level)))
        left[(site.building_id, level)] -= 1
        kept.append(replace(site, level=level))
    return kept, {kind: amount for kind, amount in left.items() if amount > 0}


async def list_sites(faction_id: int, world_id: int) -> list[BuildingSite]:
    sites = await building_site_repo.list_sites(faction_id, world_id)
    if not sites:
        return []
    return settle(sites, await building_site_repo.count_buildings(faction_id, world_id))[0]


async def check_free(faction_id: int, world_id: int, cells: list[Cell]) -> None:
    held = await map_repo.get_world_faction_territory(world_id, faction_id)
    if not held or held["territory"] <= 0:
        raise ValueError("You hold no land on this world.")
    if len(set(cells)) != len(cells):
        raise ValueError("Only one building fits on a hex.")
    if await settlement_repo.get_capital_cell(faction_id, world_id) in cells:
        raise ValueError("Your capital stands on that hex.")


async def place(faction_id: int, world_id: int, sites: list[tuple[BuildingSite, int]], released: list[Cell]) -> None:
    """
    Puts buildings on hexes for good.
    :param sites: each with the map's id of whoever holds the hex
    :param released: places on land that was lost, already checked against the map
    """
    await check_free(faction_id, world_id, [site.cell for site, _ in sites])
    async with building_site_repo.arranging(faction_id, world_id) as conn:
        await building_site_repo.remove_cells(conn, faction_id, world_id, released)
        known = await building_site_repo.list_sites(faction_id, world_id, conn)
        kept, unplaced = settle(known, await building_site_repo.count_buildings(faction_id, world_id, conn))
        taken = {site.cell for site in kept}
        await building_site_repo.remove_cells(conn, faction_id, world_id, [site.cell for site in known if site.cell not in taken])
        await building_site_repo.set_levels(conn, faction_id, world_id, [site for site in kept if site not in known])
        for site, _ in sites:
            if site.cell in taken:
                raise ValueError("Something already stands on that hex.")
            kind = (site.building_id, site.level)
            if unplaced.get(kind, 0) < 1:
                raise ValueError("That building already has its place. Buildings cannot be moved.")
            unplaced[kind] -= 1
        await building_site_repo.add_sites(conn, faction_id, world_id, sites)
