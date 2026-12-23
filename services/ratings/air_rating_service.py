# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

from typing import Dict

ER_SCALE = 1_000_000


def _is_stealth(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ('yes', 'low', 'true')
    return bool(value)


def _size_modifier(mach: float, fixed_wing_vtol: bool, stealth: bool, bonus: float) -> float:
    return 1.1 ** mach + (bonus if fixed_wing_vtol else 0) + (bonus if stealth else 0)


def rate_aircraft(data: Dict) -> Dict[str, int]:
    mach = data.get('speed_mach') or 0
    length = data['length']
    wingspan = data.get('wingspan') or 0
    guns = data.get('guns') or 0
    capacity = data.get('ordnance_kg') or 0
    vacuum_acceleration = data.get('vacuum_acceleration') or 0
    shield = bool(data.get('shield'))
    cargo = data.get('cargo') or 0
    systems = data.get('systems') or 0
    other = data.get('other') or 0
    drone = bool(data.get('drone'))
    stealth = _is_stealth(data.get('stealth'))
    fixed_wing_vtol = bool(data.get('vtol')) and not data.get('helicopter')

    meters = max(length, wingspan)
    if meters <= 0:
        raise ValueError("Length or wingspan must be greater than 0.")

    hardpoints = capacity / (5 * meters) + 1e-9 * (capacity / (3 * meters)) ** 5
    thrust = vacuum_acceleration ** 2 / 10

    if vacuum_acceleration and mach:
        type_modifier = 1.5
    elif vacuum_acceleration:
        type_modifier = 1.25
    else:
        type_modifier = 1

    size = _size_modifier(mach, fixed_wing_vtol, stealth, 0.25)
    shield_cost = 50 if shield else 0
    er_base = guns + hardpoints + thrust + shield_cost + cargo + systems * 10 + other
    er = (size * meters + er_base) * type_modifier

    cm_base = guns + hardpoints + thrust + shield_cost + cargo * 10 + systems * 10 + other
    cm = (size * 10 * meters + cm_base) * type_modifier

    size = _size_modifier(mach, fixed_wing_vtol, stealth, 0.5)
    el_base = guns / 2 + hardpoints + thrust + (100 if shield else 0) + cargo * 5 + systems * 15 + other
    el = (size * 10 * meters + el_base) * type_modifier

    size = _size_modifier(mach, fixed_wing_vtol, stealth, 0.1)
    cs_base = guns + hardpoints + thrust + systems * 15 + other
    cs = (size * meters + cs_base) * type_modifier

    return {
        'ER': round(er * ER_SCALE),
        'CM': round((0.9 if drone else 1) * cm),
        'EL': round((1.5 if drone else 1) * el),
        'CS': round((0.5 if drone else 1) * cs),
    }
