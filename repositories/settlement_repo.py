from contextlib import asynccontextmanager
from typing import Optional

from database.db_manager import db
from dtos.settlement import Settlement


async def get_world_settlements(world_id: int) -> list[Settlement]:
    """Every nation that holds land there or arranged something."""
    rows = await db.fetch(
        """
        SELECT f.id AS faction_id, f.name AS faction_name, f.formal_name, f.capital_world_id,
               w.id AS world_id, s.capital_q, s.capital_r, s.capital_name, s.lights,
               COALESCE(people.amount, 0) AS population,
               COALESCE(land.territory, 0) * COALESCE(w.population_capacity_per_hex, 0) AS population_capacity
        FROM worlds w
        CROSS JOIN factions f
        LEFT JOIN faction_settlements s ON s.faction_id = f.id AND s.world_id = w.id
        LEFT JOIN world_factions land ON land.faction_id = f.id AND land.world_id = w.id
        LEFT JOIN local_treasury people ON people.faction_id = f.id AND people.world_id = w.id
            AND people.resource_id = (SELECT id FROM resources WHERE name = 'Population')
        WHERE w.id = $1 AND (s.faction_id IS NOT NULL OR land.territory > 0)
        ORDER BY f.id
        """,
        world_id,
    )
    return Settlement.from_rows(rows)


@asynccontextmanager
async def changing_lights(faction_id: int, world_id: int):
    """One change at a time per nation and world. Gives the connection, the territory held and the lights saved now."""
    async with db.get_connection() as conn:
        async with conn.transaction():
            territory = await conn.fetchval(
                "SELECT territory FROM world_factions WHERE faction_id = $1 AND world_id = $2 FOR UPDATE", faction_id, world_id
            )
            lights = await conn.fetchval(
                "SELECT lights FROM faction_settlements WHERE faction_id = $1 AND world_id = $2", faction_id, world_id
            )
            yield conn, territory or 0, bytes(lights or b"")


async def pay_from_world(conn, faction_id: int, world_id: int, costs: dict[str, int]) -> None:
    ids = {row["name"]: row["id"] for row in await conn.fetch("SELECT id, name FROM resources WHERE name = ANY($1::text[])", list(costs))}
    missing = []
    # Always in the same order, so two payments cannot wait for each other.
    for name, amount in sorted(costs.items(), key=lambda entry: ids[entry[0]]):
        paid = await conn.fetchval(
            """
            UPDATE local_treasury SET amount = amount - $4
            WHERE world_id = $1 AND faction_id = $2 AND resource_id = $3 AND amount >= $4 RETURNING 1
            """,
            world_id, faction_id, ids[name], amount,
        )
        if paid is None:
            missing.append(f"{amount:,} {name}")
    if missing:
        *first, last = missing
        raise ValueError(f"This world does not have {' and '.join([', '.join(first), last] if first else [last])} in stock.")


async def save_lights(conn, faction_id: int, world_id: int, lights: Optional[bytes]) -> None:
    """None puts back what the map gives."""
    if lights is None:
        await conn.execute(
            "UPDATE faction_settlements SET lights = NULL WHERE faction_id = $1 AND world_id = $2", faction_id, world_id
        )
        await _drop_empty(conn, faction_id)
        return
    await conn.execute(
        """
        INSERT INTO faction_settlements (faction_id, world_id, lights) VALUES ($1, $2, $3)
        ON CONFLICT (faction_id, world_id) DO UPDATE SET lights = EXCLUDED.lights
        """,
        faction_id, world_id, lights,
    )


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
