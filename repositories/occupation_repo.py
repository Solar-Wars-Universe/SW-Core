
from database.db_manager import db


async def is_ready(conn=db) -> bool:
    return await conn.fetchval("SELECT to_regclass('public.war_occupations')") is not None


async def hold_war(conn, war_id: int) -> bool:
    """Keeps anybody else from ending the same war until the transaction is over."""
    return await conn.fetchval("SELECT id FROM wars WHERE id = $1 FOR UPDATE", war_id) is not None


async def clear_occupied(conn, war_id: int) -> None:
    await conn.execute("DELETE FROM war_occupations WHERE war_id = $1", war_id)


async def end_war(conn, war_id: int, faction_id: int) -> None:
    await conn.execute("SELECT sp_end_war($1, $2)", war_id, faction_id)


async def give_back(war_id: int, faction_id: int) -> None:
    """Undoes every occupation in a war that a nation has a part in, on either end."""
    await db.execute("DELETE FROM war_occupations WHERE war_id = $1 AND $2 IN (owner_id, occupier_id)", war_id, faction_id)
