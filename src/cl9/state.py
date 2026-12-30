"""The project's state, `.cl9/state.json`: what cl9 made or was told exists, next to the manifest, which says what the owner wants
(ADR 0015, 0024). Only cl9 writes it. Losing it loses no setting: the next start begins a new conversation, or `cl9 agent pin` names one again."""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .manifest import MANIFEST

STATE = Path(".cl9") / "state.json"


@dataclass
class State:
    session: str = ""  # the conversation of the project's agent

    @classmethod
    def load(cls, root: Path) -> State:
        try:
            if (root / STATE).exists():
                return cls(str(json.loads((root / STATE).read_text())["agent"]["session"]))
            return cls(str(tomllib.loads((root / MANIFEST).read_text())["master"]["session"]))  # before standard 4
        except (OSError, ValueError, KeyError, TypeError):
            return cls()

    def save(self, root: Path) -> None:
        """One key on each line: the status hook reads it with sed."""
        path = root / STATE
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"agent": {"session": self.session}}, indent=2) + "\n")
        os.replace(tmp, path)
