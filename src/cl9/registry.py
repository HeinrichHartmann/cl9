"""The registry across machines (ADR 0025): the index names projects here and on others, and every machine is the authority over
its own folders. Here the others are asked, over SSH, and what they say is data: known fields only, without control characters.

An index without projects elsewhere never starts ssh."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import click

from . import index, location, projects
from .broadcast import UUID
from .location import Location
from .providers import ssh

MISSING = "(manifest missing)"  # what `list` says instead of a name
PROBLEMS = {ssh.NotReached: "not reached", ssh.NoCl9: "no cl9", ssh.BrokenOff: "broken off"}


@dataclass
class Answer:
    """What a machine answered, or why not."""
    data: object = None
    problem: str = ""  # "" | "not reached" | "no cl9" | "broken off" | "wrong answer"
    detail: str = ""


def _text(row: dict, key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key!r} is no text")  # noqa: TRY004 - all of a wrong answer is one kind of error
    return ssh.clean(value)


def _project(row: object) -> dict:
    """The fields that `list --json` and `_find` share."""
    if not isinstance(row, dict):
        raise ValueError("not a project")  # noqa: TRY004
    out = {"uuid": _text(row, "uuid"), "project": _text(row, "project"), "path": _text(row, "path")}
    if not UUID.fullmatch(out["uuid"]) or not out["path"].startswith("/"):
        raise ValueError("a project without a uuid or an absolute path")
    return out


def _listed(data: object) -> list[dict]:
    if not isinstance(data, list):
        raise ValueError("not a list")  # noqa: TRY004
    out = []
    for row in data:
        kept = _project(row)
        agent, outdated = row.get("agent"), row.get("outdated")
        if not isinstance(agent, str | None) or not isinstance(outdated, bool):
            raise ValueError("not an agent's state")  # noqa: TRY004
        out.append({**kept, "agent": ssh.clean(agent) if agent is not None else None, "outdated": outdated})
    return out


def _found(data: object) -> tuple[list[dict], int]:
    if not isinstance(data, dict) or not isinstance(data.get("projects"), list) or not isinstance(data.get("passed"), int):
        raise ValueError("not what `_find` says")  # noqa: TRY004
    return [{**_project(row), "registered": row.get("registered") is True} for row in data["projects"]], data["passed"]


def _ask(machine: Location, args: list[str], read) -> Answer:
    try:
        r = ssh.ask(machine.host, args, port=machine.port)
        if r.returncode != 0:
            raise ValueError(f"`cl9 {args[0]}` there exited {r.returncode}: {ssh.clean(r.stderr.strip()[-200:])}")
        return Answer(read(json.loads(r.stdout)))
    except ssh.SshError as e:
        return Answer(problem=PROBLEMS[type(e)], detail=str(e))
    except (ValueError, RecursionError) as e:
        return Answer(problem="wrong answer", detail=str(e))


def ask_lists(machines: Sequence[Location]) -> dict[Location, Answer]:
    """Each machine's own projects, as `list --json` gives them; all asked at the same time."""
    wanted = list(dict.fromkeys(m.machine for m in machines))
    if not wanted:
        return {}
    with ThreadPoolExecutor(len(wanted)) as pool:
        return dict(zip(wanted, pool.map(lambda m: _ask(m, ["list", "--json"], _listed), wanted), strict=True))


def where(entry: index.RemoteEntry) -> Location:
    try:
        at = location.parse(entry.location)
    except ValueError:
        at = None
    if at is None or not at.path:
        raise click.ClickException(f"{index.file()}: {entry.location!r} is no location of a project")
    return at


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def handles(reg: projects.Registered, remote: list[index.RemoteEntry]) -> list[tuple[str, str]]:
    """uuid and name of every entry, which short uuids have to tell apart."""
    return [(e.uuid, m.name if m else "") for e, m in reg] + [(r.uuid, r.name) for r in remote]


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


def _places(local: bool) -> list[Place]:
    out = [Place(e.uuid, m.name if m else "", e.path) for e, m in projects.registered()]
    if not local:
        out += [Place(r.uuid, r.name, (at := where(r)).path, at) for r in index.load().remote]
    return out


