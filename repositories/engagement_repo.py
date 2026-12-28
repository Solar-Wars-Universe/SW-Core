# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
import json
from typing import List, Optional

from database.db_manager import db
from dtos.battle_result import BattleResult

SELECT_RESULTS = """
    SELECT r.id, r.battle_id, r.proposer_id, COALESCE(NULLIF(f.formal_name, ''), f.name) AS proposer_name,
           r.proposer_side, r.holder_side, r.damage, r.status, r.entered_at
    FROM battle_results r
    JOIN battles b ON b.id = r.battle_id
    JOIN factions f ON f.id = r.proposer_id
"""


def get_connection():
    return db.get_connection()


async def is_ready() -> bool:
    return await db.fetchval("SELECT to_regclass('public.battle_results')") is not None


async def get_position(fleet_id: int) -> Optional[int]:
    return await db.fetchval("SELECT position FROM fleets WHERE id = $1", fleet_id)


async def get_battle_of(fleet_id: int) -> Optional[int]:
    return await db.fetchval("SELECT battle_id FROM battle_participants WHERE fleet_id = $1 ORDER BY battle_id LIMIT 1", fleet_id)


async def lock_fleets(conn, fleet_ids: list) -> dict:
    rows = await conn.fetch(
        """
        SELECT f.id, f.faction_id, f.position, f.moving_to, f.health, LOWER(fs.name) AS status
        FROM fleets f JOIN fleet_status fs ON fs.id = f.status_id
        WHERE f.id = ANY($1::int[]) ORDER BY f.id FOR UPDATE OF f
        """,
        fleet_ids,
    )
    return {row["id"]: row for row in rows}


async def find_war(conn, faction_id: int, foe_id: int, war_id: Optional[int] = None):
    return await conn.fetchrow(
        """
        SELECT mine.war_id, mine.side, foe.side AS foe_side
        FROM war_participants mine
        JOIN war_participants foe ON foe.war_id = mine.war_id AND foe.side <> mine.side
        WHERE mine.faction_id = $1 AND foe.faction_id = $2 AND ($3::int IS NULL OR mine.war_id = $3)
        ORDER BY mine.war_id LIMIT 1
        """,
        faction_id, foe_id, war_id,
    )


async def find_battle(conn, fleet_id: int):
    return await conn.fetchrow(
        """
        SELECT b.id, b.war_id FROM battle_participants bp JOIN battles b ON b.id = bp.battle_id
        WHERE bp.fleet_id = $1 ORDER BY b.id LIMIT 1
        """,
        fleet_id,
    )


async def open_battle(conn, war_id: int, fleet_id: int, side: str, world_id: int) -> int:
    return await conn.fetchval("SELECT sp_start_battle($1, $2, $3, $4)", war_id, fleet_id, side, world_id)


async def join_battle(conn, battle_id: int, fleet_id: int, side: str) -> None:
    await conn.execute(
        "INSERT INTO battle_participants (battle_id, fleet_id, side) VALUES ($1, $2, $3) ON CONFLICT DO NOTHING", battle_id, fleet_id, side
    )
    await conn.execute(
        "UPDATE fleets SET status_id = (SELECT id FROM fleet_status WHERE LOWER(name) = 'in combat') WHERE id = $1", fleet_id
    )


async def save_order(fleet_id: int, target_id: int, world_id: int) -> None:
    await db.execute(
        """
        INSERT INTO engage_orders (fleet_id, target_id, world_id) VALUES ($1, $2, $3)
        ON CONFLICT (fleet_id) DO UPDATE SET target_id = EXCLUDED.target_id, world_id = EXCLUDED.world_id, ordered_at = now()
        """,
        fleet_id, target_id, world_id,
    )


async def take_arrived_orders() -> list:
    return await db.fetch(
        """
        DELETE FROM engage_orders o USING fleets f
        WHERE f.id = o.fleet_id AND f.moving_to IS NULL
        RETURNING o.fleet_id, o.target_id, o.world_id, f.position
        """
    )


async def lock_battle(conn, battle_id: int):
    return await conn.fetchrow("SELECT id, war_id, world_id FROM battles WHERE id = $1 FOR UPDATE", battle_id)


