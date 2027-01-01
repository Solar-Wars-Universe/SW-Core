# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

import re

COMMON_WORDS = {"the", "of", "and", "republic", "union", "empire", "federation", "imperium", "kingdom", "commonwealth", "state", "states", "united"}
MIN_STEM = 5
MAX_ENDING = 2


def _words(name: str) -> list[str]:
    return re.findall(r"[^\W_]+", name.lower())


def _is_same_word(a: str, b: str) -> bool:
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    return len(short) >= MIN_STEM and long.startswith(short) and len(long) - len(short) <= MAX_ENDING


def is_former_name(a: str, b: str) -> bool:
    short, long = sorted((_words(a), _words(b)), key=len)
    if len(short) < 2 or all(word in COMMON_WORDS for word in short):
        return False
    return any(
        all(_is_same_word(word, long[start + index]) for index, word in enumerate(short))
        for start in range(len(long) - len(short) + 1)
    )
