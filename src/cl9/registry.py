"""The registry across machines (ADR 0025): the index names projects here and on others, and every machine is the authority over
its own folders. Here the others are asked, over SSH, and what they say is data: known fields only, without control characters.
Registries are never synchronized: only `import ssh://server` reads another one.

When a project was last reached, and its name then, is in `state/seen.json`: written often, and nothing is lost with it.

An index without projects elsewhere never starts ssh."""

from __future__ import annotations

import datetime as dt
import glob
import json
import os
import socket
import tempfile
import threading
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeAlias

import click

from . import env, index, location, projects
from .location import Location
from .manifest import MANIFEST, Manifest, ManifestError
from .migration import Record, hindrance, in_migration
from .project import Project
from .providers import ssh

LOCAL = "local"  # what lists call this machine
MISSING = "(manifest missing)"  # what `list` says instead of a name
PROBLEMS = {ssh.NotReached: "not reached", ssh.NoCl9: "no cl9 there", ssh.BrokenOff: "broken off", ssh.TooMuch: "wrong answer"}
# what is wrong at a location, as `_look` says it; other machines read these
NOTHING, OTHER, MOVED = "nothing at the location", "another project there", "moved away"  # the project is not there
CLOSED, BROKEN = "folder cannot be read", "manifest cannot be read"  # it may well be
GONE = (NOTHING, OTHER, MOVED)
NOT_THERE = 96  # exit code of `_at` when the project is not at the path
LOOK_LIMIT = 1024 * 1024  # bytes another machine may answer `_look` with: thousands of projects
NAME_LIMIT, TEXT_LIMIT = 200, 4096  # characters of a name, and of anything else in that answer


# ---- last seen ----------------------------------------------------------------------------------

def _seen_file() -> Path:
    return env.home() / "state" / "seen.json"


def seen() -> dict[str, tuple[str, str]]:
    """uuid -> when it was last reached, and its name then. A broken file is an empty one."""
    try:
        data = json.loads(_seen_file().read_text())
        return {uuid: (ssh.clean(row["seen"]), ssh.clean(row["name"])) for uuid, row in data.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


_saving = threading.Lock()  # the web UI reaches several machines at once


def saw(names: dict[str, str]) -> None:
    """These projects, by uuid and name, have been reached now."""
    if not names:
        return
    with _saving:
        _save_seen(names)


def _save_seen(names: dict[str, str]) -> None:
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    data = seen() | {uuid: (now, name) for uuid, name in names.items()}
    path = _seen_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="seen.", suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump({uuid: {"seen": at, "name": name} for uuid, (at, name) in data.items()}, f)
        os.replace(tmp, path)
    except OSError:
        pass  # e.g. an isolated agent: this state is the operator's


# ---- looking at folders -------------------------------------------------------------------------

def _at_path(path: Path) -> dict:
    """What is at this folder: the project, what its agent does, or what is wrong."""
    row = {"path": str(path), "uuid": "", "project": "", "agent": None, "outdated": False, "problem": ""}
    try:
        os.listdir(path)
        if not (path / MANIFEST).is_file():
            return row | {"problem": NOTHING}
        m = Manifest.load(path)
        record = Record.load(path)
    except (FileNotFoundError, NotADirectoryError):
        return row | {"problem": NOTHING}
    except PermissionError:
        return row | {"problem": CLOSED}
    except (ManifestError, RuntimeError):
        return row | {"problem": BROKEN}
    if not m.uuid:
        return row | {"problem": BROKEN}
    agent = Project(path, m).agent
    rec = agent.status()
    row |= {"labels": {k: v for k, v in m.selector_labels().items() if isinstance(v, str)}, "standard": m.standard}
    if line := in_migration(path):  # only when there is one: fields are only added
        row["migration"] = line
    return row | {"uuid": m.uuid, "project": m.name, "agent": rec.state if rec else None,
                  "outdated": bool(rec and agent.outdated()), "problem": MOVED if record and record.moved else ""}


def look(asked: Sequence[str]) -> list[dict]:
    """What is at these paths and patterns, or without any at the folders of this machine's own registry: a row for each,
    with the path or pattern it answers (`asked`). Other machines read this (`cl9 _look`): fields are only added."""
    rows = []
    for pattern in asked or [e.path for e in index.load().projects]:
        text = os.path.expanduser(pattern)
        if asked and any(c in text for c in "*?[") and not os.path.exists(text):
            folders = [f for f in sorted(glob.glob(text)) if os.path.isdir(f)]
        else:
            folders = [] if os.path.isfile(text) else [text]  # the shell gives files too
        rows += [{"asked": pattern, **_at_path(Path(f).resolve())} for f in folders]
    return rows


# ---- asking another machine ---------------------------------------------------------------------

def _text(row: dict, key: str) -> str:
    """A name, which is only shown, is cut; anything else that is too long is wrong: a cut path is another one."""
    value = row.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key!r} is no text")  # noqa: TRY004 - all of a wrong answer is one kind of error
    if key == "project":
        return ssh.clean(value[:NAME_LIMIT])
    if len(value) > TEXT_LIMIT:
        raise ValueError(f"{key!r} is too long")
    return ssh.clean(value)


