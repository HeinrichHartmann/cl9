"""Numbered migrations, each moving `standard` from N-1 to N (ADR 0004).

They work on raw files, never on cl9's current model classes, so they keep working as it evolves. Each has `WHAT`, its
name for the user, and `run(root)`.
"""

from __future__ import annotations

from pathlib import Path

from .. import manifest
from . import m0002, m0003, m0004, m0005, m0006, m0007

MIGRATIONS = {2: m0002, 3: m0003, 4: m0004, 5: m0005, 6: m0006, 7: m0007}


def pending(standard: int) -> list[str]:
    return [MIGRATIONS[n].WHAT for n in range(max(standard, 1) + 1, manifest.STANDARD + 1)]


def run(root: Path, standard: int) -> None:
    for n in range(max(standard, 1) + 1, manifest.STANDARD + 1):
        MIGRATIONS[n].run(root)
