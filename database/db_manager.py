# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import asyncpg


# Kinds of locks for orders that check a stock before they take from it.
NATION_STOCK = 7301
FLEET_STOCK = 7302


async def take_turn(conn, *locks):
    """Holds the locks until the transaction ends. Always in the same order, so that two orders never wait for each other."""
    for kind, owner_id in sorted(set(locks)):
        await conn.execute("SELECT pg_advisory_xact_lock($1, $2)", kind, owner_id)


class DatabaseManager:
    def __init__(self):
        self.pool = None
        self.database_url = None

    def set_database_url(self, database_url: str):
        self.database_url = database_url

    async def connect(self):
        if not self.database_url:
            raise RuntimeError("DatabaseManager.set_database_url() must be called before connect()")
        if not self.pool:
            import ssl
            import certifi
            from database.root_certificate import SUPABASE_ROOT
            ssl_context = ssl.create_default_context(cafile=certifi.where())
            ssl_context.load_verify_locations(cadata=SUPABASE_ROOT)
            self.pool = await asyncpg.create_pool(
                self.database_url,
                min_size=5,
                max_size=20,
                ssl=ssl_context,
                statement_cache_size=0
            )
            print("Database pool created successfully")

    async def disconnect(self):
        if self.pool:
            await self.pool.close()
            self.pool = None

    async def _ensure_connected(self):
        if not self.pool:
            await self.connect()

    async def fetch(self, query, *args):
        await self._ensure_connected()
        async with self.pool.acquire() as conn:
            return await conn.fetch(query, *args)

    async def fetchrow(self, query, *args):
        await self._ensure_connected()
        async with self.pool.acquire() as conn:
            return await conn.fetchrow(query, *args)

    async def fetchval(self, query, *args):
        await self._ensure_connected()
        async with self.pool.acquire() as conn:
            return await conn.fetchval(query, *args)

    async def execute(self, query, *args):
        await self._ensure_connected()
        async with self.pool.acquire() as conn:
            return await conn.execute(query, *args)

    async def execute_in_turn(self, locks, query, *args):
        """Runs `query` once nobody else holds any of the `locks`, pairs of a kind and an id: what it reads stays true until it is done."""
        await self._ensure_connected()
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                await take_turn(conn, *locks)
                return await conn.execute(query, *args)

    async def executemany(self, query, args_list):
        await self._ensure_connected()
        async with self.pool.acquire() as conn:
            return await conn.executemany(query, args_list)

    def get_connection(self):
        if not self.pool:
            raise Exception("Database not connected")
        return self.pool.acquire()


db = DatabaseManager()