def _rows(data: object) -> list[dict]:
    """The answer of `_look`, checked. ValueError."""
    if not isinstance(data, list):
        raise ValueError("not a list")  # noqa: TRY004
    out = []
    for row in data:
        if not isinstance(row, dict):
            raise ValueError("not a list of folders")  # noqa: TRY004
        kept = {k: _text(row, k) for k in ("asked", "path", "uuid", "project", "problem")}
        agent, outdated = row.get("agent"), row.get("outdated")
        if not isinstance(agent, str | None) or agent is not None and len(agent) > TEXT_LIMIT or not isinstance(outdated, bool):
            raise ValueError("not an agent's state")
        if not kept["path"].startswith("/") or not (kept["problem"] or projects.UUID.fullmatch(kept["uuid"])):
            raise ValueError("a project without a uuid or an absolute path")
        if "migration" in row:
            kept["migration"] = _text(row, "migration")
        if "labels" in row:
            labels, standard = row["labels"], row.get("standard")
            if not isinstance(labels, dict) or not isinstance(standard, int) or \
                    not all(isinstance(v, str) and len(k) <= TEXT_LIMIT and len(v) <= TEXT_LIMIT for k, v in labels.items()):
                raise ValueError("not a project's labels")
            kept |= {"labels": {ssh.clean(k): ssh.clean(v) for k, v in labels.items()}, "standard": standard}
        out.append({**kept, "agent": ssh.clean(agent) if agent is not None else None, "outdated": outdated})
    return out


@dataclass
class Answer:
    """What a machine answered, or why not."""
    rows: list[dict] = field(default_factory=list)
    problem: str = ""  # "" | "not reached" | "no cl9 there" | "broken off" | "wrong answer"
    detail: str = ""


def _ask(machine: Location, paths: Sequence[str]) -> Answer:
    try:
        # the paths are matched against `asked`, so they go as they are
        r = ssh.ask(machine.host, ["_look", "--json", "--", *paths], port=machine.port, limit=LOOK_LIMIT)
        if r.returncode != 0:
            raise ValueError(f"`cl9 _look` there exited {r.returncode}: {ssh.clean(r.stderr.strip()[-200:])}")
        return Answer(_rows(json.loads(r.stdout)))
    except ssh.SshError as e:
        return Answer(problem=PROBLEMS[type(e)], detail=str(e))
    except (ValueError, RecursionError) as e:
        return Answer(problem="wrong answer", detail=str(e))


def ask(wanted: dict[Location, list[str]]) -> dict[Location, Answer]:
    """Each machine once, all at the same time, for its paths (none: its own registry)."""
    if not wanted:
        return {}
    with ThreadPoolExecutor(len(wanted)) as pool:
        return dict(zip(wanted, pool.map(_ask, wanted, wanted.values()), strict=True))


def where(entry: index.RemoteEntry) -> Location:
    try:
        at = location.parse(entry.location)
    except ValueError:
        at = None
    if at is None or not at.path:
        raise click.ClickException(f"{index.file()}: {entry.location!r} is no location of a project")
    return at


def located(entry: index.RemoteEntry) -> Location | None:
    """`where`, or None for an entry that is no location: the web UI shows the others."""
    try:
        return where(entry)
    except click.ClickException:
        return None


def _ask_for(ats: Sequence[Location]) -> dict[Location, Answer]:
    wanted: dict[Location, list[str]] = {}
    for at in ats:
        wanted.setdefault(at.machine, []).append(at.path)
    return ask(wanted)


