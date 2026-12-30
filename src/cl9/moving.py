"""What one machine does at its end of `cl9 migrate location` (ADR 0027 §4). The flow is in `migrate_location.py`, which calls
these functions here, or on another machine as `cl9 _end NAME`: so arguments and answers are what JSON can say.

Each step looks at what is there already: the answer of one may be lost after it was carried out, and then it is asked again.

The source holds a record from before the copy, so its agent does not start. `release` marks it as moved; only then `register`
turns the copy into a project, which until then has a record of its own.

Each move has an id, made where the command is typed: a step refuses a record with another one, so that two moves of one project
never take each other for themselves."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import uuid as uuids
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import IO

from . import env, index, projects, schedule, tree
from .broadcast import UUID, parse_to
from .manifest import MANIFEST, STANDARD, Manifest, ManifestError
from .migrate import hand_over, may_stop
from .migration import LOCK, Record, locked
from .parts import PartError
from .project import Project

SHOWN = 20  # names a plan lists before it only counts
NOTES_CHECKED = 400  # notes compared before the copy; all are compared after it
MARK = "mark.json"  # in the unfinished copy, beside tree/ and notes/: written first and removed last


# ---- the source ---------------------------------------------------------------------------------

def facts(path: str, uuid: str, target: str, move: str) -> dict:
    """What would move, and why it must not."""
    root = Path(path).resolve()
    project = Project.load(root)
    spec, record = project.spec, _record(root, target, move)
    if not spec.uuid or uuid and spec.uuid != uuid:
        raise PartError(f"{root} has no uuid yet: `cl9 doctor --fix`" if not spec.uuid else f"the project at {root} is another one")
    moved = bool(record and record.moved)
    problems = [p for p in (project.isolation.bound(), _anchored(project), "" if moved else _copy_of(project), "" if moved else _unseen(project, record),
                            f"standard {spec.standard} < {STANDARD}: `cl9 doctor --fix` first" if spec.standard < STANDARD else "") if p]
    try:  # before the files are looked at: a tool may write into the folder while it lists
        tasks = _count(project)
    except PartError as e:
        tasks, _ = -1, problems.append(f"the tickets cannot be counted: {e}")
    found, notes = tree.walk(root), tree.notes(project.agent.memory())
    if unreadable := [name.partition("/")[2] for name, kind, f in [*found.items, *notes.items] if kind == "f" and not os.access(f, os.R_OK)]:
        problems.append(f"files that cannot be read: {', '.join(_some(unreadable))}")
    borrowed = root / ".git/objects/info/alternates"
    if borrowed.is_file() and borrowed.read_text().strip():
        problems.append("git borrows objects from another repository (.git/objects/info/alternates): `git repack -a -d`, then remove that file")
    rec = project.agent.status()
    return {"name": spec.name, "uuid": spec.uuid, "spec": (root / MANIFEST).read_text(), "problems": problems,
            "size": found.size + notes.size, "entries": len(found.items) + len(notes.items), "tasks": tasks,
            "left": _some(found.left), "links": _some(found.links), "special": _some(found.special),
            "unnoted": _some([*notes.links, *notes.special]), "needs": project.needs(), "tools": project.tools(),
            "schedules": _schedules(spec.uuid), "notes": [[name, tree.digest(f)] for name, _, f in notes.items if os.access(f, os.R_OK)],
            "secrets": project.secrets.names() is not None,
            "agent": rec.state if rec else "", "own": bool(rec and project.agent.here() == rec.session), "session": project.state.session,
            "ran": record.ran if record else rec is not None, "moved": moved,
            "finished": bool(record and "finished" in record.done), "held": record is not None}


def _count(project: Project) -> int:
    return len(project.tasks.list(everything=True))


def _copy_of(project: Project) -> str:
    """A copied folder has the uuid of the original, and moving it would take the original's place in the registry."""
    idx, uuid = index.load(), project.spec.uuid
    entry = idx.by_uuid(uuid)
    if entry is not None and (entry.path == str(project.path) or not projects.holds(entry.path, uuid)):
        return ""
    at = entry.path if entry else next((r.location for r in idx.remote if r.uuid == uuid), "")
    return f"this folder is a copy: the project is registered at {at}. Give the copy an identity of its own (clear uuid in {MANIFEST})" if at else ""


