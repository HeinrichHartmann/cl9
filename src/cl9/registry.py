"""The registry across machines (ADR 0025): the index names projects here and on others, and every machine is the authority over
its own folders. Here the others are asked, over SSH, and what they say is data: known fields only, without control characters.
Registries are never synchronized: only `import ssh://server` reads another one.

What the registry keeps are facts, which `import`, `init` and `refresh` observe (ADR 0031 §7). When a project was last reached
is in `state/seen.json`: written often, and nothing is lost with it.

An index without projects elsewhere never starts ssh."""

from __future__ import annotations

import glob
import json
import os
import socket
import tempfile
import threading
from collections.abc import Collection, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeAlias

import click

from . import env, index, location, projects
from .location import Location
from .manifest import MANIFEST, Manifest, ManifestError, manifest_file, worktree
from .migration import Record, exported, hindrance, in_migration
from .migrations import m0006
from .project import Project
from .providers import ssh

LOCAL = "local"  # what lists call this machine
MISSING = "(manifest missing)"  # what `list` says instead of a name
PROBLEMS = {ssh.NotReached: "not reached", ssh.NoCl9: "no cl9 there", ssh.BrokenOff: "broken off", ssh.TooMuch: "wrong answer"}
# what is wrong at a location, as `_look` says it; other machines read these
NOTHING, OTHER, MOVED = "nothing at the location", "another project there", "moved away"  # the project is not there
EXPORTED = "exported"  # the folder is, the project is not
CLOSED, BROKEN = "folder cannot be read", "manifest cannot be read"  # it may well be
GONE = (NOTHING, OTHER, MOVED, EXPORTED)
NOT_THERE = 96  # exit code of `_at` when the project is not at the path
LOOK_LIMIT = 1024 * 1024  # bytes another machine may answer `_look` with: thousands of projects
NAME_LIMIT, TEXT_LIMIT = 200, 4096  # characters of a name, and of anything else in that answer


# ---- last seen ----------------------------------------------------------------------------------

def _seen_file() -> Path:
    return env.home() / "state" / "seen.json"


def seen() -> dict[str, str]:
    """uuid -> when it was last reached. A broken file is an empty one."""
    try:
        data = json.loads(_seen_file().read_text())
        return {uuid: ssh.clean(row["seen"]) for uuid, row in data.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


_saving = threading.Lock()  # the web UI reaches several machines at once


def saw(uuids: Iterable[str]) -> None:
    """These projects have been reached now."""
    reached = list(uuids)
    if not reached:
        return
    with _saving:
        _save_seen(reached)


def _save_seen(uuids: list[str]) -> None:
    data = seen() | dict.fromkeys(uuids, index.now())
    path = _seen_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="seen.", suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump({uuid: {"seen": at} for uuid, at in data.items()}, f)
        os.replace(tmp, path)
    except OSError:
        pass  # e.g. an isolated agent: this state is the operator's


# ---- looking at folders -------------------------------------------------------------------------

def _tell(file: Path) -> None:
    """OSError when it cannot be told whether the file is there. `Path.is_file` does not say: from Python 3.14 on it is False
    also for what may not be looked at."""
    try:
        os.stat(file)
    except (FileNotFoundError, NotADirectoryError):
        pass


def _at_path(path: Path) -> dict:
    """What is at this folder: the project, what its agent does, or what is wrong."""
    row = {"path": str(path), "uuid": "", "project": "", "agent": None, "outdated": False, "problem": ""}
    try:
        os.listdir(path)
        for file in (path / MANIFEST, path / m0006.OLD):  # silence is not absence (ADR 0031 §7)
            _tell(file)
        if not manifest_file(path):
            return row | {"problem": NOTHING}
        m = Manifest.load(path)
        record = Record.load(path)
    except (FileNotFoundError, NotADirectoryError):
        return row | {"problem": NOTHING}
    except OSError:  # no permission, a broken mount: it may well be there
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
                  "outdated": bool(rec and agent.outdated()), "problem": MOVED if record and record.moved else EXPORTED if exported(path) else ""}


def look(asked: Sequence[str]) -> list[dict]:
    """What is at these paths and patterns, or without any at the folders of this machine's own registry: a row for each,
    with the path or pattern it answers (`asked`). Other machines read this (`cl9 _look`): fields are only added."""
    rows = []
    for pattern in asked or list(dict.fromkeys(e.path for e in index.load().projects)):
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
        answers = dict(zip(wanted, pool.map(_ask, wanted, wanted.values()), strict=True))
    index.note_unreached({str(m): not a.problem for m, a in answers.items()})
    return answers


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