def _state(at: Location, uuid: str, answers: dict[Location, Answer]) -> tuple[str, dict]:
    """What is wrong with the project at this location, by the machine's answer, and the row for it."""
    a = answers[at.machine]
    if a.problem:
        return a.problem, {}
    row = next((r for r in a.rows if r["asked"] == at.path), None)
    if row is None:
        return NOTHING, {}
    if not row["problem"] and row["uuid"] != uuid:
        return OTHER, row
    return row["problem"], row


def node(at: Location | None) -> str:
    """The attribute `node` (ADR 0025 §10): the server's name as in the location, for this node the short host name."""
    return at.server if at else socket.gethostname().split(".")[0]


def entries(local: bool) -> list[tuple[str, str, Location | None, str]]:
    """uuid, name, location (None: here) and path of every entry of the registry; with `local`, of this machine's only."""
    out: list[tuple[str, str, Location | None, str]] = [(e.uuid, m.name if m else "", None, e.path) for e, m in projects.registered()]
    if not local:
        known = seen()
        out += [(r.uuid, known.get(r.uuid, ("", ""))[1], at := where(r), at.path) for r in index.load().remote]
    return out


def handles() -> list[tuple[str, str]]:
    """uuid and name of every entry, which short uuids have to tell apart."""
    return [(uuid, name) for uuid, name, _, _ in entries(local=False)]


# ---- which project ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Place:
    """One project at one place."""
    uuid: str
    name: str
    path: str  # on its machine
    at: Location | None = None  # None: here

    def __str__(self) -> str:
        return str(self.at) if self.at else self.path


def find(which: str, local: bool) -> Place:
    """The one project in the registry that `which` means (ADR 0026); with `local`, here only. LookupError says why there is
    none: it never picks one, also not between two places of one uuid."""
    places = [Place(uuid, name, path, at) for uuid, name, at, path in entries(local)]
    hs = [(p.uuid, p.name) for p in places]
    uuids = {places[n].uuid.casefold() for n in projects.fitting(which, hs)}
    fits = [p for p in places if p.uuid.casefold() in uuids]
    if len(fits) == 1:
        return fits[0]
    if not fits:
        raise LookupError(f"{projects.unfit(which)}; nothing ran")
    lines = "".join(f"\n  {projects.shorten(p.uuid, hs)}  {p.name or MISSING}  {p}" for p in fits)
    why = "one uuid is in several places" if len(uuids) == 1 else "say which by its uuid"
    raise LookupError(f"{which!r} fits several projects, {why}; nothing ran:{lines}")


def attach(at: Location, args: list[str], stdin: bytes | None = None) -> int:
    """Run `cl9 ARGS` on that machine; its exit code. In the user's terminal, or with `stdin` given that as its input, nothing
    asked, and its output passed on line by line."""
    try:
        return ssh.attach(at.host, args, port=at.port) if stdin is None else ssh.relay(at.host, args, stdin, port=at.port)
    except ssh.NotReached as e:
        raise click.ClickException(f"{at.label}: not reached, nothing ran: {e}") from None
    except ssh.NoCl9 as e:
        raise click.ClickException(f"{at.label}: no cl9 there, nothing ran: {e}") from None
    except ssh.BrokenOff as e:
        raise click.ClickException(f"{at.label}: {e}; it is not known whether the command was carried out") from None


def run(place: Place, words: list[str], stdin: bytes | None = None, once: dict[str, str] | None = None) -> int:
    """Run `cl9 WORDS` for a project on another machine; its exit code. `once`: arguments of a broadcast. See `attach`."""
    at = place.at
    assert at is not None
    code = attach(at, ["_at", *(f"--once={k}={v}" for k, v in (once or {}).items()), at.path, place.uuid, *words], stdin)
    if code == NOT_THERE:
        raise click.ClickException(f"{place.name or place.uuid} is not at {at}; nothing ran. If it has moved, "
                                   "`cl9 registry import` tells the registry where to")
    saw({place.uuid: place.name})
    return code


# ---- watching a project (ADR 0025 §8) -----------------------------------------------------------

# for the web UI, which asks here and not the provider
Session: TypeAlias = ssh.Session
SshError: TypeAlias = ssh.SshError
clean = ssh.clean

def watch(at: Location, uuid: str) -> ssh.Session:
    """`cl9 _watch` for the project at this location, kept running. SshError when ssh cannot start."""
    return ssh.Session(at.host, ["_watch", "--", at.path, uuid], port=at.port)


