"""What one machine does at its end of `cl9 migrate location` (ADR 0027 §4). The flow is in `migrate_location.py`, which calls
these functions here, or on another machine as `cl9 _end NAME`: so arguments and answers are what JSON can say.

Each step looks at what is there already: the answer of one may be lost after it was carried out, and then it is asked again.

The source holds a record from before the copy, so its agent does not start. `release` marks it as moved; only then `register`
turns the copy into a project, which until then has a record of its own."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import IO

from . import index, projects, schedule, tree
from .broadcast import parse_to
from .manifest import MANIFEST, STANDARD, Manifest, ManifestError
from .migrate import hand_over, may_stop
from .migration import Record
from .parts import PartError
from .project import Project

SHOWN = 20  # names a plan lists before it only counts
NOTES_CHECKED = 400  # notes compared before the copy; all are compared after it


# ---- the source ---------------------------------------------------------------------------------

def facts(path: str, uuid: str, target: str) -> dict:
    """What would move, and why it must not."""
    root = Path(path)
    project = Project.load(root)
    spec, record = project.spec, _record(root, target)
    if record and "finished" in record.done:
        raise PartError(record.text())
    if not spec.uuid or uuid and spec.uuid != uuid:
        raise PartError(f"{root} has no uuid yet: `cl9 doctor --fix`" if not spec.uuid else f"the project at {root} is another one")
    problems = [p for p in (project.isolation.bound(), _anchored(project),
                            f"standard {spec.standard} < {STANDARD}: `cl9 doctor --fix` first" if spec.standard < STANDARD else "") if p]
    try:  # before the files are looked at: a tool may write into the folder while it lists
        tasks = len(project.tasks.list(everything=True))
    except PartError as e:
        tasks, _ = -1, problems.append(f"the tickets cannot be counted: {e}")
    found, notes = tree.walk(root), tree.notes(project.agent.memory())
    rec = project.agent.status()
    return {"name": spec.name, "uuid": spec.uuid, "spec": (root / MANIFEST).read_text(), "problems": problems,
            "size": found.size + notes.size, "entries": len(found.items) + len(notes.items), "tasks": tasks,
            "left": _some(found.left), "links": _some(found.links), "special": _some(found.special),
            "needs": project.needs(), "tools": project.tools(), "schedules": _schedules(spec.uuid),
            "notes": [[name, tree.digest(f)] for name, _, f in notes.items], "secrets": project.secrets.names() is not None,
            "agent": rec.state if rec else "", "own": bool(rec and project.agent.here() == rec.session), "session": project.state.session,
            "moved": bool(record and record.moved)}


def _record(root: Path, target: str) -> Record | None:
    """The record of this move, if it has begun. PartError when the folder has one of something else."""
    record = Record.load(root)
    if record and (record.what, record.target) != ("location", target):
        raise PartError(record.text())
    return record


def _anchored(project: Project) -> str:
    """Why the folder cannot be taken away from where it is."""
    path = project.path
    if path.is_mount() or path == Path.home() or path in Path.home().parents:
        return f"{path} is a mount point or holds your home"
    if (path / ".git").is_file():
        return "it is a git worktree or submodule of another repository"
    if (path / ".git/worktrees").is_dir() and any((path / ".git/worktrees").iterdir()):
        return "it has git worktrees, which would lose their place: `git worktree list`, then `git worktree remove`"
    idx = index.load()
    if idx.old:
        return "the index still has numbers: run `cl9 global doctor --fix` first"
    if inner := [e.path for e in idx.projects if path in Path(e.path).parents]:
        return f"other projects are inside: {', '.join(inner)}"
    return ""


def _some(names: list[str]) -> list[str]:
    return names if len(names) <= SHOWN else [*names[:SHOWN], f"and {len(names) - SHOWN} more"]


def _schedules(uuid: str) -> list[str]:
    """The entries of this machine's cron.toml that name the project: they will not reach it elsewhere."""
    try:
        entries = schedule.load().entries
    except schedule.ScheduleError:
        return ["(cron.toml cannot be read)"]
    return [name for name, e in entries.items() if uuid.lower() in parse_to(e.to)[0]]


def hold(path: str, uuid: str, target: str, handover: bool, force: bool, elsewhere: bool) -> dict:
    """Mark the project as moving and end its agent. `ran`: it ran before, so it is started at the end."""
    project = Project.load(Path(path))
    record = _record(project.path, target) or Record("location", target, done={"elsewhere": "yes"} if elsewhere else {})
    if record.moved:
        return {"ran": record.ran}
    if rec := project.agent.status():
        may_stop(project, force)
        if handover:
            hand_over(project, "location", target, force)
    record.ran = record.ran or rec is not None
    record.save(project.path)
    if project.agent.status():
        project.agent.stop()
    return {"ran": record.ran}