def find(which: str, local: bool) -> Place:
    """The one project in the registry that `which` means (ADR 0026); with `local`, here only. LookupError says why there is
    none: it never picks one, also not between two places of one uuid."""
    places = _places(local)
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


def run(at: Location, args: list[str]) -> int:
    """Run `cl9 ARGS` on that machine in the user's terminal; its exit code."""
    try:
        return ssh.attach(at.host, args, port=at.port)
    except ssh.NotReached as e:
        raise click.ClickException(f"{at.label}: not reached, nothing ran: {e}") from None
    except ssh.NoCl9 as e:
        raise click.ClickException(f"{at.label}: no cl9 there, nothing ran: {e}") from None
    except ssh.BrokenOff as e:
        raise click.ClickException(f"{at.label}: {e}; it is not known whether the command was carried out") from None


# ---- import -------------------------------------------------------------------------------------

@dataclass
class Importing:
    new: list[Place] = field(default_factory=list)  # to add, once the owner agreed
    moved: list[Place] = field(default_factory=list)  # known, at a new path of the same machine
    errors: list[str] = field(default_factory=list)
    passed: int = 0


def _gather(locations: Sequence[str], plan: Importing) -> list[Place]:
    """The projects at these locations; what was wrong goes into the plan."""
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
    out = []
    if here:
        rows, plan.passed = projects.found(here)
        out += [Place(r["uuid"], r["project"], r["path"]) for r in rows]
    if there:
        with ThreadPoolExecutor(len(there)) as pool:
            answers = list(pool.map(lambda m: _ask(m, ["_find", "--json", "--", *(there[m] or [])], _found), there))
        for (machine, paths), a in zip(there.items(), answers, strict=True):
            if a.problem:
                plan.errors.append(f"{machine.label}: {a.problem}: {a.detail}; nothing added from it")
                continue
            rows, passed = a.data  # type: ignore[misc]
            plan.passed += passed
            for r in rows:
                if not r["registered"] and paths is None:
                    plan.passed += 1  # its registry has another folder for it
                elif not r["registered"]:
                    plan.errors.append(f"{machine.label}: {r['path']} is not in that machine's registry: `cl9 doctor --fix` in it "
                                       "there first; not added")
                else:
                    out.append(Place(r["uuid"], r["project"], r["path"], Location(machine.server, machine.user, machine.port, r["path"])))
    return out


def plan_import(locations: Sequence[str]) -> Importing:
    """What `import` would do. Changes nothing."""
    if index.load().old:
        raise index.IndexOld
    plan = Importing()
    found = list(dict.fromkeys(_gather(locations, plan)))
    if not found and not plan.errors and len(locations) == 1 and not any(c in locations[0] for c in "*?["):
        at = location.parse(locations[0])
        if at is None or at.path:
            plan.errors.append(f"{locations[0]} is not a cl9 project")
    idx = index.load()
    by_uuid: dict[str, list[Place]] = {}
    for p in found:
        by_uuid.setdefault(p.uuid, []).append(p)
    remote = {r.uuid: where(r) for r in idx.remote}
    lists = ask_lists([remote[u] for u, ps in by_uuid.items() if u in remote and any(p.at is None or p.at.machine != remote[u].machine for p in ps)])
    for uuid, places in by_uuid.items():
        if len(places) > 1:
            plan.errors.append(f"one uuid in several places, none added: {', '.join(map(str, places))}")
            continue
        _place(places[0], idx, remote.get(uuid), lists, plan)
    return plan


