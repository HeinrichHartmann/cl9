"""`cl9 migrate location TARGET` (ADR 0027 §4): move the project to another path. It runs where it is typed.

It has two ends, the source and the target, which do the same steps wherever they are (`moving.py`). What carries the order, so
that there are never two agents: the source is marked before the copy; at the switch it is marked moved and leaves its registry,
only then the target registers the project, and only then its agent starts. Every step can be asked for again.

What counts is that a move finishes: a broken connection is tried again, what changed is copied again, and where it cannot go on,
both ends stay marked "in migration" and the same command resumes it. A move has an id, made here at the first yes and kept with
what has begun (`state/moving.json`); the records at both ends carry it. A lock for the project's uuid keeps two runs on this
machine apart."""

from __future__ import annotations

import contextlib
import json
import math
import os
import shlex
import sys
import threading
import time
import uuid as uuids
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO, Any

import click

from . import (
    broadcast,
    env,
    index,
    location,
    moving,
    privileges,
    projects,
    registry,
    sending,
    tree,
)
from .location import Location
from .manifest import Manifest, ManifestError
from .migration import HANDOVER, Record, locked, moves, moves_file, now
from .parts import PartError
from .providers import ssh
from .registry import Place

# ---- the two ends -------------------------------------------------------------------------------

# what each step answers. A str is cleaned of control characters; "path" and "raw" are taken as they are or not at all,
# "text" may have lines. Another machine's answer is data: what is not like this is refused.
FILES = [("raw", "raw", int, int, "raw")]
ANSWERS: dict[str, dict] = {
    "facts": {"name": str, "uuid": str, "spec": "text", "problems": [str], "size": int, "entries": int, "tasks": int, "left": [str],
              "links": [str], "special": [str], "needs": [str], "tools": "tools", "schedules": [str], "notes": [("raw", str)],
              "secrets": bool, "agent": str, "own": bool, "session": str, "moved": bool, "unnoted": [str], "ran": bool,
              "finished": bool, "terminals": [str], "blind": str},
    "look": {"path": "path", "state": str, "problems": [str], "same_disk": bool},
    "hold": {"refused": str}, "listing": {"files": FILES, "seen": str, "newest": int, "tasks": int}, "staged": {"files": FILES, "copy": str},
    "check": {"tasks": int, "problems": [str], "spec": "text"}, "release": {"changed": [str]}, "finish": {}, "register": {"warning": str}, "start": {},
    "mark": {}, "unmark": {},
    "give_up": {"target": str},
}
STREAMS = ("pack", "unpack")  # their data is the tar stream
FAILED = "cl9-failed: "  # begins what the other machine says went wrong
ANSWER_LIMIT = 1024 * 1024
ENTRY_LIMIT, LISTING_LIMIT = 4096, 256 * ANSWER_LIMIT  # bytes of a listing: for each announced file, and at most
TEXT_LIMIT, SPEC_LIMIT = 4096, 32 * 1024
WAIT = 600  # seconds a step there may take
PAUSES = (2, 4, 8, 16, 30, 60)  # seconds before a step is tried again after a broken connection: about two minutes in all
TRIES = 3  # times the files are copied again when they changed meanwhile
UNTIMED = ("listing", "staged")  # hashing takes as long as the project is large; ssh itself notices a dead connection


def _checked(value: object, shape: object) -> object:
    """ValueError."""
    if isinstance(shape, dict):
        if not isinstance(value, dict):
            raise ValueError("no object")  # noqa: TRY004 - one kind of error for a wrong answer
        return {k: _checked(value.get(k), s) for k, s in shape.items()}
    if isinstance(shape, list):
        if not isinstance(value, list):
            raise ValueError("no list")  # noqa: TRY004
        return [_checked(v, shape[0]) for v in value]
    if isinstance(shape, tuple):
        if not isinstance(value, list) or len(value) != len(shape):
            raise ValueError("no row")
        return [_checked(v, s) for v, s in zip(value, shape, strict=True)]
    if shape == "tools":
        if not isinstance(value, dict):
            raise ValueError("no object")
        return {_checked(k, str): None if v is None else _checked(v, str) for k, v in value.items()}
    if shape is int or shape is bool:
        if type(value) is not shape or isinstance(value, int) and value < -1:
            raise ValueError(f"no {shape.__name__}")
        return value
    if not isinstance(value, str) or len(value) > (SPEC_LIMIT if shape == "text" else TEXT_LIMIT):
        raise ValueError("no text, or too long")
    if shape is str:
        return ssh.clean(value)
    if shape == "path" and (not value.startswith("/") or ssh.clean(value) != value):
        raise ValueError("no path")
    return value


