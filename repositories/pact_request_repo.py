# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com
from typing import List, Optional

from database.db_manager import db
from dtos.pact_request import PactRequest

SELECT_REQUESTS = """
    SELECT r.id, r.pact_id, p.name AS pact_name, pt.name AS pact_type, p.leader_id,
           COALESCE(NULLIF(l.formal_name, ''), l.name) AS leader_name, r.faction_id,
           COALESCE(NULLIF(f.formal_name, ''), f.name) AS faction_name, r.status, r.requested_at, r.resolved_at
    FROM pact_requests r
    JOIN pacts p ON p.id = r.pact_id
    JOIN pact_types pt ON pt.id = p.pact_type_id
    JOIN factions l ON l.id = p.leader_id
    JOIN factions f ON f.id = r.faction_id
"""


async def is_ready() -> bool:
    return await db.fetchval("SELECT to_regclass('public.pact_requests')") is not None


async def create(pact_id: int, faction_id: int) -> Optional[int]:
    return await db.fetchval(
        """
        INSERT INTO pact_requests (pact_id, faction_id) VALUES ($1, $2)
        ON CONFLICT (pact_id, faction_id) WHERE status = 'pending' DO NOTHING
        RETURNING id
        """,
        pact_id, faction_id,
    )


async def get(request_id: int) -> Optional[PactRequest]:
    row = await db.fetchrow(f"{SELECT_REQUESTS} WHERE r.id = $1", request_id)
    return PactRequest.from_row(row) if row else None


async def list_for_faction(faction_id: int, answered_days: int) -> List[PactRequest]:
    rows = await db.fetch(
        f"""
        {SELECT_REQUESTS}
        WHERE (p.leader_id = $1 AND r.status = 'pending')
           OR (r.faction_id = $1 AND (r.status = 'pending'
               OR (r.status IN ('approved', 'denied') AND r.resolved_at > now() - make_interval(days => $2))))
        ORDER BY r.requested_at
        """,
        faction_id, answered_days,
    )
    return PactRequest.from_rows(rows)


async def close(request_id: int, status: str) -> bool:
    return await db.fetchval(
        "UPDATE pact_requests SET status = $2, resolved_at = now() WHERE id = $1 AND status = 'pending' RETURNING id",
        request_id, status,
    ) is not None


async def approve(request_id: int, removed_faction_ids: List[int]) -> bool:
    """One statement, so a request is never approved without the nation joining, nor the other way round."""
    return await db.fetchval(
        """
        WITH approved AS (
            UPDATE pact_requests SET status = 'approved', resolved_at = now()
            WHERE id = $1 AND status = 'pending'
            RETURNING id, pact_id, faction_id
        ), removed AS (
            DELETE FROM pact_members m USING approved a
            WHERE m.pact_id = a.pact_id AND m.faction_id = ANY($2::int[]) AND m.faction_id <> a.faction_id
        ), joined AS (
            INSERT INTO pact_members (pact_id, faction_id)
            SELECT pact_id, faction_id FROM approved
            ON CONFLICT DO NOTHING
        )
        SELECT id FROM approved
        """,
        request_id, removed_faction_ids,
    ) is not None