def state_of(idx: index.Index, e: index.Entry | index.RemoteEntry, unreached: Collection[str]) -> str:
    """active, stopped or unknown: read from the facts, never stored (ADR 0031 §7)."""
    return "stopped" if idx.stopped(e) else "unknown" if index.node_of(e.place) in unreached else "active"


def entries(local: bool, stopped: bool = False) -> list[tuple[str, str, Location | None, str]]:
    """uuid, name, location (None: here) and path of the entries of the registry; with `local`, of this machine's only, with
    `stopped` also of those that are stopped."""
    out: list[tuple[str, str, Location | None, str]] = [(e.uuid, m.name if m else "", None, e.path)
                                                        for e, m in projects.registered(stopped)]
    if not local:
        idx = index.load()
        out += [(r.uuid, r.name, at := where(r), at.path) for r in idx.remote if stopped or not idx.stopped(r)]
    return out


def handles() -> list[tuple[str, str]]:
    """uuid and name of every entry, which short uuids have to tell apart."""
    return [(uuid, name) for uuid, name, _, _ in entries(local=False, stopped=True)]


def name_of(uuid: str) -> str:
    """The name the registry has for this uuid."""
    return next((e.name for e in index.load().entries() if e.uuid == uuid and e.name), "")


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


def find(which: str, local: bool, among_stopped: bool = True) -> Place:
    """The one project in the registry that `which` means (ADR 0026); with `local`, here only. LookupError says why there is
    none: it never picks one, also not between two places of one uuid."""
    def fitting(stopped: bool) -> list[Place]:
        places = [Place(uuid, name, path, at) for uuid, name, at, path in entries(local, stopped)]
        uuids = {places[n].uuid.casefold() for n in projects.fitting(which, [(p.uuid, p.name) for p in places])}
        return [p for p in places if p.uuid.casefold() in uuids]

    fits = fitting(False) or (fitting(True) if among_stopped else [])  # a stopped entry only when no other fits
    hs = handles()
    if len(fits) == 1:
        return fits[0]
    if not fits:
        raise LookupError(f"{projects.unfit(which)}; nothing ran")
    lines = "".join(f"\n  {projects.shorten(p.uuid, hs)}  {p.name or MISSING}  {p}" for p in fits)
    why = "one uuid is in several places" if len({p.uuid.casefold() for p in fits}) == 1 else "say which by its uuid"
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
    saw([place.uuid])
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
    back: list[Place] = field(default_factory=list)  # stopped, and there again: once the owner agreed
    replaced: set[tuple[str, str]] = field(default_factory=set)  # uuid and location of entries `moved` takes the place of
    warns: list[str] = field(default_factory=list)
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
    # the other locations on other machines of what is found, which are asked whether the project is still there
    others = [where(r) for r in idx.remote if r.uuid in by_uuid and not idx.stopped(r)
              and any(str(p) != r.location for p in by_uuid[r.uuid])]
    answers = _ask_for(others)
    for places in by_uuid.values():
        if len(places) > 1:
            out.errors.append(f"one uuid in several places, none added: {', '.join(map(str, places))}")
        else:
            _place(places[0], idx, answers, out)
    return out


def _place(p: Place, idx: index.Index, answers: dict[Location, Answer], out: Importing) -> None:
    """Whether one project is new, known, at another place now, there again, or active in two places."""
    if p.at is None:
        folder = Path(p.path)
        why = hindrance(folder) or projects.nested(folder) or ("a git worktree is no project of its own" if worktree(folder) else "")
        if why:
            out.errors.append(f"{p}: {why}; not added")
            return
    known = [e for e in idx.entries() if e.uuid == p.uuid]
    if same := next((e for e in known if e.place == str(p)), None):
        if idx.stopped(same):
            out.back.append(p)
        else:
            saw([p.uuid])
        return
    there = []  # where it is active as well, or may be
    for e in known:
        if idx.stopped(e):
            continue
        if isinstance(e, index.RemoteEntry):
            state, _ = _state(where(e), p.uuid, answers)
        else:
            row = _at_path(Path(e.path))
            state = row["problem"] or (OTHER if row["uuid"] != p.uuid else "")
        if state not in GONE:
            there.append(e.place + (f" (and that is {state})" if state else ""))
    if there:
        out.new.append(p)
        out.warns.append(f"{p.name}: also at {', '.join(there)}: one uuid at two locations is an error, and cl9 does not "
                         "choose; `cl9 registry forget` what is not the project")
    elif known:
        out.moved.append(p)
        out.replaced |= {(p.uuid, e.place) for e in known}
    else:
        out.new.append(p)


