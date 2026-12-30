"""Numbered migrations, each moving `standard` from N-1 to N (ADR 0004).

They work on raw files, never on cl9's current model classes, so they keep working as it evolves. Each has `WHAT`, its
name for the user, and `run(root)`.
"""

from __future__ import annotations

from pathlib import Path

from ..manifest import STANDARD
from . import m0002, m0003, m0004, m0005

MIGRATIONS = {2: m0002, 3: m0003, 4: m0004, 5: m0005}


def pending(standard: int) -> list[str]:
    return [MIGRATIONS[n].WHAT for n in range(max(standard, 1) + 1, STANDARD + 1)]


def run(root: Path, standard: int) -> None:
    for n in range(max(standard, 1) + 1, STANDARD + 1):
        MIGRATIONS[n].run(root)