class Lost(PartError):
    """The connection to the other machine failed."""


def _again(step: Callable[[], Any]) -> Any:
    """Every step can be asked for again, so a broken connection is waited out."""
    for pause in PAUSES:
        try:
            return step()
        except Lost as e:
            click.echo(f"{_lines(str(e))}; trying again in {pause} s")
            time.sleep(pause)
    return step()


@dataclass
class End:
    """One side of the move: this machine, or another, asked over SSH."""
    at: Location | None  # None: this machine
    patient: bool = False  # the move has begun: a broken connection is tried again

    def call(self, verb: str, limit: int = ANSWER_LIMIT, **args) -> dict:
        if self.at is None:
            return getattr(moving, verb)(**args)
        ask = lambda: self._ask(verb, limit, args)
        return _again(ask) if self.patient else ask()

    def _ask(self, verb: str, limit: int, args: dict) -> dict:
        assert self.at is not None
        wait = math.inf if verb in UNTIMED else WAIT + (env.handover_wait() if verb == "hold" else 0)
        with self._reached():
            r = ssh.ask(self.at.host, ["_end", verb, json.dumps(args)], timeout=wait, port=self.at.port, limit=limit)
            self._answered(r.returncode, r.stderr)
            return _checked(json.loads(r.stdout), ANSWERS[verb])  # pyright: ignore[reportReturnType]

    def pack(self, out: IO[bytes], **args) -> None:
        if self.at is None:
            return moving.pack(**args, out=out)
        with self._reached():
            r = ssh.stream(self.at.host, ["_end", "pack", json.dumps(args)], stdout=out, port=self.at.port)
            self._answered(r.returncode, r.stderr)

    def unpack(self, stream: IO[bytes], **args) -> None:
        if self.at is None:
            return moving.unpack(**args, stream=stream)
        with self._reached():
            r = ssh.stream(self.at.host, ["_end", "unpack", json.dumps(args)], stdin=stream, port=self.at.port)
            self._answered(r.returncode, r.stderr)

    @contextlib.contextmanager
    def _reached(self) -> Iterator[None]:
        assert self.at is not None
        try:
            yield
        except ssh.SshError as e:
            what = registry.PROBLEMS[type(e)]
            kind = Lost if isinstance(e, ssh.NotReached | ssh.BrokenOff) else PartError
            raise kind(f"{self.at.label}: {what}: {e}; run the same command again, it goes on") from None
        except (ValueError, RecursionError) as e:
            raise PartError(f"{self.at.label}: wrong answer: {e}") from None

    def _answered(self, code: int, stderr: str) -> None:
        if code == 0:
            return
        assert self.at is not None
        _, marked, said = stderr.rpartition(FAILED)
        if not marked:
            said = "its cl9 is too old for this: update it there" if code == 2 else f"exit {code}: {stderr[-500:]}"
        raise PartError(f"{self.at.label}: {said.strip()[:4000]}")


def serve(verb: str, request: str) -> None:
    """`cl9 _end VERB REQUEST`: a step at this end, asked for by the machine the move is typed on."""
    args = json.loads(request)
    if verb == "pack":
        moving.pack(**args, out=sys.stdout.buffer)
    elif verb == "unpack":
        moving.unpack(**args, stream=sys.stdin.buffer)
    elif verb in ANSWERS:
        with contextlib.redirect_stdout(sys.stderr):  # stdout is for the answer
            out = getattr(moving, verb)(**args)
        click.echo(json.dumps(out or {}))
    else:
        raise PartError(f"no step {verb!r}")


def _lines(text: str) -> str:
    """An error may quote what another machine or a file name said: no control characters reach the terminal."""
    return "\n".join(map(ssh.clean, text.split("\n")))


@contextlib.contextmanager
def _said() -> Iterator[None]:
    """The one place where what went wrong is cleaned."""
    try:
        yield
    except (OSError, RuntimeError, LookupError, ManifestError) as e:
        raise PartError(_lines(str(e.args[0]) if isinstance(e, LookupError) else str(e))) from None


