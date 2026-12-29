from typing import Optional

from database.db_manager import db


async def get_looks(fleet_ids: list[int]) -> dict[int, str]:
    rows = await db.fetch("SELECT fleet_id, look FROM unit_looks WHERE fleet_id = ANY($1::int[])", fleet_ids)
    return {row["fleet_id"]: row["look"] for row in rows}


async def save_look(fleet_id: int, look: Optional[str]) -> None:
    if look is None:
        await db.execute("DELETE FROM unit_looks WHERE fleet_id = $1", fleet_id)
        return
    await db.execute(
        """
        INSERT INTO unit_looks (fleet_id, look) VALUES ($1, $2)
        ON CONFLICT (fleet_id) DO UPDATE SET look = EXCLUDED.look
        """,
        fleet_id, look,
    )


async def list_nation_looks() -> list[dict]:
    return [dict(row) for row in await db.fetch("SELECT faction_id, ground, air, sea FROM nation_unit_looks ORDER BY faction_id")]


async def save_nation_looks(faction_id: int, ground: str, air: str, sea: str) -> None:
    await db.execute(
        """
        INSERT INTO nation_unit_looks (faction_id, ground, air, sea) VALUES ($1, $2, $3, $4)
        ON CONFLICT (faction_id) DO UPDATE SET ground = EXCLUDED.ground, air = EXCLUDED.air, sea = EXCLUDED.sea
        """,
        faction_id, ground, air, sea,
    )