def _place(p: Place, idx: index.Index, known: Location | None, lists: dict[Location, Answer], plan: Importing) -> None:
    """Whether one project is new, known, moved, or in two places."""
    entry = idx.by_uuid(p.uuid)
    twice = lambda other, more="": plan.errors.append(f"{p.name}: its uuid is registered at {other}{more}; {p} is not added")
    if entry is not None:
        if p.at is None and entry.path == p.path:
            return
        if projects.holds(entry.path, p.uuid):
            twice(entry.path)
            return
        if p.at is None:
            plan.moved.append(p)  # here, to another folder
            return
    if known is not None:
        if p.at is not None and p.at.machine == known.machine:
            if p.at != known:
                plan.moved.append(p)
            return
        a = lists[known.machine]
        if a.problem:
            twice(known, f", and {known.label} is {a.problem}")
            return
        if any(row["uuid"] == p.uuid for row in a.data):  # type: ignore[union-attr]
            twice(known)
            return
    plan.new.append(p)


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
            idx.remote.append(index.RemoteEntry(p.uuid, str(p.at), p.name, now()))
    idx.save()


def made(at: Location) -> Place:
    """The project `cl9 init` has just made on another machine."""
    a = _ask(at.machine, ["_find", "--json", "--", at.path], _found)
    rows = [] if a.problem else a.data[0]  # type: ignore[index]
    if len(rows) != 1:
        raise click.ClickException(f"{at.label}: made there, but not added here ({a.detail or 'not found'}): `cl9 registry import {at}`")
    r = rows[0]
    return Place(r["uuid"], r["project"], r["path"], Location(at.server, at.user, at.port, r["path"]))


# ---- list ---------------------------------------------------------------------------------------

@dataclass
class View:
    rows: list[dict]  # of the projects elsewhere, as `cl9 list` shows them
    errors: list[str]  # what is wrong with a machine
    more: dict[Location, int]  # projects there that are not in the registry here


def view() -> View:
    """Ask every machine once, and note in the entries what has changed."""
    entries = index.load().remote
    answers = ask_lists([where(r) for r in entries])
    out = View([], [f"{m.label}: {a.problem}: {a.detail}" for m, a in answers.items() if a.problem], {})
    updates: dict[str, tuple[str, str]] = {}  # uuid -> location, name
    for r in entries:
        at = where(r)
        a = answers[at.machine]
        row = None if a.problem else next((x for x in a.data if x["uuid"] == r.uuid), None)  # type: ignore[union-attr]
        name, path = r.name, at.path
        if row:
            name, path = row["project"] if row["project"] != MISSING else r.name, row["path"]
            updates[r.uuid] = str(Location(at.server, at.user, at.port, path)), name
        out.rows.append({"project": row["project"] if row else name, "uuid": r.uuid, "agent": row["agent"] if row else None,
                         "outdated": bool(row and row["outdated"]), "path": path, "machine": at.label, "reached": not a.problem,
                         "gone": not a.problem and row is None, "seen": None if row else r.seen})
    idx = index.load()  # anew: it may have been written meanwhile
    known = {r.uuid for r in idx.remote} | {e.uuid for e in idx.projects}
    for machine, a in answers.items():
        if not a.problem and (n := sum(x["uuid"] not in known and x["project"] != MISSING for x in a.data)):  # type: ignore[union-attr]
            out.more[machine] = n
    for r in idx.remote:
        if r.uuid in updates:
            r.location, r.name = updates[r.uuid]
            r.seen = now()
    if updates and not idx.old:
        try:
            idx.save()
        except OSError:
            pass  # the next one notes it
    return out


def gone() -> tuple[list[tuple[index.RemoteEntry, str]], list[str]]:
    """For `global doctor`: the entries whose machine was reached and does not have the project, and what could not be told."""
    entries = index.load().remote
    answers = ask_lists([where(r) for r in entries])
    out, warns = [], [f"{m.label}: {a.problem}: its entries are not checked ({a.detail})" for m, a in answers.items() if a.problem]
    for r in entries:
        a = answers[where(r).machine]
        if a.problem:
            continue
        row = next((x for x in a.data if x["uuid"] == r.uuid), None)  # type: ignore[union-attr]
        if row is None:
            out.append((r, f"gone: not on {where(r).label} any more: {r.location}"))
        elif row["project"] == MISSING:
            warns.append(f"{r.location}: registered there, but its manifest is missing: see `cl9 global doctor` there")
    return out, warns