def _unseen(project: Project, record: Record | None) -> str:
    """An agent cl9 does not see would go on in the folder that is left: a terminal of the project is open, and no agent is
    known. What the stop of a known one left open does not count."""
    if project.agent.status() or None in project.screen.tools().values():  # without its program nothing is open
        return ""
    left = json.loads(record.done.get("left", "[]")) if record else []
    try:
        found = [name for name in project.screen.terminals() if name not in left]
    except PartError as e:
        return f"the open terminals cannot be seen: {e}"
    return f"a terminal of the project is open ({', '.join(found)}) and cl9 knows of no agent in it: end what runs there, and close it" if found else ""


def _record(root: Path, target: str, move: str) -> Record | None:
    """The record of this move, if it has begun. PartError when the folder has one of something else."""
    record = Record.load(root)
    if record and (record.what, record.target, record.done.get("move")) != ("location", target, move):
        raise PartError(f"another move of this project, to {record.target}, is in the way: {record.text()}"
                        if record.what == "location" and not record.moved else record.text())
    return record


def _held(root: Path, target: str, move: str) -> Record:
    """The record every step after `hold` needs: it is gone when the move was given up."""
    record = _record(root, target, move)
    if record is None:
        raise PartError(f"the move of {root} was given up meanwhile: nothing more is done")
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


def hold(path: str, uuid: str, target: str, move: str, handover: bool, force: bool, elsewhere: bool, agent: bool,
         held: bool) -> dict:
    """Mark the project as moving and end its agent. `agent`: the plan said that it runs; one that was not in the plan is
    not ended. `elsewhere`: the command is typed on another machine. `held`: it had begun when the plan was made, so without a
    record it was given up since. The tickets are counted again: the agent may have made one.

    A `hold` may still wait here when its connection is long gone and another one has gone on. So each writes its own name
    into the record, and changes or removes it only while that name is there and nothing is switched."""
    project = Project.load(Path(path).resolve())
    root, mine = project.path, uuids.uuid4().hex
    with locked(root / LOCK):
        record, made = _held(root, target, move) if held else _record(root, target, move), False
        if record is None or not record.moved:
            _unplanned(project, agent)
        if record is None:
            record = Record("location", target, ran=project.agent.status() is not None,
                            done={"move": move, "from": str(root), "hold": mine, **({"elsewhere": "yes"} if elsewhere else {})})
            try:
                record.create(root)
            except FileExistsError:
                raise PartError(f"{root}: another move began this moment: nothing more is done") from None
            made = True
        elif not record.moved:
            record.done["hold"] = mine
            record.save(root)
    if not record.moved and project.agent.status():
        try:
            may_stop(project, force)
            if handover:
                hand_over(project, "location", target, force)
        except PartError:
            with locked(root / LOCK):
                now = Record.load(root)
                if made and now and now.done.get("hold") == mine and not now.moved:  # nothing has happened, so nothing is left behind
                    now.remove(root)
            raise
        with locked(root / LOCK):
            record = _still(root, target, move, mine)
            record.ran = True
            record.save(root)
        project.agent.stop()
        with locked(root / LOCK):
            record = _still(root, target, move, mine)
            record.done["left"] = json.dumps(project.screen.terminals() if None not in project.screen.tools().values() else [])
            record.save(root)
    _held(root, target, move)
    return {"tasks": _count(project)}


def _still(root: Path, target: str, move: str, mine: str) -> Record:
    """The record, if it is still the one this `hold` wrote."""
    record = _held(root, target, move)
    if record.moved or record.done.get("hold") != mine:
        raise PartError(f"another run of this move went on meanwhile at {root}: this one does nothing more")
    return record


def _unplanned(project: Project, agent: bool) -> None:
    if not agent and project.agent.status():
        raise PartError("its agent was started since the plan was made: run the command again")


def _items(project: Project) -> list[tree.Item]:
    return [*tree.walk(project.path).items, *tree.notes(project.agent.memory()).items]


def listing(path: str, target: str, move: str) -> dict:
    """The checksums of what moves, and what it looked like before they were read, which `release` compares."""
    project = Project.load(Path(path).resolve())
    _held(project.path, target, move)
    items = _items(project)
    seen, newest = tree.snapshot(items)  # before reading: what changes meanwhile is noticed then
    return {"files": tree.listing(items), "seen": seen, "newest": newest}


def pack(path: str, target: str, move: str, out: IO[bytes]) -> None:
    project = Project.load(Path(path).resolve())
    _held(project.path, target, move)
    tree.pack(_items(project), out)