async def get_participants(conn, battle_id: int) -> list:
    return await conn.fetch(
        """
        SELECT f.id AS fleet_id, f.faction_id, f.health, bp.side
        FROM battle_participants bp JOIN fleets f ON f.id = bp.fleet_id
        WHERE bp.battle_id = $1 ORDER BY f.id FOR UPDATE OF f
        """,
        battle_id,
    )


async def list_units(battle_id: int) -> list:
    return await db.fetch(
        """
        SELECT f.id AS fleet_id, f.faction_id, f.name, f.faction_fleet_number, ft.name AS type_name, f.health, f.total_cs, bp.side,
               COALESCE(NULLIF(n.formal_name, ''), n.name) AS faction_name, n.color AS faction_color
        FROM battle_participants bp
        JOIN fleets f ON f.id = bp.fleet_id
        JOIN factions n ON n.id = f.faction_id
        LEFT JOIN fleet_types ft ON ft.id = f.fleet_type_id
        WHERE bp.battle_id = $1 ORDER BY bp.side, n.name, f.faction_fleet_number
        """,
        battle_id,
    )


async def insert_result(conn, battle, proposer_id: int, proposer_side: str, holder_side: Optional[str], damage: dict) -> Optional[int]:
    return await conn.fetchval(
        """
        INSERT INTO battle_results (battle_id, war_id, world_id, proposer_id, proposer_side, holder_side, damage)
        VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb)
        ON CONFLICT (battle_id) WHERE status = 'pending' DO NOTHING
        RETURNING id
        """,
        battle["id"], battle["war_id"], battle["world_id"], proposer_id, proposer_side, holder_side, json.dumps(damage),
    )


async def get_pending(conn, battle_id: int) -> Optional[BattleResult]:
    row = await conn.fetchrow(f"{SELECT_RESULTS} WHERE r.battle_id = $1 AND r.status = 'pending'", battle_id)
    return BattleResult.from_row(row) if row else None


async def get_waiting(battle_id: int) -> Optional[BattleResult]:
    row = await db.fetchrow(f"{SELECT_RESULTS} WHERE r.battle_id = $1 AND r.status = 'pending'", battle_id)
    return BattleResult.from_row(row) if row else None


async def remove_result(conn, result_id: int) -> None:
    await conn.execute("DELETE FROM battle_results WHERE id = $1", result_id)


async def accept_result(conn, result_id: int, sides: dict) -> None:
    """Kept only while the ground still has to change hands for it; the website deletes it once that is done."""
    await conn.execute(
        "UPDATE battle_results SET status = 'accepted', sides = $2::jsonb, resolved_at = now() WHERE id = $1",
        result_id, json.dumps(sides),
    )
    await conn.execute(
        "DELETE FROM battle_results WHERE id = $1 AND (holder_side IS NULL OR world_id IS NULL OR war_id IS NULL)", result_id
    )


async def end_battle(conn, battle_id: int, faction_id: int) -> None:
    await conn.execute("SELECT sp_end_battle($1, $2)", battle_id, faction_id)


async def damage_fleet(conn, fleet_id: int, amount: int) -> None:
    await conn.execute("SELECT sp_damage_fleet($1, $2)", fleet_id, amount)


async def list_waiting_for(faction_id: int) -> List[dict]:
    rows = await db.fetch(
        """
        SELECT r.battle_id, w.name AS world_name, COALESCE(NULLIF(f.formal_name, ''), f.name) AS proposer_name, r.entered_at
        FROM battle_results r
        JOIN battles b ON b.id = r.battle_id
        JOIN factions f ON f.id = r.proposer_id
        LEFT JOIN worlds w ON w.id = r.world_id
        WHERE r.status = 'pending' AND EXISTS (
            SELECT 1 FROM battle_participants bp JOIN fleets fl ON fl.id = bp.fleet_id
            WHERE bp.battle_id = r.battle_id AND fl.faction_id = $1 AND bp.side <> r.proposer_side
        )
        ORDER BY r.entered_at
        """,
        faction_id,
    )
    return [dict(row) for row in rows]