def _state_folder() -> Path:
    folder = env.home() / "state"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@contextlib.contextmanager
def _alone(uuid: str) -> Iterator[None]:
    """One run at a time for a project, where it is typed."""
    if not broadcast.UUID.fullmatch(uuid):
        raise PartError("the source has no proper uuid: `cl9 doctor --fix` there")
    with locked(_state_folder() / f"moving-{uuid.lower()}.lock", wait=False) as free:
        if not free:
            raise PartError("another `cl9 migrate location` of this project is running on this machine")
        yield


def run(source: Place, target: str, handover: bool = True, force: bool = False) -> bool:
    """False when the owner did not agree. PartError when it cannot be done or failed: the same command goes on."""
    with _said():
        if index.load().old:
            raise index.IndexOld
        to = _target(target)
        uuid = source.uuid or Manifest.load(Path(source.path)).uuid
        with _alone(uuid):
            return _Move(replace(source, uuid=uuid), *to).go(handover, force)


def give_up(source: Place) -> bool:
    """End a move that has not switched yet. No lock: it has to work while a run goes on, which stops at its next step."""
    with _said():
        uuid = source.uuid or Manifest.load(Path(source.path)).uuid
        click.echo(f"the move of the project at {source} is given up: what has begun is left as it is, and no run goes on with it")
        if not _agreed():
            return False
        target = End(source.at).call("give_up", path=source.path, uuid=uuid)["target"]
        _note(uuid, None)  # a move after this one is a new one
        at = location.parse(target)
        name = Path(at.path if at else target).name
        click.echo(f"given up: the project stays at {source}; `cl9 agent start` there, when you want its agent\n"
                   f"an unfinished copy may be beside {target}, in .{name}{tree.MOVING}: remove it before you move there again")
        return True


def _agreed() -> bool:
    if privileges.is_root() or sys.stdin.isatty() and click.confirm("do it?"):
        return True
    click.echo("not agreed to, nothing changed" + ("" if sys.stdin.isatty() else ": confirm on a terminal"))
    return False


def _target(target: str) -> tuple[Location | None, str]:
    """Where to, as typed: a path of this machine made absolute here, or a location."""
    try:
        at = location.parse(target)
    except ValueError as e:
        raise PartError(str(e)) from None
    if at is None:
        given = Path(os.path.abspath(os.path.expanduser(target)))
        return None, str(given.parent.resolve() / given.name)
    if not at.path:
        raise PartError(f"say where on that machine: {at.machine}/~/PATH")
    return at, str(at)


