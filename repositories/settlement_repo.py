from typing import Optional

from database.db_manager import db
from dtos.settlement import Settlement


async def get_world_settlements(world_id: int) -> list[Settlement]:
    rows = await db.fetch(
        """
        SELECT s.faction_id, f.name AS faction_name, f.formal_name, f.capital_world_id,
               s.world_id, s.capital_q, s.capital_r, s.capital_name, s.lights
        FROM faction_settlements s
        JOIN factions f ON f.id = s.faction_id
        WHERE s.world_id = $1
        ORDER BY s.faction_id
        """,
        world_id,
    )
    return Settlement.from_rows(rows)


async def save_lights(faction_id: int, world_id: int, lights: bytes) -> None:
    await db.execute(
        """
        INSERT INTO faction_settlements (faction_id, world_id, lights) VALUES ($1, $2, $3)
        ON CONFLICT (faction_id, world_id) DO UPDATE SET lights = EXCLUDED.lights
        """,
        faction_id, world_id, lights,
    )


async def clear_lights(faction_id: int, world_id: int) -> None:
    async with db.get_connection() as conn:
        async with conn.transaction():
            await conn.execute(
                "UPDATE faction_settlements SET lights = NULL WHERE faction_id = $1 AND world_id = $2",
                faction_id, world_id,
            )
            await _drop_empty(conn, faction_id)


async def get_capital_cell(faction_id: int, world_id: int) -> Optional[tuple[int, int]]:
    row = await db.fetchrow(
        "SELECT capital_q, capital_r FROM faction_settlements WHERE faction_id = $1 AND world_id = $2 AND capital_q IS NOT NULL",
        faction_id, world_id,
    )
    return (row["capital_q"], row["capital_r"]) if row else None


async def save_capital(faction_id: int, world_id: int, q: int, r: int, name: Optional[str], is_national: bool) -> None:
    async with db.get_connection() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO faction_settlements (faction_id, world_id, capital_q, capital_r, capital_name) VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (faction_id, world_id) DO UPDATE
                SET capital_q = EXCLUDED.capital_q, capital_r = EXCLUDED.capital_r, capital_name = EXCLUDED.capital_name
                """,
                faction_id, world_id, q, r, name,
            )
            if is_national:
                await conn.execute("UPDATE factions SET capital_world_id = $2 WHERE id = $1", faction_id, world_id)


async def _drop_empty(conn, faction_id: int) -> None:
    await conn.execute(
        "DELETE FROM faction_settlements WHERE faction_id = $1 AND capital_q IS NULL AND lights IS NULL", faction_id
    )
