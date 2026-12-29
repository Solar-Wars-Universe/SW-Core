from contextlib import asynccontextmanager

from database.db_manager import db
from dtos.building_site import BuildingSite

_HERE = "faction_id = $1 AND world_id = $2"


async def list_sites(faction_id: int, world_id: int, conn=None) -> list[BuildingSite]:
    rows = await (conn or db).fetch(
        f"SELECT building_id, level, q, r FROM building_sites WHERE {_HERE} ORDER BY q, r", faction_id, world_id
    )
    return [BuildingSite.from_row(row) for row in rows]


async def count_buildings(faction_id: int, world_id: int, conn=None) -> dict[tuple[int, int], int]:
    """How many stand on a world, by building and level."""
    rows = await (conn or db).fetch(
        f"SELECT building_id, level, SUM(amount)::int AS amount FROM faction_world_buildings WHERE {_HERE} GROUP BY building_id, level",
        faction_id, world_id,
    )
    return {(row["building_id"], row["level"]): row["amount"] for row in rows}


async def get_land_ids(faction_id: int, world_id: int, cells: list[tuple[int, int]]) -> dict[tuple[int, int], int]:
    rows = await db.fetch(f"SELECT q, r, land_id FROM building_sites WHERE {_HERE}", faction_id, world_id)
    asked = set(cells)
    return {(row["q"], row["r"]): row["land_id"] for row in rows if (row["q"], row["r"]) in asked}


@asynccontextmanager
async def arranging(faction_id: int, world_id: int):
    """One arrangement at a time per nation and world."""
    async with db.get_connection() as conn:
        async with conn.transaction():
            await conn.execute(f"SELECT 1 FROM world_factions WHERE {_HERE} FOR UPDATE", faction_id, world_id)
            yield conn


async def remove_cells(conn, faction_id: int, world_id: int, cells: list[tuple[int, int]]) -> None:
    await conn.executemany(
        f"DELETE FROM building_sites WHERE {_HERE} AND q = $3 AND r = $4", [(faction_id, world_id, q, r) for q, r in cells]
    )


async def set_levels(conn, faction_id: int, world_id: int, sites: list[BuildingSite]) -> None:
    await conn.executemany(
        f"UPDATE building_sites SET level = $5 WHERE {_HERE} AND q = $3 AND r = $4",
        [(faction_id, world_id, site.q, site.r, site.level) for site in sites],
    )


async def add_sites(conn, faction_id: int, world_id: int, sites: list[tuple[BuildingSite, int]]) -> None:
    await conn.executemany(
        "INSERT INTO building_sites (faction_id, world_id, q, r, building_id, level, land_id) VALUES ($1, $2, $3, $4, $5, $6, $7)",
        [(faction_id, world_id, site.q, site.r, site.building_id, site.level, land_id) for site, land_id in sites],
    )


async def raise_site(faction_id: int, world_id: int, site: BuildingSite, level: int) -> None:
    await db.execute(
        f"UPDATE building_sites SET level = $7 WHERE {_HERE} AND q = $3 AND r = $4 AND building_id = $5 AND level = $6",
        faction_id, world_id, site.q, site.r, site.building_id, site.level, level,
    )


async def remove_site(faction_id: int, world_id: int, site: BuildingSite) -> None:
    await db.execute(
        f"DELETE FROM building_sites WHERE {_HERE} AND q = $3 AND r = $4 AND building_id = $5 AND level = $6",
        faction_id, world_id, site.q, site.r, site.building_id, site.level,
    )
