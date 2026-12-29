"""The project index `$CL9_HOME/index.toml` (ADR 0005): which folders are projects.

Paths are stored resolved, so symlinked spellings map to one entry. Ids only ever increase and are
never reused. No locking: concurrent registrations are a usage error.
"""

from __future__ import annotations

import datetime as dt
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import click

from . import env


class IndexCorrupt(click.ClickException):
    pass


@dataclass
class Entry:
    id: int
    uuid: str
    path: str
    registered: str = ""
    removed: str = ""  # tombstone time; the id stays taken


@dataclass
class Index:
    next_id: int = 1
    projects: list[Entry] = field(default_factory=list)

    def by_uuid(self, uuid: str) -> Entry | None:
        return next((e for e in self.projects if uuid and e.uuid == uuid and not e.removed), None)

    def by_path(self, path: Path) -> Entry | None:
        p = str(path.resolve())
        return next((e for e in self.projects if e.path == p and not e.removed), None)

    def register(self, uuid: str, path: Path) -> Entry:
        e = Entry(self.next_id, uuid, str(path.resolve()), dt.datetime.now().astimezone().isoformat(timespec="seconds"))
        self.next_id += 1
        self.projects.append(e)
        return e

    def save(self) -> None:
        q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        out = f"next_id = {self.next_id}\n"
        for e in self.projects:
            out += f"\n[[project]]\nid = {e.id}\nuuid = {q(e.uuid)}\npath = {q(e.path)}\n"
            if e.registered:
                out += f"registered = {q(e.registered)}\n"
            if e.removed:
                out += f"removed = {q(e.removed)}\n"
        path = file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(out)
        os.replace(tmp, path)


def file() -> Path:
    return env.home() / "index.toml"


def load() -> Index:
    try:
        data = tomllib.loads(file().read_text())
    except (FileNotFoundError, PermissionError):  # the second: an isolated agent; the index is the operator's
        return Index()
    except tomllib.TOMLDecodeError as e:
        raise IndexCorrupt(f"invalid TOML in {file()}: {e}") from None
    entries = [Entry(int(p["id"]), p["uuid"], p["path"], _ts(p.get("registered", "")), _ts(p.get("removed", ""))) for p in data.get("project", [])]
    return Index(int(data.get("next_id", 1)), entries)


def _ts(v: object) -> str:
    return v.isoformat() if isinstance(v, dt.datetime) else str(v)
