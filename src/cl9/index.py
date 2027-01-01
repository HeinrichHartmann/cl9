"""The registry, `$CL9_HOME/index.toml` (ADR 0005): the projects this machine knows, here and on other machines (ADR 0025).
The two are lists of their own, so that nothing takes a path on another machine for one here.

An entry keeps facts (ADR 0031 §7): the project's uuid, name, location and the last observation of it, found or not there,
with the time. A node may be `retired`. The state is read from them and never stored. A project is known by its uuid (ADR
0026); one uuid may have several entries, one per location. Paths are stored resolved, so symlinked spellings map to one
entry. No locking: concurrent registrations are a usage error.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import click

from . import env, location
from .manifest import Manifest, ManifestError

FORMAT = 2  # of the file; one without it is converted when it is read


class IndexCorrupt(click.ClickException):
    pass


class IndexOld(click.ClickException):
    """The index still has numbers (before standard 5). It is read, but not written: the numbers are what translates cl9d's
    records, so only `cl9 global doctor --fix` rewrites it, after them (ADR 0026)."""

    def __init__(self) -> None:
        super().__init__("the index still has numbers: run `cl9 global doctor --fix` first; nothing was written to it")


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class Entry:
    """A project here."""
    uuid: str
    path: str
    name: str = ""
    found: bool = True  # the last observation: found at its location, or not there
    observed: str = ""  # its time

    @property
    def place(self) -> str:
        return self.path


@dataclass
class RemoteEntry:
    """A project on another machine. The uuid says which it is, the location only where to look."""
    uuid: str
    location: str  # ssh://[user@]server[:port]/path
    name: str = ""
    found: bool = True
    observed: str = ""

    @property
    def place(self) -> str:
        return self.location


def node_of(text: str) -> str:
    """The machine of a location, as `retired` and `unreached` name it; "" for a folder here."""
    try:
        at = location.parse(text)
    except ValueError:
        return ""
    return str(at.machine) if at else ""


@dataclass
class Index:
    """A set of projects: the order means nothing."""

    projects: list[Entry] = field(default_factory=list)  # here
    old: bool = False  # it still has numbers
    numbers: dict[int, str] = field(default_factory=dict)  # of an old index: number -> uuid, also of removed entries
    remote: list[RemoteEntry] = field(default_factory=list)  # on other machines: no local command looks at these
    retired: dict[str, str] = field(default_factory=dict)  # node -> since when the owner says it is gone
    denied: str = ""  # why it could not be read: then it only looks empty

    def entries(self) -> list[Entry | RemoteEntry]:
        return [*self.projects, *self.remote]

    def stopped(self, e: Entry | RemoteEntry) -> bool:
        return not e.found or node_of(e.place) in self.retired

    def by_uuid(self, uuid: str) -> Entry | None:
        """An entry here of this uuid, one that is not stopped if there is one."""
        found = [e for e in self.projects if uuid and e.uuid == uuid]
        return min(found, key=self.stopped, default=None)

    def by_path(self, path: Path) -> Entry | None:
        p = str(path.resolve())
        return next((e for e in self.projects if e.path == p), None)

    def register(self, uuid: str, path: Path, name: str = "") -> Entry:
        e = Entry(uuid, str(path.resolve()), name, True, now())
        self.projects.append(e)
        return e

    def save(self) -> None:
        if self.old:
            raise IndexOld
        q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        out = f"format = {FORMAT}\n"
        for table, key, entries in (("project", "path", self.projects), ("remote", "location", self.remote)):
            for e in entries:
                out += f"\n[[{table}]]\nuuid = {q(e.uuid)}\nname = {q(e.name)}\n{key} = {q(e.place)}\n"
                out += f"found = {str(e.found).lower()}\nobserved = {q(e.observed)}\n"
        for node, since in self.retired.items():
            out += f"\n[[node]]\nlocation = {q(node)}\nretired = {q(since)}\n"
        _write(file(), out)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f"{path.stem}.", suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def file() -> Path:
    return env.home() / "index.toml"


def backup(*files: Path) -> Path:
    """Copies of those that exist, in a new folder."""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    root = env.home() / "backups"
    root.mkdir(parents=True, exist_ok=True)
    bdir, n = root / stamp, 1
    while True:
        try:
            bdir.mkdir(exist_ok=False)
            break
        except FileExistsError:
            n += 1
            bdir = root / f"{stamp}-{n}"
    for f in files:
        if f.exists():
            shutil.copy2(f, bdir / f.name)
    return bdir


def _backed_up(path: Path) -> bool:
    """Whether a backup holds the file as it is now. OSError."""
    content = path.read_bytes()
    return any(f.read_bytes() == content for f in (env.home() / "backups").glob(f"*/{path.name}"))


def load() -> Index:
    try:
        data = tomllib.loads(file().read_text())
    except FileNotFoundError:
        return Index()
    except PermissionError as e:  # an isolated agent: the index is the operator's
        return Index(denied=f"{file()}: {e.strerror}")
    except tomllib.TOMLDecodeError as e:
        raise IndexCorrupt(f"invalid TOML in {file()}: {e}") from None
    rows = data.get("project", [])
    # before standard 5 (ADR 0026) there were numbers, and removed projects stayed; those are not projects
    old = "next_id" in data or any("id" in p or "removed" in p for p in rows)
    facts = lambda r: (r.get("name", ""), r.get("found", True), r.get("observed", ""))
    entries = [Entry(p["uuid"], p["path"], *facts(p)) for p in rows if not p.get("removed")]
    remote = [RemoteEntry(r["uuid"], r["location"], *facts(r)) for r in data.get("remote", [])]
    idx = Index(entries, old, {int(p["id"]): p["uuid"] for p in rows if "id" in p}, remote,
                {n["location"]: _ts(n["retired"]) for n in data.get("node", [])})
    if data.get("format") != FORMAT and (rows or remote):
        _convert(idx, rows)
    return idx


def _convert(idx: Index, rows: list[dict]) -> None:
    """A file from before the entries kept facts: take the names and times from where they were, and write it anew, after a
    backup. One with numbers is only converted in memory: `global doctor --fix` writes it."""
    seen = _state_json("seen.json", {})
    registered = {p["uuid"]: _ts(p.get("registered", "")) for p in rows}
    for e in idx.entries():
        row = seen.get(e.uuid) if isinstance(seen, dict) else None
        row = row if isinstance(row, dict) else {}
        e.observed = str(row.get("seen") or registered.get(e.uuid, ""))
        e.name = str(row.get("name", ""))
        if isinstance(e, Entry):
            try:
                e.name = Manifest.load(Path(e.path)).name
            except (ManifestError, OSError):
                pass
    if idx.old:
        return
    try:
        if not _backed_up(file()):  # once: a save that fails is tried again at every load
            backup(file())
        idx.save()
    except OSError:
        pass  # not ours to write: what was read holds


def _ts(v: object) -> str:
    return v.isoformat() if isinstance(v, dt.datetime) else str(v)


# ---- nodes that did not answer ------------------------------------------------------------------

def _state_json(name: str, default: object) -> object:
    try:
        return json.loads((env.home() / "state" / name).read_text())
    except (OSError, ValueError):
        return default


def unreached() -> set[str]:
    """The nodes that did not answer the last time they were asked: what is known of their projects is unknown."""
    data = _state_json("unreached.json", [])
    return {n for n in data if isinstance(n, str)} if isinstance(data, list) else set()


def note_unreached(answered: dict[str, bool]) -> None:
    """Which of these nodes answered just now."""
    before = unreached()
    after = (before - {n for n, ok in answered.items() if ok}) | {n for n, ok in answered.items() if not ok}
    if after != before:
        try:
            _write(env.home() / "state/unreached.json", json.dumps(sorted(after)))
        except OSError:
            pass  # e.g. an isolated agent: this state is the operator's