def why_ended(session: ssh.Session) -> str:
    """Wait for a session that was not ended from here to be over, and say what happened."""
    try:
        code = session.result()
    except ssh.SshError as e:
        return PROBLEMS[type(e)]
    if code == NOT_THERE:
        return "not at its location"
    if code == 2:  # click's "no such command"
        return "its cl9 is too old for this: update it there"
    return PROBLEMS[ssh.NotReached if code < 0 and not session.started else ssh.BrokenOff]  # killed before anything ran


# ---- import -------------------------------------------------------------------------------------

@dataclass
class Importing:
    new: list[Place] = field(default_factory=list)  # to add, once the owner agreed
    moved: list[Place] = field(default_factory=list)  # known, to be found here from now on: once the owner agreed
    errors: list[str] = field(default_factory=list)
    passed: int = 0


def _pattern(text: str) -> bool:
    return any(c in text for c in "*?[") and not os.path.exists(os.path.expanduser(text))


def _gather(locations: Sequence[str], out: Importing) -> list[Place]:
    """The projects at these locations; what was wrong goes into `out`."""
    here: list[str] = []
    there: dict[Location, list[str] | None] = {}  # machine -> its paths and patterns; None: its whole registry
    for text in locations:
        try:
            at = location.parse(text)
        except ValueError as e:
            raise click.UsageError(str(e)) from None
        if at is None:
            here.append(text)
        elif not at.path:
            there[at] = None
        elif (paths := there.setdefault(at.machine, [])) is not None:
            paths.append(at.path)
    answers: list[tuple[Location | None, list[dict]]] = [(None, look(here) if here else [])]
    for machine, a in ask({m: paths or [] for m, paths in there.items()}).items():
        if a.problem:
            out.errors.append(f"{machine.label}: {a.problem}: {a.detail}; nothing added from it")
        else:
            answers.append((machine, a.rows))
    found = []
    for machine, rows in answers:
        for r in rows:
            if r["problem"]:
                out.passed += 1
                continue
            at = machine and Location(machine.server, machine.user, machine.port, r["path"])
            found.append(Place(r["uuid"], r["project"], r["path"], at))
    return list(dict.fromkeys(found))


def plan_import(locations: Sequence[str]) -> Importing:
    """What `import` would do. Changes no entry."""
    idx = index.load()
    if idx.old:
        raise index.IndexOld
    out = Importing()
    found = _gather(locations, out)
    if not found and not out.errors and len(locations) == 1 and not _pattern(locations[0]):
        at = location.parse(locations[0])
        if at is None or at.path:
            out.errors.append(f"{locations[0]} is not a cl9 project")
    by_uuid: dict[str, list[Place]] = {}
    for p in found:
        by_uuid.setdefault(p.uuid, []).append(p)
    elsewhere = {r.uuid: where(r) for r in idx.remote}
    answers = _ask_for([elsewhere[u] for u, ps in by_uuid.items() if u in elsewhere and any(p.at != elsewhere[u] for p in ps)])
    for uuid, places in by_uuid.items():
        if len(places) > 1:
            out.errors.append(f"one uuid in several places, none added: {', '.join(map(str, places))}")
        else:
            _place(places[0], idx, elsewhere.get(uuid), answers, out)
    return out


def _place(p: Place, idx: index.Index, elsewhere: Location | None, answers: dict[Location, Answer], out: Importing) -> None:
    """Whether one project is new, known, at another place now, or in two places."""
    if p.at is None and (why := hindrance(Path(p.path))):
        out.errors.append(f"{p}: {why}; not added")
        return
    entry = idx.by_uuid(p.uuid)
    twice = lambda other, more="": out.errors.append(f"{p.name}: its uuid is registered at {other}{more}; {p} is not added")
    if entry is not None:
        if p.at is None and entry.path == p.path:
            saw({p.uuid: p.name})
            return
        row = _at_path(Path(entry.path))
        if row["problem"] in GONE or not row["problem"] and row["uuid"] != p.uuid:
            out.moved.append(p)
        else:  # it is there, or that cannot be told
            twice(entry.path, f", and there: {row['problem']}" if row["problem"] else "")
    elif elsewhere is None:
        out.new.append(p)
    elif p.at == elsewhere:
        saw({p.uuid: p.name})
    else:
        state, _ = _state(elsewhere, p.uuid, answers)
        if not state:
            twice(elsewhere)
        elif state in GONE:
            out.moved.append(p)
        else:
            twice(elsewhere, f", and that is {state}")