def apply(places: list[Place], replaced: Collection[tuple[str, str]] = (), only: bool = False) -> None:
    """Record them, found now, at their places. Entries of the same uuid that are stopped, or in `replaced`, or with `only` all
    of them, are dropped. A node that something is added from is not retired; its other projects are noted as not there, until
    `refresh` sees them. The index is read anew: the owner may have taken a while."""
    idx = index.load()
    back = {str(p.at.machine) for p in places if p.at} & idx.retired.keys()
    for r in idx.remote:
        if index.node_of(r.location) in back:
            r.found, r.observed = False, index.now()
    for node in back:
        del idx.retired[node]
    for p in places:
        text = str(p)
        keep = lambda e, uuid=p.uuid, text=text: e.uuid != uuid or not (
            only or e.place == text or idx.stopped(e) or (uuid, e.place) in replaced)
        idx.projects, idx.remote = [e for e in idx.projects if keep(e)], [r for r in idx.remote if keep(r)]
        if p.at is None:
            idx.register(p.uuid, Path(p.path), p.name)
        else:
            idx.remote.append(index.RemoteEntry(p.uuid, text, p.name, True, index.now()))
    idx.save()
    saw(p.uuid for p in places)


def imported(at: Location, uuid: str) -> Place:
    """The project `cl9 import` has just opened on another machine, found in the registry there."""
    a = _ask(at.machine, [])
    rows = [r for r in a.rows if r["uuid"] == uuid and not r["problem"]]
    if len(rows) != 1:
        raise click.ClickException(f"{at.label}: imported there, but not added here ({a.detail or 'not found'}): `cl9 registry import {at}`")
    r = rows[0]
    return Place(uuid, r["project"], r["path"], Location(at.server, at.user, at.port, r["path"]))


def gone(uuid: str, place: str) -> None:
    """Note that the project is no longer at this place: it was just exported."""
    idx = index.load()
    if found := [e for e in idx.entries() if (e.uuid, e.place) == (uuid, place)]:
        for e in found:
            e.found, e.observed = False, index.now()
        idx.save()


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
    """The rows of `cl9 list` for the projects elsewhere that are not stopped, each machine asked once, and what is wrong with a
    machine. `only`: of this machine."""
    idx = index.load()
    entries = [r for r in idx.remote if not idx.stopped(r)]
    if only:
        entries = [r for r in entries if (at := located(r)) and at.machine == only]
    ats = [(r, where(r)) for r in entries]
    answers = _ask_for([at for _, at in ats])
    out, reached = [], []
    for r, at in ats:
        state, row = _state(at, r.uuid, answers)
        name = row["project"] if row and not state else r.name or MISSING
        if not state:
            reached.append(r.uuid)
        out.append({"project": name, "uuid": r.uuid, "agent": row["agent"] if not state else None,
                    "outdated": bool(not state and row["outdated"]), "path": at.path, "machine": at.label,
                    "reached": not answers[at.machine].problem, "problem": state,
                    **({"migration": row["migration"]} if row.get("migration") else {})})
    saw(reached)
    after = seen()
    for p in out:
        p["seen"] = after.get(p["uuid"]) or None
    return out, [f"{m.label}: {a.problem}: {a.detail}" for m, a in answers.items() if a.problem]


def reach(wanted: Sequence[tuple[str, Location]]) -> list[tuple[str, dict]]:
    """For `broadcast`, of each of these projects, by uuid and location: why it cannot be run there, else "" and what its
    machine says of it, with `labels` and `standard`. Each machine is asked once, all at the same time."""
    answers = _ask_for([at for _, at in wanted])
    out, reached = [], []
    for uuid, at in wanted:
        state, row = _state(at, uuid, answers)
        if not state and "labels" not in row:
            state = "its cl9 is too old for broadcast: update it there"
        if not state:
            reached.append(uuid)
        elif detail := answers[at.machine].detail:
            state = f"{state}: {detail}"
        out.append((state, row))
    saw(reached)
    return out


