"""Land taken in a war stays its owner's. What changes hands for good is up to the treaty, not to the front."""

from database.db_manager import db
from repositories import occupation_repo


async def end_war(war_id: int, faction_id: int) -> None:
    """Ends a war and gives all occupied land back to its owners, or does neither."""
    await db._ensure_connected()
    async with db.get_connection() as conn:
        async with conn.transaction():
            if not await occupation_repo.hold_war(conn, war_id):
                raise ValueError(f"War #{war_id} is already over.")
            if await occupation_repo.is_ready(conn):
                await occupation_repo.clear_occupied(conn, war_id)
            await occupation_repo.end_war(conn, war_id, faction_id)


async def withdraw(war_id: int, faction_id: int) -> None:
    """A nation that leaves a war gives back what it holds and gets back what it lost."""
    if await occupation_repo.is_ready():
        await occupation_repo.give_back(war_id, faction_id)