def listing(path: str) -> dict:
    project = Project.load(Path(path))
    return {"files": tree.listing([*tree.walk(project.path).items, *tree.notes(project.agent.memory()).items])}


def pack(path: str, out: IO[bytes]) -> None:
    project = Project.load(Path(path))
    tree.pack([*tree.walk(project.path).items, *tree.notes(project.agent.memory()).items], out)


def release(path: str, uuid: str, target: str) -> dict:
    """The switch at the source: the project is not here any more. From here on only the target may start it."""
    root = Path(path).resolve()
    record = _record(root, target)
    if record is None or Project.load(root).agent.status():
        raise PartError(f"{root} is not marked as moving, or its agent runs: run the command again")
    record.moved = True
    record.save(root)
    idx = index.load()
    idx.projects = [e for e in idx.projects if (e.uuid, e.path) != (uuid, str(root))]
    idx.save()
    return {}


def finish(path: str, target: str) -> dict:
    root = Path(path)
    if record := _record(root, target):
        record.done["finished"] = "yes"
        record.save(root)
    return {}


# ---- the target ---------------------------------------------------------------------------------

def _wrapper(final: Path) -> Path:
    """The unfinished copy, beside the folder it is to become: the only thing at the target that is ever removed."""
    return final.with_name(f".{final.name}{tree.MOVING}")


def look(path: str, uuid: str, spec: str, needs: list[str], tools: dict, notes: list, size: int, leaving: str) -> dict:
    """What is at the target, and what it lacks. `leaving`: the source's folder, when it is on this machine."""
    given = Path(os.path.expanduser(path))
    if not given.is_absolute():
        raise PartError(f"{path} is no absolute path")
    final = given.parent.resolve() / given.name
    near = next(p for p in final.parents if p.is_dir())
    there = Project(near, Manifest.parse(spec))  # the parts it will have, asked before its folder is here
    state = _state(final, uuid)
    problems = [] if final.parent.is_dir() else [f"{final.parent} is not a folder"]
    if missing := [n for n in needs if not there.environment.has(n)]:
        problems.append(f"not installed: {', '.join(missing)}")
    problems += _older(tools, there.tools())
    if why := there.isolation.bound():
        problems.append(why)
    idx = index.load()
    if idx.old:
        problems.append("the index there still has numbers: run `cl9 global doctor --fix` there")
    if (e := idx.by_uuid(uuid)) and e.path not in (str(final), leaving) and projects.holds(e.path, uuid):
        problems.append(f"the project is registered there already, at {e.path}")
    if state in ("free", "copying"):
        if shutil.disk_usage(near).free < size:
            problems.append(f"not enough room in {near}")
        problems += _conflicts(Project(final, there.spec).agent.memory(), notes)
    return {"path": str(final), "state": state, "problems": problems, "same_disk": bool(leaving) and _same_disk(Path(leaving), near)}


def _same_disk(source: Path, folder: Path) -> bool:
    """Can one be renamed into the other?"""
    return source.is_dir() and not source.is_mount() and source.stat().st_dev == folder.stat().st_dev


def _older(here: dict, there: dict) -> list[str]:
    """Programs the source has that the target lacks, or has in an older version."""
    out = []
    number = lambda v: [int(x) for x in re.findall(r"\d+", v)]
    for name, version in here.items():
        if version is None:
            continue
        if (theirs := there.get(name)) is None:
            out.append(f"not installed: {name}")
        elif number(theirs) < number(version):
            out.append(f"{name} {theirs} there is older than {version} here: update it there")
    return out


def _state(final: Path, uuid: str) -> str:
    """free | copying (our unfinished copy) | arriving (renamed, not yet registered) | arrived | taken"""
    wrapper = _wrapper(final)
    if not os.path.lexists(final):
        return "free" if not os.path.lexists(wrapper) else "copying" if _ours(wrapper, uuid) else "taken"
    if final.is_symlink() or not projects.holds(str(final), uuid):
        return "taken"
    record = Record.load(final)
    if record is None or record.moved:
        return "arrived"  # or has moved on since
    return "arriving" if record.what == "location" else "taken"


def _ours(wrapper: Path, uuid: str) -> bool:
    """Is this the unfinished copy of this project? One without any file was left before the mark was written."""
    if wrapper.is_symlink() or not wrapper.is_dir():
        return False
    if set(os.listdir(wrapper)) <= {tree.TREE, tree.NOTES} and not any(files for _, _, files in os.walk(wrapper)):
        return True
    record = Record.load(wrapper / tree.TREE)
    return record is not None and record.done.get("uuid") == uuid


def _conflicts(memory: Path | None, notes: Sequence[Sequence[str]]) -> list[str]:
    """Notes are never written over."""
    if memory is None:
        return []
    out = []
    for name, digest in notes[:NOTES_CHECKED]:
        parts = name.split("/")[1:]
        if ".." in parts:
            raise PartError(f"a name that does not belong there: {name!r}")
        file = memory.joinpath(*parts)
        if os.path.lexists(file) and not (file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == digest):
            out.append(f"{file} is there already with other content: move it away")
    return out[:SHOWN]


