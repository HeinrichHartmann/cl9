"""Numbered migrations, each moving `standard` from N-1 to N (ADR 0004).

They work on raw files, never on cl9's current model classes, so they keep working as it evolves.
"""

from __future__ import annotations

from pathlib import Path

from ..actions import Action
from ..manifest import STANDARD
from . import m0002, m0003

MIGRATIONS = {2: m0002, 3: m0003}


def plan(root: Path, standard: int) -> list[Action]:
    return [a for n in range(max(standard, 1) + 1, STANDARD + 1) for a in MIGRATIONS[n].plan(root)]