def release(path: str, uuid: str, target: str, move: str, seen: str, newest: int) -> dict:
    """The switch at the source: the project is not here any more. From here on only the target may start it. `seen`, `newest`:
    from the `listing` the copy was checked against."""
    root = Path(path).resolve()
    with locked(root / LOCK):
        record = _held(root, target, move)
        if not record.moved:
            project = Project.load(root)
            if project.agent.status():
                raise PartError(f"the agent of {root} runs: run the command again")
            if why := _unseen(project, record):
                raise PartError(why)
            items = _items(project)
            if tree.snapshot(items)[0] != seen:
                names = ", ".join(_some(tree.changed(items, newest)))
                raise PartError(f"files in {root} changed after the copy was checked{f' ({names})' if names else ''}, "
                                "so nothing is switched: run the command again")
            record.moved = True
            record.save(root)
    idx = index.load()
    idx.projects = [e for e in idx.projects if (e.uuid, e.path) != (uuid, str(root))]
    idx.save()
    return {}


def finish(path: str, target: str, move: str) -> dict:
    """Nothing to note when the owner has deleted what was left behind."""
    root = Path(path).resolve()
    if (root / ".cl9").is_dir():
        with locked(root / LOCK):
            if record := _record(root, target, move):
                record.done["finished"] = "yes"
                record.save(root)
    return {}


def give_up(path: str, uuid: str) -> dict:
    """Possible until the switch: the record goes, and a run that still goes on stops at its next step."""
    root = Path(path).resolve()
    if uuid and not projects.holds(str(root), uuid):
        raise PartError(f"the project is not at {root}")
    with locked(root / LOCK):
        record = Record.load(root)
        if record is None:
            raise PartError(f"{root}: there is no move to give up")
        if record.what != "location" or "arriving" in record.done:
            raise PartError(record.text())
        if record.moved:
            raise PartError(f"the project is switched over already, so there is no way back from here: run the move again, it goes on. "
                            f"What is in {root} is complete: if the project is nowhere else, remove .cl9/migration.json there")
        if record.done.get("from") != str(root):
            raise PartError("the folder has its new name already: run the move again, it goes on")
        record.remove(root)
    return {"target": record.target}


# ---- the target ---------------------------------------------------------------------------------

def _wrapper(final: Path) -> Path:
    """The unfinished copy, beside the folder it is to become: the only thing at the target that is ever removed."""
    return final.with_name(f".{final.name}{tree.MOVING}")


def look(path: str, uuid: str, move: str, spec: str, needs: list[str], tools: dict, notes: list, size: int, leaving: str) -> dict:
    """What is at the target, and what it lacks. `leaving`: the source's folder, when it is on this machine."""
    given = Path(os.path.expanduser(path))
    if not given.is_absolute():
        raise PartError(f"{path} is no absolute path")
    final = given.parent.resolve() / given.name
    near = next(p for p in final.parents if p.is_dir())
    there = Project(near, Manifest.parse(spec))  # the parts it will have, asked before its folder is here
    state = _state(final, uuid, move)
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


def _state(final: Path, uuid: str, move: str) -> str:
    """free | copying (our unfinished copy) | arriving (renamed, not yet registered) | arrived | taken"""
    wrapper = _wrapper(final)
    if not os.path.lexists(final):
        return "free" if not os.path.lexists(wrapper) else "copying" if _ours(wrapper, uuid, move) else "taken"
    if final.is_symlink() or not projects.holds(str(final), uuid):
        return "taken"
    record = Record.load(final)
    if record is None or record.moved:
        return "arrived"  # or has moved on since
    return "arriving" if record.what == "location" and record.done.get("move") == move else "taken"


def _mark(wrapper: Path) -> dict:
    try:
        data = json.loads((wrapper / MARK).read_text())
        return {k: str(data[k]) for k in ("uuid", "move", "copy")}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _ours(wrapper: Path, uuid: str, move: str) -> bool:
    """Is this the unfinished copy of this move? One without any file was left while the mark was written or removed."""
    if wrapper.is_symlink() or not wrapper.is_dir():
        return False
    if mark := _mark(wrapper):
        return (mark["uuid"], mark["move"]) == (uuid, move)
    return all(name.startswith(f".{MARK}.") for name in os.listdir(wrapper))


def _discard(wrapper: Path) -> None:
    """The mark goes last: cut off in between, what is left is still known as ours."""
    for name in os.listdir(wrapper):
        path = wrapper / name
        if name == MARK:
            continue
        if path.is_dir() and not path.is_symlink():
            tree.remove(path)
        else:
            path.unlink()
    (wrapper / MARK).unlink(missing_ok=True)
    wrapper.rmdir()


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


