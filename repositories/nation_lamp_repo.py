from database.db_manager import db


async def list_lamps() -> list[dict]:
    return [dict(row) for row in await db.fetch("SELECT faction_id, color, power FROM nation_lamps ORDER BY faction_id")]


async def save_lamp(faction_id: int, color: int, power: int) -> None:
    await db.execute(
        """
        INSERT INTO nation_lamps (faction_id, color, power) VALUES ($1, $2, $3)
        ON CONFLICT (faction_id) DO UPDATE SET color = EXCLUDED.color, power = EXCLUDED.power
        """,
        faction_id, color, power,
    )
