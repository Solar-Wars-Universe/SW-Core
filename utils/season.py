# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import calendar


def format_season_day(month_day: str) -> str:
    month, day = month_day.split("-")
    return f"{calendar.month_name[int(month)]} {int(day)}"
