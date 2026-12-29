from typing import Collection, Optional

from database.db_manager import db

Cell = tuple[int, int]


async def is_ready(conn=None) -> bool:
    return await (conn or db).fetchval("SELECT to_regclass('public.city_names')") is not None


async def get_world_names(world_id: int) -> dict[int, dict[Cell, str]]:
    """By faction and hex."""
    names: dict[int, dict[Cell, str]] = {}
    for row in await db.fetch("SELECT faction_id, q, r, name FROM city_names WHERE world_id = $1 ORDER BY faction_id, q, r", world_id):
        names.setdefault(row["faction_id"], {})[(row["q"], row["r"])] = row["name"]
    return names


async def get_names(conn, faction_id: int, world_id: int) -> dict[Cell, str]:
    rows = await conn.fetch("SELECT q, r, name FROM city_names WHERE faction_id = $1 AND world_id = $2", faction_id, world_id)
    return {(row["q"], row["r"]): row["name"] for row in rows}


async def save_name(conn, faction_id: int, world_id: int, cell: Cell, name: Optional[str]) -> None:
    """None takes the name away."""
    if name is None:
        await conn.execute(
            "DELETE FROM city_names WHERE faction_id = $1 AND world_id = $2 AND q = $3 AND r = $4", faction_id, world_id, *cell
        )
        return
    await conn.execute(
        """
        INSERT INTO city_names (faction_id, world_id, q, r, name) VALUES ($1, $2, $3, $4, $5)
        ON CONFLICT (faction_id, world_id, q, r) DO UPDATE SET name = EXCLUDED.name
        """,
        faction_id, world_id, *cell, name,
    )


async def keep_only(conn, faction_id: int, world_id: int, cells: Collection[Cell]) -> None:
    """Drops the names of every other hex."""
    await conn.execute(
        """
        DELETE FROM city_names
        WHERE faction_id = $1 AND world_id = $2
          AND (q, r) NOT IN (SELECT * FROM unnest($3::smallint[], $4::smallint[]))
        """,
        faction_id, world_id, [q for q, _ in cells], [r for _, r in cells],
    )
