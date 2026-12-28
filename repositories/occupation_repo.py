import json

from database.db_manager import db


async def is_ready(conn=db) -> bool:
    return await conn.fetchval("SELECT to_regclass('public.war_occupations')") is not None


async def hold_war(conn, war_id: int) -> bool:
    """Keeps anybody else from ending the same war until the transaction is over."""
    return await conn.fetchval("SELECT id FROM wars WHERE id = $1 FOR UPDATE", war_id) is not None


async def take_occupied(conn, war_id: int) -> list[dict]:
    """What each side took from which nation and where, first taken first. The occupations are gone afterwards."""
    rows = await conn.fetch(
        """
        WITH o AS (DELETE FROM war_occupations WHERE war_id = $1 RETURNING *)
        SELECT o.world_id, w.name AS world_name, o.owner_id, o.occupier_id,
               json_agg(json_build_array(o.q, o.r) ORDER BY o.since, o.q, o.r) AS cells
        FROM o JOIN worlds w ON w.id = o.world_id
        GROUP BY o.world_id, w.name, o.owner_id, o.occupier_id
        ORDER BY MIN(o.since), o.world_id, o.occupier_id, o.owner_id
        """,
        war_id,
    )
    return [{**dict(row), "cells": json.loads(row["cells"]) if isinstance(row["cells"], str) else row["cells"]} for row in rows]


async def get_territory(conn, world_id: int, faction_id: int) -> int:
    return await conn.fetchval("SELECT territory FROM world_factions WHERE world_id = $1 AND faction_id = $2", world_id, faction_id) or 0


async def get_influence(conn, faction_id: int) -> int:
    return await conn.fetchval(
        """
        SELECT ft.amount FROM faction_treasury ft JOIN resources r ON r.id = ft.resource_id
        WHERE ft.faction_id = $1 AND r.name = 'Influence' FOR UPDATE OF ft
        """,
        faction_id,
    ) or 0


async def conquer(conn, winner_id: int, loser_id: int, world_id: int, hexes: int) -> int:
    """Hands hexes over the way any conquest does. Returns the Influence it cost."""
    row = await conn.fetchrow("SELECT * FROM sp_conquer_hexes($1, $2, $3, $4, TRUE)", winner_id, loser_id, world_id, hexes)
    return row["influence_cost"]


async def end_war(conn, war_id: int, faction_id: int) -> None:
    await conn.execute("SELECT sp_end_war($1, $2)", war_id, faction_id)


async def give_back(war_id: int, faction_id: int) -> None:
    """Undoes every occupation in a war that a nation has a part in, on either end."""
    await db.execute("DELETE FROM war_occupations WHERE war_id = $1 AND $2 IN (owner_id, occupier_id)", war_id, faction_id)


async def get_nation(faction_id: int) -> dict:
    return await db.fetchrow("SELECT COALESCE(NULLIF(formal_name, ''), name) AS name, color FROM factions WHERE id = $1", faction_id)


async def announce(faction_id: int, payload: dict) -> None:
    await db.execute(
        "INSERT INTO web_announcements (kind, faction_id, payload) VALUES ('annexation', $1, $2::jsonb)", faction_id, json.dumps(payload)
    )