def apply(places: list[Place]) -> None:
    """Record them at their places, and nowhere else. The index is read anew: the owner may have taken a while."""
    idx = index.load()
    for p in places:
        old = idx.by_uuid(p.uuid)
        idx.remote = [r for r in idx.remote if r.uuid != p.uuid]
        if p.at is None:
            if old:
                old.path = p.path
            else:
                idx.register(p.uuid, Path(p.path))
        else:
            if old:
                idx.projects.remove(old)
            idx.remote.append(index.RemoteEntry(p.uuid, str(p.at)))
    idx.save()
    saw({p.uuid: p.name for p in places})


def made(at: Location) -> Place:
    """The project `cl9 init` has just made on another machine."""
    a = _ask(at.machine, [at.path])
    rows = [r for r in a.rows if not r["problem"]]
    if len(rows) != 1:
        raise click.ClickException(f"{at.label}: made there, but not added here ({a.detail or 'not found'}): `cl9 registry import {at}`")
    r = rows[0]
    return Place(r["uuid"], r["project"], r["path"], Location(at.server, at.user, at.port, r["path"]))


# ---- list, refresh, global doctor ---------------------------------------------------------------

def view(only: Location | None = None) -> tuple[list[dict], list[str]]:
    """The rows of `cl9 list` for the projects elsewhere, each machine asked once, and what is wrong with a machine. `only`:
    of this machine."""
    entries = index.load().remote
    if only:
        entries = [r for r in entries if (at := located(r)) and at.machine == only]
    ats = [(r.uuid, where(r)) for r in entries]
    answers = _ask_for([at for _, at in ats])
    known = seen()
    out, names = [], {}
    for uuid, at in ats:
        state, row = _state(at, uuid, answers)
        name = row["project"] if row and not state else known.get(uuid, ("", ""))[1] or MISSING
        if not state:
            names[uuid] = name
        out.append({"project": name, "uuid": uuid, "agent": row["agent"] if not state else None,
                    "outdated": bool(not state and row["outdated"]), "path": at.path, "machine": at.label,
                    "reached": not answers[at.machine].problem, "problem": state,
                    **({"migration": row["migration"]} if row.get("migration") else {})})
    saw(names)
    after = seen()
    for p in out:
        p["seen"] = after.get(p["uuid"], ("", ""))[0] or None
    return out, [f"{m.label}: {a.problem}: {a.detail}" for m, a in answers.items() if a.problem]


def reach(wanted: Sequence[tuple[str, Location]]) -> list[tuple[str, dict]]:
    """For `broadcast`, of each of these projects, by uuid and location: why it cannot be run there, else "" and what its
    machine says of it, with `labels` and `standard`. Each machine is asked once, all at the same time."""
    answers = _ask_for([at for _, at in wanted])
    out, names = [], {}
    for uuid, at in wanted:
        state, row = _state(at, uuid, answers)
        if not state and "labels" not in row:
            state = "its cl9 is too old for broadcast: update it there"
        if not state:
            names[uuid] = row["project"]
        elif detail := answers[at.machine].detail:
            state = f"{state}: {detail}"
        out.append((state, row))
    saw(names)
    return out


def refresh(local: bool) -> list[tuple[str, str, str, str]]:
    """Go to every project of the registry; note those that are there, and return uuid, name, location and what is wrong
    of the others."""
    found = entries(local)
    answers = _ask_for([at for _, _, at, _ in found if at])
    failed, names = [], {}
    for uuid, name, at, path in found:
        if at:
            state, row = _state(at, uuid, answers)
        else:
            row = _at_path(Path(path))
            state = row["problem"] or (OTHER if row["uuid"] != uuid else "")
        if state:
            failed.append((uuid, name or seen().get(uuid, ("", ""))[1], str(at or path), state))
        else:
            names[uuid] = row["project"]
    saw(names)
    return failed


def gone() -> tuple[list[tuple[index.RemoteEntry, str]], list[str]]:
    """For `global doctor`: the entries whose machine was reached and has not the project at its location, and what could not be
    told."""
    entries = index.load().remote
    answers = _ask_for([where(r) for r in entries])
    out, warns = [], [f"{m.label}: {a.problem}: its entries are not checked ({a.detail})" for m, a in answers.items() if a.problem]
    for r in entries:
        at = where(r)
        state, _ = _state(at, r.uuid, answers)
        if state in GONE:
            out.append((r, f"gone, {state}: {r.location}"))
        elif state and not answers[at.machine].problem:
            warns.append(f"{r.location}: {state}: see there")
    return out, warns