@dataclass
class Observed:
    """One thing `refresh` has to say of an entry."""
    uuid: str
    name: str
    place: str
    text: str
    failed: bool = False  # it could not be looked at


def refresh(local: bool) -> list[Observed]:
    """Look at every entry: a folder here, or on a machine that answers, is found or not there, and that is noted. What cannot be
    told changes nothing, and no entry is removed. Returns what changed and what could not be looked at. IndexOld: nothing
    could be noted, so nothing is looked at."""
    before = index.load()
    if before.old:
        raise index.IndexOld
    looked = before.projects if local else before.entries()
    ats = {r.location: where(r) for r in looked if isinstance(r, index.RemoteEntry)}
    answers = _ask_for(list(ats.values()))
    out, seen_now, reached = [], {}, []
    for e in looked:
        at = ats.get(e.place) if isinstance(e, index.RemoteEntry) else None
        retired = index.node_of(e.place) in before.retired
        if at:
            problem, row = _state(at, e.uuid, answers)
            if answers[at.machine].problem:
                if not retired:
                    out.append(Observed(e.uuid, e.name, e.place, problem, failed=True))
                continue
        else:
            row = _at_path(Path(e.place))
            problem = row["problem"] or (OTHER if row["uuid"] != e.uuid else "")
        if problem and problem not in GONE:
            out.append(Observed(e.uuid, e.name, e.place, problem, failed=True))
            continue
        name = row["project"] if not problem else e.name
        seen_now[(e.uuid, e.place)] = (not problem, name)
        if not problem:
            reached.append(e.uuid)
        if retired and not problem:
            out.append(Observed(e.uuid, name, e.place, "its node is retired, and it is there"))
        elif e.found and problem:
            out.append(Observed(e.uuid, name, e.place, f"stopped: {problem}"))
        elif not e.found and not problem:
            out.append(Observed(e.uuid, name, e.place, "found again"))
    idx = index.load()  # asking took a while
    now = index.now()
    for e in idx.entries():
        if (e.uuid, e.place) in seen_now:
            e.found, e.name = seen_now[(e.uuid, e.place)]
            e.observed = now
    if seen_now:
        idx.save()
    saw(reached)
    return out


def retire(at: Location) -> int:
    """The owner says this node is gone: note it. Returns how many projects are there. LookupError: the registry has none there."""
    idx, node = index.load(), str(at.machine)
    there = [r for r in idx.remote if index.node_of(r.location) == node]
    if not there:
        known = sorted({index.node_of(r.location) for r in idx.remote})
        raise LookupError(f"the registry has no project on {node}; nothing changed" + (f": it knows {', '.join(known)}" if known else ""))
    idx.retired.setdefault(node, index.now())
    idx.save()
    return len(there)


def forget(which: str) -> list[index.Entry | index.RemoteEntry]:
    """Remove the entries of one uuid, given whole or by its beginning, from the registry, and nothing else. LookupError."""
    idx = index.load()
    entries = idx.entries()
    uuids = {entries[n].uuid for n in projects.fitting(which, [(e.uuid, "") for e in entries])}
    if len(uuids) != 1:
        raise LookupError(f"{which!r} fits several uuids: give more of it" if uuids else
                          f"no entry with the uuid {which!r} (`cl9 list --all`)")
    idx.projects = [e for e in idx.projects if e.uuid not in uuids]
    idx.remote = [r for r in idx.remote if r.uuid not in uuids]
    idx.save()
    return [e for e in entries if e.uuid in uuids]


def check_elsewhere() -> list[str]:
    """For `global doctor`: what the other machines say is wrong with their entries. It changes nothing."""
    idx = index.load()
    entries = [r for r in idx.remote if not idx.stopped(r)]
    answers = _ask_for([where(r) for r in entries])
    warns = [f"{m.label}: {a.problem}: its entries are not checked ({a.detail})" for m, a in answers.items() if a.problem]
    for r in entries:
        at = where(r)
        state, _ = _state(at, r.uuid, answers)
        if state and not answers[at.machine].problem:
            warns.append(f"{r.location}: {state}: " + ("`cl9 registry refresh` notes it" if state in GONE else "see there"))
    return warns