def unpack(path: str, uuid: str, target: str, size: int, entries: int, stream: IO[bytes]) -> None:
    final = Path(path)
    if _state(final, uuid) not in ("free", "copying"):
        raise PartError(f"{final} or {_wrapper(final).name} beside it is something else: nothing written")
    wrapper = _wrapper(final)
    if os.path.lexists(wrapper):
        tree.remove(wrapper)
    wrapper.mkdir(mode=0o700)
    (wrapper / tree.TREE / ".cl9").mkdir(parents=True)
    Record("location", target, done={"arriving": "yes", "uuid": uuid}).save(wrapper / tree.TREE)
    (wrapper / tree.NOTES).mkdir()
    tree.unpack(stream, wrapper, size, entries)


def staged(path: str) -> dict:
    wrapper = _wrapper(Path(path))
    if not (wrapper / tree.TREE).is_dir():
        return {"files": []}
    return {"files": tree.listing([*tree.walk(wrapper / tree.TREE).items, *tree.notes(wrapper / tree.NOTES).items])}


def check(path: str) -> dict:
    """The copy, before the switch: would it start isolated, and how many tickets does it have?"""
    final = Path(path)
    wrapper = _wrapper(final)
    project = Project.load(wrapper / tree.TREE)
    problems = []
    try:
        project.isolation.argv(["true"])
    except PartError as e:
        problems.append(str(e))
    try:
        tasks = len(project.tasks.list(everything=True))
    except PartError as e:
        tasks = -1
        problems.append(f"the tickets cannot be read: {e}")
    notes = [[name, tree.digest(f)] for name, _, f in tree.notes(wrapper / tree.NOTES).items]
    return {"tasks": tasks, "problems": problems + _conflicts(Project(final, project.spec).agent.memory(), notes)}


def _take_notes(folder: Path, memory: Path | None) -> None:
    """Put the notes where the agent will look. What is there stays."""
    if memory is None:
        return
    for name, _, path in tree.notes(folder).items:
        file = memory.joinpath(*name.split("/")[1:])
        if os.path.lexists(file):
            if not (file.is_file() and tree.digest(file) == tree.digest(path)):
                raise PartError(f"{file} is there already with other content: move it away, then run the command again")
            continue
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_name(f".{file.name}.{os.getpid()}.tmp")
        shutil.copyfile(path, tmp)
        os.replace(tmp, file)


def rename(path: str, target: str) -> None:
    """On the same disk nothing is copied; the record goes along."""
    project = Project.load(Path(path))
    if os.path.lexists(target):
        raise PartError(f"{target} is there already")
    memory, new = project.agent.memory(), Project(Path(target), project.spec).agent.memory()
    if memory is not None and memory != new:
        _take_notes(memory, new)
    os.rename(path, target)


def register(path: str, uuid: str, target: str) -> dict:
    """The switch at the target: the copy gets its name, is registered and may be started. `warning`: what could not be set up."""
    final = Path(path)
    wrapper = _wrapper(final)
    if not os.path.lexists(final):
        if not (wrapper.is_dir() and _ours(wrapper, uuid)):
            raise PartError(f"nothing has arrived at {final}: run the command again")
        os.rename(wrapper / tree.TREE, final)
    if not projects.holds(str(final), uuid):
        raise PartError(f"{final} is something else")
    record = Record.load(final)
    if record and record.moved:
        return {"warning": ""}  # it has been here, and moved on
    if record is None:
        return {"warning": ""}
    if (record.what, record.target) != ("location", target):
        raise PartError(record.text())
    project = Project.load(final)
    if wrapper.is_dir() and set(os.listdir(wrapper)) <= {tree.NOTES}:  # what is left of our copy
        _take_notes(wrapper / tree.NOTES, project.agent.memory())
        tree.remove(wrapper)
    project.state.session = ""  # the conversation stayed where it was
    project.state.save(final)
    idx = index.load()
    idx.remote = [r for r in idx.remote if r.uuid != uuid]
    if entry := idx.by_uuid(uuid):
        entry.path = str(final)
    else:
        idx.register(uuid, final)
    idx.save()
    record.remove(final)
    try:
        project.fix()
    except (OSError, RuntimeError, ManifestError) as e:
        return {"warning": f"the project is there, but not all is set up: {e}: `cl9 doctor --fix` there"}
    return {"warning": ""}


def start(path: str, uuid: str) -> dict:
    if not projects.holds(path, uuid):
        raise PartError(f"the project is not at {path}")
    project = Project.load(Path(path))
    if project.agent.status():
        return {}
    if record := Record.load(project.path):
        raise PartError(record.text())
    project.agent.start()
    return {}