class _Move:
    def __init__(self, source: Place, to: Location | None, target: str):
        self.place, self.to, self.target = source, to, target
        self.source, self.dest = End(source.at), End(to)
        self.same_machine = (source.at.machine if source.at else None) == (to.machine if to else None)
        self.path = to.path if to else target  # the folder on the target machine

    def go(self, handover: bool, force: bool) -> bool:
        begun = moves().get(self.place.uuid)
        if begun and (begun["source"], begun["target"]) != (str(self.place), self.target):
            begun = None
        if (renamed := moves().get(self.place.uuid) or self._carried_along()) and self._renamed(renamed):
            return self._finish_rename(renamed)
        move = begun["move"] if begun else uuids.uuid4().hex  # kept from the first yes on
        facts = self.source.call("facts", path=self.place.path, uuid=self.place.uuid, target=self.target, move=move)
        if facts["finished"]:  # only the answer of the last step was lost
            _note(self.place.uuid, None)
            return self._there_already()
        if self.same_machine and self.place.path == self.path:
            return self._there_already()
        if facts["uuid"] != self.place.uuid:
            raise PartError("the project at the source is another one: `cl9 registry import` tells the registry where this one is")
        needs, tools = ([], {}) if self.same_machine else (facts["needs"], facts["tools"])  # what this machine has, it has
        look = self.dest.call("look", path=self.path, uuid=self.place.uuid, move=move, spec=facts["spec"], needs=needs, tools=tools,
                              notes=facts["notes"][:moving.NOTES_CHECKED], size=facts["size"], leaving=self.place.path if self.same_machine else "")
        if self.same_machine and self.place.path == look["path"]:
            return self._there_already()
        self._refuse(facts, look, force)
        rename = not self.to and not self.place.at and look["same_disk"] and not facts["moved"]
        handover = handover and bool(facts["agent"])
        click.echo("this needs your OK:\n" + "\n".join(f"  {ssh.clean(ln)}" for ln in self._plan(facts, look, rename, handover)))
        if not _agreed():
            return False
        since = begun["since"] if begun else now()
        note = {"name": facts["name"], "source": str(self.place), "target": self.target, "move": move, "ran": "yes" if facts["ran"] else "",
                "since": since}
        _note(self.place.uuid, note)
        self.source.patient = self.dest.patient = True
        if not facts["moved"]:
            self._mark(facts, "" if rename else look["path"], move, since, handover=handover, force=force, new=begun is None)
        if rename:
            moving.rename(self.place.path, self.path, move)
            self._switch_target(facts, self.path, move, "", facts["ran"])
            _note(self.place.uuid, None)
        else:
            self._copy_and_switch(facts, look, move)
        return True

    def _mark(self, facts: dict, path: str, move: str, since: str, *, handover: bool, force: bool, new: bool) -> None:
        """Both ends are marked "in migration" before anything else: the target's place (`path`, empty for a rename), then the
        source, whose `hold` also asks for the handover and ends the agent."""
        uuid = self.place.uuid
        if path:
            self.dest.call("mark", path=path, uuid=uuid, target=self.target, move=move, since=since)
        if handover and self.place.at:  # what that machine says while it waits arrives only with its answer
            click.echo(f"asking the agent there to write {HANDOVER}, and waiting for it")
        if why := self.source.call("hold", path=self.place.path, uuid=uuid, target=self.target, move=move, handover=handover, force=force,
                                   elsewhere=self.place.at is not None, agent=bool(facts["agent"]), terminals=facts["terminals"],
                                   since=since)["refused"]:
            if new:
                if path:
                    self.dest.call("unmark", path=path, uuid=uuid, move=move)
                _note(uuid, None)
            raise PartError(why)

    def _there_already(self) -> bool:
        click.echo("it is there already, nothing to do")
        return True

    # ---- the plan -------------------------------------------------------------------------------

    def _refuse(self, facts: dict, look: dict, force: bool) -> None:
        if self.same_machine and (_inside(look["path"], self.place.path) or _inside(self.place.path, look["path"])):
            raise PartError(f"{look['path']} and {self.place.path} are one inside the other")
        if facts["moved"] and look["state"] == "free":
            raise PartError(f"the source was switched over already, and nothing is at {self.target}: the copy there is gone, and it is not copied "
                            f"again. What is in {self.place.path} is complete: if the project is nowhere else, remove .cl9/migration.json there")
        problems = [*facts["problems"], *look["problems"]]
        if look["state"] == "taken" or look["state"] in ("arriving", "arrived") and not facts["moved"]:
            name = Path(look["path"]).name
            problems.append(f"something is at {self.target} or beside it (.{name}{tree.MOVING}) already: nothing there is ever written over")
        if problems:
            raise PartError("not moved:\n" + "\n".join(f"  {p}" for p in problems))
        if facts["own"]:
            raise PartError("called by the project's own agent, which has to be stopped for it: the owner runs this in another terminal")
        if facts["agent"] in sending.BUSY and not force:
            raise PartError(f"the agent is {facts['agent']}; wait, or use --force")

    def _plan(self, facts: dict, look: dict, rename: bool, handover: bool) -> list[str]:
        out = [f"{facts['name']} moves from {self.place} to {self.target}"]
        if rename:
            out += ["the folder is renamed, with all that is in it; nothing stays at the old path",
                    "comes along too: what the agent noted for itself about the project; does not: the conversation",
                    "what holds the old path, such as a .venv, has to be made again"]
        else:
            tickets = f", {facts['tasks']} tickets" if facts["tasks"] > 0 else ""
            along = f"{facts['entries']} files and folders, {_size(facts['size'])}, with uncommitted work{tickets}"
            out += [f"comes along: {along}, what the agent noted for itself; uuid and name stay",
                    "does not: logins, keys and passphrases, running processes, the conversation",
                    f"the source stays in {self.place.path} until you delete it; its agent does not start there any more"]
            for key, what in (("left", "can be built again"), ("links", "links that lead out of the folder"), ("special", "no files"),
                              ("unnoted", "links and the like among the agent's notes")):
                if facts[key]:
                    out.append(f"left behind, {what}: {', '.join(facts[key])}")
            if facts["secrets"]:
                out.append("the encrypted secrets store comes along as it is: `cl9 secret unlock` there")
        if self.to:
            out.append(f"the registry here will name it at {self.target}")
        if not self.same_machine:
            spec = Manifest.parse(facts["spec"])
            agent = shlex.join([spec.agent.provider, *spec.agent.args])
            out += ["what is in the folder, such as git hooks, .envrc or the manifest's commands, runs as you at the target",
                    f"at the target: isolation {spec.isolation}; the agent: {agent}; screen.wrap: {shlex.join(spec.screen_wrap) or 'none'}"]
            if facts["schedules"]:
                out.append(f"cron.toml on the source machine names it ({', '.join(facts['schedules'])}): that will not reach it any more")
        if facts["terminals"]:
            out.append(f"open terminals with no agent cl9 knows of are closed: {', '.join(facts['terminals'])}")
        if facts["blind"]:
            out.append(f"the open terminals cannot be seen ({facts['blind']}): end what runs in the project yourself")
        if facts["agent"]:
            out.append(f"the agent {f'writes {HANDOVER}, ' if handover else ''}is stopped, and started at the target")
        elif facts["ran"]:
            out.append("its agent ran before this move began: it is started at the target")
        if facts["session"]:
            out.append(f"the conversation {facts['session']} stays where it was; a new one begins")
        return out

    # ---- carrying it out ------------------------------------------------------------------------

    def _copy_and_switch(self, facts: dict, look: dict, move: str) -> None:
        # also after the switch at the source, as long as the copy has no name yet
        unnamed, names = look["state"] in ("free", "copying"), ""
        for tried in range(TRIES):
            copy, seen, newest, changed = self._carry(facts, look, move, look["state"] == "copying" and not tried) if unnamed else ("", "", 0, [])
            changed = changed or self.source.call("release", path=self.place.path, uuid=self.place.uuid, target=self.target, move=move,
                                                  seen=seen, newest=newest)["changed"]
            if not changed:
                break
            names = ", ".join(map(ssh.clean, changed[:10]))
            click.echo(f"not the same any more since it was copied: {names}" + ("; copying again" if tried + 1 < TRIES else ""))
        else:
            raise PartError(f"unfinished: {TRIES} times it changed while it was copied ({names}): run the same command again")
        self._switch_target(facts, look["path"], move, copy, facts["ran"])
        self.source.call("finish", path=self.place.path, target=self.target, move=move)
        _note(self.place.uuid, None)

    def _carry(self, facts: dict, look: dict, move: str, there: bool) -> tuple[str, str, int, list[str]]:
        """Copy, unless what is `there` is enough, and verify. Returns which copy was verified, what the source looked like then,
        and what differs."""
        path = look["path"]
        limit = min(ANSWER_LIMIT + facts["entries"] * ENTRY_LIMIT, LISTING_LIMIT)

        def compared() -> tuple[list[str], str, dict]:
            sent = self.source.call("listing", path=self.place.path, target=self.target, move=move, limit=limit)
            got = self.dest.call("staged", path=path, uuid=self.place.uuid, move=move, limit=limit)
            return tree.differences(sent["files"], got["files"]), got["copy"], sent

        wrong, copy, sent = compared() if there else ([""], "", {})
        if wrong:
            click.echo(f"copying to {self.target}")
            _again(lambda: self._transfer(path, facts, move))
            wrong, copy, sent = compared()
        if wrong:
            return copy, "", 0, wrong
        found = self.dest.call("check", path=path, uuid=self.place.uuid, move=move, copy=copy)
        if found["tasks"] != sent["tasks"] and not found["problems"]:
            return copy, "", 0, [f"{found['tasks']} tickets there, {sent['tasks']} here"]
        if not self.same_machine and found["spec"] != facts["spec"]:
            found["problems"].append("the manifest in the copy is not the one the plan was made from: run the command again")
        if found["problems"]:
            raise PartError("nothing is switched:\n" + "\n".join(f"  {p}" for p in found["problems"]))
        return copy, sent["seen"], sent["newest"], []

    def _transfer(self, path: str, facts: dict, move: str) -> None:
        """From one end into the other through a pipe, so that it is stored nowhere in between."""
        r, w = os.pipe()
        failed: list[Exception] = []

        def send() -> None:
            try:
                with open(w, "wb") as out:
                    self.source.pack(out, path=self.place.path, target=self.target, move=move)
            except (OSError, RuntimeError, ManifestError) as e:  # said below, on the caller's thread
                failed.append(e)

        sender = threading.Thread(target=send, daemon=True)
        sender.start()
        try:
            with open(r, "rb") as stream:
                self.dest.unpack(stream, path=path, uuid=self.place.uuid, target=self.target, move=move, size=facts["size"], entries=facts["entries"])
        finally:
            sender.join()
            if failed and not isinstance(failed[0], BrokenPipeError):  # else the target stopped reading: its own error says why
                raise failed[0]

    def _switch_target(self, facts: dict, path: str, move: str, copy: str, ran: bool) -> None:
        """Register at the target, note it here, and only then start the agent: when the plan said so."""
        uuid = self.place.uuid
        if warning := self.dest.call("register", path=path, uuid=uuid, target=self.target, move=move, copy=copy)["warning"]:
            click.echo(warning)
        if self.to:  # the registry here names the new place; one of this machine's, the target has written itself
            registry.apply([Place(uuid, facts["name"], path, replace(self.to, path=path))])
        if not os.path.exists(os.curdir):
            os.chdir(Path.home())  # the old folder is gone
        click.echo(f"the project is now at {self.target}")
        if ran:
            try:
                self.dest.call("start", path=path, uuid=uuid)
                click.echo("its agent is started")
            except (OSError, RuntimeError) as e:
                click.echo(_lines(f"the move is done, but the agent did not start: {e}: `cl9 agent start` there"))

    # ---- a rename that was interrupted ----------------------------------------------------------

    def _renamed(self, note: dict[str, str]) -> bool:
        """The folder has its new name already, and the end is missing."""
        old = note["source"]
        if self.to or self.place.at or note["target"] != self.target or old == self.path or os.path.lexists(old):
            return False
        record = Record.load(Path(self.path))
        if record is None:  # registered: only the start may be missing
            return projects.holds(self.path, self.place.uuid)
        return (record.what, record.target, record.done.get("move"), record.moved) == ("location", self.target, note["move"], False) \
            and "arriving" not in record.done

    def _carried_along(self) -> dict[str, str] | None:
        """The note of a rename, made again from the record that moved along, when `state/moving.json` is lost."""
        if self.to or self.place.at or self.place.path != self.path:
            return None
        record = Record.load(Path(self.path))
        old = record.done.get("from", "") if record else ""
        if record is None or record.what != "location" or not old or old == self.path:
            return None
        return {"name": Manifest.load(Path(self.path)).name, "source": old, "target": record.target,
                "move": record.done.get("move", ""), "ran": "yes" if record.ran else ""}

    def _finish_rename(self, note: dict[str, str]) -> bool:
        self._switch_target({"name": note["name"]}, self.path, note["move"], "", bool(note["ran"]))
        _note(self.place.uuid, None)
        return True


def _inside(path: str, folder: str) -> bool:
    return folder in map(str, Path(path).parents)


def _size(n: int) -> str:
    for unit in ("bytes", "KB", "MB"):
        if n < 1024:
            return f"{n} {unit}"
        n //= 1024
    return f"{n} GB"


# ---- what has begun -----------------------------------------------------------------------------

def _note(uuid: str, row: dict[str, str] | None) -> None:
    with locked(_state_folder() / "moving.lock"):  # other projects' moves write it too
        _write_note(uuid, row)


def _write_note(uuid: str, row: dict[str, str] | None) -> None:
    data = moves()
    if row is None:
        data.pop(uuid, None)
    else:
        data[uuid] = row
    path = moves_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)


def unfinished(which: str, target: str | None) -> Place | None:
    """The source of a move that has begun here (to `target`, when given), for the project `which` means."""
    with _said():
        wanted = None if target is None else _target(target)[1]
    rows = [(u, row) for u, row in moves().items() if wanted in (None, row["target"])]
    fits = projects.fitting(which, [(u, row["name"]) for u, row in rows])
    if len(fits) != 1:
        return None
    uuid, row = rows[fits[0]]
    at = location.parse(row["source"])
    return Place(uuid, row["name"], at.path if at else row["source"], at)
