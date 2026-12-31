"""The project's state, `.cl9/state.json`: what cl9 made or was told exists, next to the manifest, which says what the owner wants
(ADR 0015, 0024). Only cl9 writes it. Losing it loses no setting: the next start begins a new conversation, or `cl9 agent pin` names one again."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

STATE = Path(".cl9") / "state.json"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _text(data: dict, table: str, key: str) -> str:
    there = data.get(table)
    return str(there.get(key) or "") if isinstance(there, dict) else ""


@dataclass
class State:
    session: str = ""  # the conversation of the project's agent
    tasks_project: str = ""  # id of the project at Todoist or Linear; empty until cl9 created it
    parent_uuid: str = ""  # which project the manifest's `parent` turned out to be
    isolation_agreed: str = ""  # the project's isolation the owner agreed to start it with, although
    isolation_default: str = ""  # the node's default was this one (ADR 0031 §2)

    @classmethod
    def load(cls, root: Path) -> State:
        data = _read(root / STATE)
        return cls(_text(data, "agent", "session"), _text(data, "tasks", "project"), str(data.get("parent_uuid") or ""),
                   _text(data, "isolation", "agreed"), _text(data, "isolation", "default"))

    def save(self, root: Path) -> None:
        """One key on each line: the status hook reads it with sed. What else is in the file stays."""
        path = root / STATE
        path.parent.mkdir(parents=True, exist_ok=True)
        data = _read(path) | {"agent": {"session": self.session}}
        for key, value in (("tasks", {"project": self.tasks_project} if self.tasks_project else None), ("parent_uuid", self.parent_uuid),
                           ("isolation", {"agreed": self.isolation_agreed, "default": self.isolation_default} if self.isolation_agreed else None)):
            data.pop(key, None)
            if value:
                data[key] = value
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n")
        os.replace(tmp, path)
