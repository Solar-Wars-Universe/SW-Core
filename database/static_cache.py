# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import asyncio
from typing import Optional
from database.db_manager import db


class StaticCache:
    def __init__(self):
        self.resources: dict[str, dict] = {}
        self.resources_by_id: dict[int, dict] = {}
        self.fleet_status: dict[str, int] = {}
        self.fleet_status_by_id: dict[int, str] = {}
        self.vehicle_types: dict[str, int] = {}
        self.vehicle_types_by_id: dict[int, str] = {}
        self.fleet_types: dict[str, int] = {}
        self.fleet_types_by_id: dict[int, str] = {}
        self.buildings: dict[int, dict] = {}
        self.buildings_by_name: dict[str, dict] = {}
        self.buildings_generators: list[dict] = []
        self.buildings_storages: list[dict] = []
        self.worlds: dict[str, dict] = {}
        self.worlds_by_id: dict[int, dict] = {}
        self.world_resources: dict[int, dict] = {}
        self.world_system_by_id: dict[int, int] = {}
        self.system_name_by_id: dict[int, str] = {}
        self.loaded: bool = False

    async def load(self):
        resources, fleet_statuses, vehicle_types, fleet_types, buildings, generators, storages, worlds, world_resources = await asyncio.gather(
            db.fetch("SELECT id, name, is_limited, hard_limit FROM resources"),
            db.fetch("SELECT id, name FROM fleet_status"),
            db.fetch("SELECT id, name FROM vehicle_types"),
            db.fetch("SELECT id, name FROM fleet_types"),
            db.fetch("SELECT id, name, description FROM buildings"),
            db.fetch("SELECT building_id, resource_id, production, is_refinery, percentage_affects FROM buildings_generators"),
            db.fetch("SELECT building_id, resource_id, storage FROM buildings_storages"),
            db.fetch("SELECT id, name, hex_count, population_capacity_per_hex, orbit_of FROM worlds"),
            db.fetch("SELECT world_id, resource_id, percentage FROM world_resources"),
        )

        self.resources = {r['name'].lower(): dict(r) for r in resources}
        self.resources_by_id = {r['id']: dict(r) for r in resources}

        self.fleet_status = {s['name'].lower(): s['id'] for s in fleet_statuses}
        self.fleet_status_by_id = {s['id']: s['name'] for s in fleet_statuses}

        self.vehicle_types = {t['name'].lower(): t['id'] for t in vehicle_types}
        self.vehicle_types_by_id = {t['id']: t['name'] for t in vehicle_types}

        self.fleet_types = {t['name'].lower(): t['id'] for t in fleet_types}
        self.fleet_types_by_id = {t['id']: t['name'] for t in fleet_types}

        self.buildings = {b['id']: dict(b) for b in buildings}
        self.buildings_by_name = {b['name'].lower(): dict(b) for b in buildings}

        self.buildings_generators = [dict(r) for r in generators]
        self.buildings_storages = [dict(r) for r in storages]

        self.worlds = {w['name'].lower(): dict(w) for w in worlds}
        self.worlds_by_id = {w['id']: dict(w) for w in worlds}

        wr: dict[int, dict] = {}
        for row in world_resources:
            wid = row['world_id']
            if wid not in wr:
                wr[wid] = {}
            wr[wid][row['resource_id']] = row['percentage']
        self.world_resources = wr

        self._build_system_map()

        self.loaded = True

    def _build_system_map(self, max_depth: int = 20) -> None:
        self.world_system_by_id = {}
        self.system_name_by_id = {}

        def resolve_root(world_id: int) -> int:
            if world_id in self.world_system_by_id:
                return self.world_system_by_id[world_id]

            visited = []
            current_id = world_id
            root_id = world_id

            for _ in range(max_depth):
                if current_id in self.world_system_by_id:
                    root_id = self.world_system_by_id[current_id]
                    break
                if current_id in visited:
                    root_id = current_id
                    break
                visited.append(current_id)
                world = self.worlds_by_id.get(current_id)
                if world is None:
                    root_id = current_id
                    break
                parent_id = world.get('orbit_of')
                if parent_id is None:
                    root_id = current_id
                    break
                current_id = parent_id
            else:
                root_id = current_id

            for visited_id in visited:
                self.world_system_by_id[visited_id] = root_id

            return root_id

        for wid in self.worlds_by_id:
            resolve_root(wid)

        for wid, root_id in self.world_system_by_id.items():
            if root_id not in self.system_name_by_id:
                root_world = self.worlds_by_id.get(root_id)
                self.system_name_by_id[root_id] = root_world['name'] if root_world else str(root_id)

    def get_resource(self, name: str) -> Optional[dict]:
        return self.resources.get(name.lower())

    def get_resource_id(self, name: str) -> Optional[int]:
        r = self.resources.get(name.lower())
        return r['id'] if r else None

    def get_resource_by_id(self, resource_id: int) -> Optional[dict]:
        return self.resources_by_id.get(resource_id)

    def get_world(self, name: str) -> Optional[dict]:
        return self.worlds.get(name.lower())

    def get_world_by_id(self, world_id: int) -> Optional[dict]:
        return self.worlds_by_id.get(world_id)

    def get_fleet_status_id(self, name: str) -> Optional[int]:
        return self.fleet_status.get(name.lower())

    def get_fleet_status_name(self, status_id: int) -> Optional[str]:
        return self.fleet_status_by_id.get(status_id)

    def get_vehicle_type_id(self, name: str) -> Optional[int]:
        return self.vehicle_types.get(name.lower())

    def get_vehicle_type_name(self, type_id: int) -> Optional[str]:
        return self.vehicle_types_by_id.get(type_id)

    def get_fleet_type_id(self, name: str) -> Optional[int]:
        return self.fleet_types.get(name.lower())

    def get_fleet_type_name(self, type_id: int) -> Optional[str]:
        return self.fleet_types_by_id.get(type_id)

    def get_building(self, name: str) -> Optional[dict]:
        return self.buildings_by_name.get(name.lower())

    def get_building_by_id(self, building_id: int) -> Optional[dict]:
        return self.buildings.get(building_id)

    def get_generators_for_building(self, building_id: int) -> list[dict]:
        return [g for g in self.buildings_generators if g['building_id'] == building_id]

    def get_storages_for_building(self, building_id: int) -> list[dict]:
        return [s for s in self.buildings_storages if s['building_id'] == building_id]

    def get_world_resource_percentage(self, world_id: int, resource_id: int) -> float:
        return self.world_resources.get(world_id, {}).get(resource_id, 0.0)

    def get_system_id(self, world_id: int) -> int:
        return self.world_system_by_id.get(world_id, world_id)

    def get_system_name(self, world_id: int) -> str:
        system_id = self.get_system_id(world_id)
        return self.system_name_by_id.get(system_id, str(system_id))


static_cache = StaticCache()