@contextlib.contextmanager
def _writing(uuid: str) -> Iterator[None]:
    """One step at a time writes the unfinished copy, or gives it its name: one of a broken run may still be going."""
    if not UUID.fullmatch(uuid):
        raise PartError("no proper uuid")
    (env.home() / "state").mkdir(parents=True, exist_ok=True)
    with locked(env.home() / "state" / f"arriving-{uuid.lower()}.lock", wait=False) as free:
        if not free:
            raise PartError("an earlier run is still writing the copy here: run the command again when it has ended")
        yield


def unpack(path: str, uuid: str, target: str, move: str, size: int, entries: int, stream: IO[bytes]) -> None:
    """Into a new copy, with an id of its own: what is checked later is this one and no other."""
    final, copy = Path(path), uuids.uuid4().hex
    with _writing(uuid):
        if _state(final, uuid, move) not in ("free", "copying"):
            raise PartError(f"{final} or {_wrapper(final).name} beside it is something else: nothing written")
        wrapper = _wrapper(final)
        if os.path.lexists(wrapper):
            _discard(wrapper)
        wrapper.mkdir(mode=0o700)
        tmp = wrapper / f".{MARK}.{os.getpid()}.tmp"
        tmp.write_text(json.dumps({"uuid": uuid, "move": move, "copy": copy}))
        os.replace(tmp, wrapper / MARK)
        (wrapper / tree.TREE / ".cl9").mkdir(parents=True)
        Record("location", target, done={"arriving": "yes", "move": move}).save(wrapper / tree.TREE)
        (wrapper / tree.NOTES).mkdir()
        tree.unpack(stream, wrapper, size, entries)


def staged(path: str, uuid: str, move: str) -> dict:
    wrapper = _wrapper(Path(path))
    if not (_ours(wrapper, uuid, move) and (wrapper / tree.TREE).is_dir()):
        return {"files": [], "copy": ""}
    copy = _mark(wrapper).get("copy", "")
    return {"files": tree.listing([*tree.walk(wrapper / tree.TREE).items, *tree.notes(wrapper / tree.NOTES).items]), "copy": copy}


def _checked_copy(wrapper: Path, uuid: str, move: str, copy: str) -> None:
    if _mark(wrapper) != {"uuid": uuid, "move": move, "copy": copy}:
        raise PartError(f"{wrapper.name} is not the copy that was compared: another run made one meanwhile. Run the command again")


def check(path: str, uuid: str, move: str, copy: str) -> dict:
    """The copy, before the switch: would it start isolated, how many tickets does it have, and what is its manifest?"""
    final = Path(path)
    wrapper = _wrapper(final)
    _checked_copy(wrapper, uuid, move, copy)
    spec = (wrapper / tree.TREE / MANIFEST).read_text()
    project = Project.load(wrapper / tree.TREE)
    problems = []
    try:
        project.isolation.argv(["true"])
    except PartError as e:
        problems.append(str(e))
    try:
        tasks = _count(project)
    except PartError as e:
        tasks = -1
        problems.append(f"the tickets cannot be read: {e}")
    notes = [[name, tree.digest(f)] for name, _, f in tree.notes(wrapper / tree.NOTES).items]
    return {"tasks": tasks, "spec": spec, "problems": problems + _conflicts(Project(final, project.spec).agent.memory(), notes)}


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


def rename(path: str, target: str, move: str) -> None:
    """On the same disk nothing is copied; the record goes along."""
    project = Project.load(Path(path).resolve())
    memory, new = project.agent.memory(), Project(Path(target), project.spec).agent.memory()
    with locked(project.path / LOCK):
        record = _held(project.path, target, move)
        if why := _unseen(project, record):
            raise PartError(why)
        if os.path.lexists(target):
            raise PartError(f"{target} is there already")
        if memory is not None and memory != new:
            _take_notes(memory, new)
        os.rename(project.path, target)


def register(path: str, uuid: str, target: str, move: str, copy: str) -> dict:
    """The switch at the target: the copy gets its name, is registered and may be started. `warning`: what could not be set up."""
    final = Path(path)
    wrapper = _wrapper(final)
    with _writing(uuid):
        if not os.path.lexists(final):
            _checked_copy(wrapper, uuid, move, copy)
            os.rename(wrapper / tree.TREE, final)
        if not projects.holds(str(final), uuid):
            raise PartError(f"{final} is something else")
        with locked(final / LOCK):
            record = Record.load(final)
            if record is None or record.moved:
                return {"warning": ""}  # it is registered already; or has moved on since
            if (record.what, record.target, record.done.get("move")) != ("location", target, move):
                raise PartError(record.text())
            project = Project.load(final)
            if wrapper.is_dir() and _ours(wrapper, uuid, move):
                _take_notes(wrapper / tree.NOTES, project.agent.memory())
                _discard(wrapper)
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
