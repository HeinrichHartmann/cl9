"""The project index `$CL9_HOME/index.toml` (ADR 0005): which folders are projects, here and on other machines (ADR 0025).
The two are lists of their own, so that nothing takes a path on another machine for one here.

A project is known by its uuid (ADR 0026); an entry that is removed is gone. Paths are stored resolved, so symlinked
spellings map to one entry. No locking: concurrent registrations are a usage error.
"""

from __future__ import annotations

import datetime as dt
import os
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import click

from . import env


class IndexCorrupt(click.ClickException):
    pass


class IndexOld(click.ClickException):
    """The index still has numbers (before standard 5). It is read, but not written: the numbers are what translates cl9d's
    records, so only `cl9 global doctor --fix` rewrites it, after them (ADR 0026)."""

    def __init__(self) -> None:
        super().__init__("the index still has numbers: run `cl9 global doctor --fix` first; nothing was written to it")


@dataclass
class Entry:
    uuid: str
    path: str
    registered: str = ""


@dataclass
class RemoteEntry:
    """A project on another machine. The uuid says which it is, the location only where to look."""
    uuid: str
    location: str  # ssh://[user@]server[:port]/path
    name: str = ""  # as last seen, for when the machine is not reached
    seen: str = ""


@dataclass
class Index:
    """A set of projects: the order means nothing."""

    projects: list[Entry] = field(default_factory=list)  # here
    old: bool = False  # it still has numbers
    numbers: dict[int, str] = field(default_factory=dict)  # of an old index: number -> uuid, also of removed entries
    remote: list[RemoteEntry] = field(default_factory=list)  # on other machines: no local command looks at these

    def by_uuid(self, uuid: str) -> Entry | None:
        return next((e for e in self.projects if uuid and e.uuid == uuid), None)

    def by_path(self, path: Path) -> Entry | None:
        p = str(path.resolve())
        return next((e for e in self.projects if e.path == p), None)

    def register(self, uuid: str, path: Path) -> Entry:
        e = Entry(uuid, str(path.resolve()), dt.datetime.now().astimezone().isoformat(timespec="seconds"))
        self.projects.append(e)
        return e

    def save(self) -> None:
        if self.old:
            raise IndexOld
        q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        out = ""
        for e in self.projects:
            out += f"\n[[project]]\nuuid = {q(e.uuid)}\npath = {q(e.path)}\n"
            if e.registered:
                out += f"registered = {q(e.registered)}\n"
        for r in self.remote:
            out += f"\n[[remote]]\nuuid = {q(r.uuid)}\nlocation = {q(r.location)}\nname = {q(r.name)}\nseen = {q(r.seen)}\n"
        path = file()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="index.", suffix=".tmp")  # `cl9 list` writes too, also twice at once
        with os.fdopen(fd, "w") as f:
            f.write(out.lstrip("\n"))
        os.chmod(tmp, path.stat().st_mode & 0o777 if path.exists() else 0o644)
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
    rows = data.get("project", [])
    # before standard 5 (ADR 0026) there were numbers, and removed projects stayed; those are not projects
    old = "next_id" in data or any("id" in p or "removed" in p for p in rows)
    entries = [Entry(p["uuid"], p["path"], _ts(p.get("registered", ""))) for p in rows if not p.get("removed")]
    remote = [RemoteEntry(r["uuid"], r["location"], r.get("name", ""), _ts(r.get("seen", ""))) for r in data.get("remote", [])]
    return Index(entries, old, {int(p["id"]): p["uuid"] for p in rows if "id" in p}, remote)


def _ts(v: object) -> str:
    return v.isoformat() if isinstance(v, dt.datetime) else str(v)
