"""`cl9 migrate location TARGET` (ADR 0027 §4): move the project to another path. It runs where it is typed.

It has two ends, the source and the target, which do the same steps wherever they are (`moving.py`). What carries the order, so
that there are never two agents: the source is marked before the copy; at the switch it is marked moved and leaves its registry,
only then the target registers the project, and only then its agent starts. Every step can be asked for again."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO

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
from .manifest import ManifestError
from .migration import HANDOVER, Record
from .parts import PartError
from .project import Project
from .providers import ssh
from .registry import Place

# ---- the two ends -------------------------------------------------------------------------------

# what each step answers. A str is cleaned of control characters; "path" and "raw" are taken as they are or not at all,
# "text" may have lines. Another machine's answer is data: what is not like this is refused.
FILES = [("raw", "raw", int, int, "raw")]
ANSWERS: dict[str, dict] = {
    "facts": {"name": str, "uuid": str, "spec": "text", "problems": [str], "size": int, "entries": int, "tasks": int, "left": [str],
              "links": [str], "special": [str], "needs": [str], "tools": "tools", "schedules": [str], "notes": [("raw", str)],
              "secrets": bool, "agent": str, "own": bool, "session": str, "moved": bool},
    "look": {"path": "path", "state": str, "problems": [str], "same_disk": bool},
    "hold": {"ran": bool}, "listing": {"files": FILES}, "staged": {"files": FILES}, "check": {"tasks": int, "problems": [str]},
    "release": {}, "finish": {}, "register": {"warning": str}, "start": {},
}
STREAMS = ("pack", "unpack")  # their data is the tar stream
FAILED = "cl9-failed: "  # begins what the other machine says went wrong
ANSWER_LIMIT = 1024 * 1024
LISTING_LIMIT = 512 * ANSWER_LIMIT  # also when a machine announces more files than there could be
TEXT_LIMIT, SPEC_LIMIT = 4096, 32 * 1024
WAIT = 600  # seconds a step there may take; hashing a large project is slow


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


@dataclass(frozen=True)
class End:
    """One side of the move: this machine, or another, asked over SSH."""
    at: Location | None  # None: this machine

    def call(self, verb: str, limit: int = ANSWER_LIMIT, **args) -> dict:
        if self.at is None:
            return getattr(moving, verb)(**args)
        wait = WAIT + (env.handover_wait() if verb == "hold" else 0)
        with self._reached():
            r = ssh.ask(self.at.host, ["_end", verb, json.dumps(args)], timeout=wait, port=self.at.port, limit=limit)
            self._answered(r.returncode, r.stderr)
            return _checked(json.loads(r.stdout), ANSWERS[verb])  # pyright: ignore[reportReturnType]

    def pack(self, path: str, out: IO[bytes]) -> None:
        if self.at is None:
            return moving.pack(path, out)
        with self._reached():
            r = ssh.stream(self.at.host, ["_end", "pack", json.dumps({"path": path})], stdout=out, port=self.at.port)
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
            raise PartError(f"{self.at.label}: {what}: {e}; run the same command again, it goes on") from None
        except (ValueError, RecursionError) as e:
            raise PartError(f"{self.at.label}: wrong answer: {ssh.clean(str(e))}") from None

    def _answered(self, code: int, stderr: str) -> None:
        if code == 0:
            return
        assert self.at is not None
        _, marked, said = stderr.rpartition(FAILED)
        if not marked:
            said = "its cl9 is too old for this: update it there" if code == 2 else f"exit {code}: {stderr[-500:]}"
        raise PartError(f"{self.at.label}: " + "\n".join(map(ssh.clean, said.strip()[:4000].splitlines())))


def serve(verb: str, request: str) -> None:
    """`cl9 _end VERB REQUEST`: a step at this end, asked for by the machine the move is typed on."""
    args = json.loads(request)
    if verb == "pack":
        moving.pack(args["path"], sys.stdout.buffer)
    elif verb == "unpack":
        moving.unpack(**args, stream=sys.stdin.buffer)
    elif verb in ANSWERS:
        with contextlib.redirect_stdout(sys.stderr):  # stdout is for the answer
            out = getattr(moving, verb)(**args)
        click.echo(json.dumps(out or {}))
    else:
        raise PartError(f"no step {verb!r}")


def run(source: Place, target: str, handover: bool = True, force: bool = False) -> bool:
    """False when the owner did not agree. PartError when it cannot be done or failed: the same command goes on."""
    if index.load().old:
        raise index.IndexOld
    return _Move(source, *_target(target)).go(handover, force)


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
        if self._renamed():
            return self._finish_rename()
        facts = self.source.call("facts", path=self.place.path, uuid=self.place.uuid, target=self.target)
        if self.same_machine and self.place.path == self.path:
            return self._there_already()
        if not broadcast.UUID.fullmatch(facts["uuid"]) or self.place.uuid and facts["uuid"] != self.place.uuid:
            raise PartError("the project at the source is another one: `cl9 registry import` tells the registry where this one is")
        needs, tools = ([], {}) if self.same_machine else (facts["needs"], facts["tools"])  # what this machine has, it has
        look = self.dest.call("look", path=self.path, uuid=facts["uuid"], spec=facts["spec"], needs=needs, tools=tools,
                              notes=facts["notes"][:moving.NOTES_CHECKED], size=facts["size"], leaving=self.place.path if self.same_machine else "")
        if self.same_machine and self.place.path == look["path"]:
            return self._there_already()
        self._refuse(facts, look, force)
        rename = not self.to and not self.place.at and look["same_disk"] and not facts["moved"]
        handover = handover and bool(facts["agent"])
        click.echo("this needs your OK:\n" + "\n".join(f"  {ln}" for ln in self._plan(facts, look, rename, handover)))
        if not privileges.is_root() and not (sys.stdin.isatty() and click.confirm("do it?")):
            click.echo("not agreed to, nothing changed" + ("" if sys.stdin.isatty() else ": confirm on a terminal"))
            return False
        _note(facts["uuid"], {"name": facts["name"], "source": str(self.place), "target": self.target})
        if handover and self.place.at:  # what that machine says while it waits arrives only with its answer
            click.echo(f"asking the agent there to write {HANDOVER}, and waiting for it")
        ran = self.source.call("hold", path=self.place.path, uuid=facts["uuid"], target=self.target, handover=handover, force=force,
                               elsewhere=self.to is None and self.place.at is not None)["ran"]
        if rename:
            moving.rename(self.place.path, self.path)
            self._switch_target(facts, self.path, ran)
            _note(facts["uuid"], None)
        else:
            self._copy_and_switch(facts, look, ran)
        return True

    def _there_already(self) -> bool:
        click.echo("it is there already, nothing to do")
        return True

    # ---- the plan -------------------------------------------------------------------------------

    def _refuse(self, facts: dict, look: dict, force: bool) -> None:
        if self.same_machine and (_inside(look["path"], self.place.path) or _inside(self.place.path, look["path"])):
            raise PartError(f"{look['path']} and {self.place.path} are one inside the other")
        problems = [*facts["problems"], *look["problems"]]
        if look["state"] == "taken" or look["state"] in ("arriving", "arrived") and not facts["moved"]:
            problems.append(f"something is at {self.target} or beside it already: nothing there is ever written over")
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
            for key, what in (("left", "can be built again"), ("links", "links that lead out of the folder"), ("special", "no files")):
                if facts[key]:
                    out.append(f"left behind, {what}: {', '.join(map(registry.clean, facts[key]))}")
            if facts["secrets"]:
                out.append("the encrypted secrets store comes along as it is: `cl9 secret unlock` there")
        if self.to:
            out.append(f"the registry here will name it at {self.target}")
        if not self.same_machine:
            out.append("what is in the folder, such as git hooks, .envrc or the manifest's `screen.wrap`, runs as you at the target")
            if facts["schedules"]:
                out.append(f"cron.toml on the source machine names it ({', '.join(map(registry.clean, facts['schedules']))}): that will not reach it any more")
        if facts["agent"]:
            out.append(f"the agent {f'writes {HANDOVER}, ' if handover else ''}is stopped, and started at the target")
        if facts["session"]:
            out.append(f"the conversation {registry.clean(facts['session'])} stays where it was; a new one begins")
        return out

    # ---- carrying it out ------------------------------------------------------------------------

    def _copy_and_switch(self, facts: dict, look: dict, ran: bool) -> None:
        if look["state"] in ("free", "copying"):
            self._carry(facts, look)
        self.source.call("release", path=self.place.path, uuid=facts["uuid"], target=self.target)
        self._switch_target(facts, look["path"], ran)
        _note(facts["uuid"], None)  # first: from here on the registry says where it is, also when the next answer is lost
        self.source.call("finish", path=self.place.path, target=self.target)

    def _carry(self, facts: dict, look: dict) -> None:
        """Copy, and verify: nothing is switched when anything differs."""
        path = look["path"]
        limit = min(ANSWER_LIMIT + facts["entries"] * 1024, LISTING_LIMIT)
        listed = lambda: tree.differences(self.source.call("listing", path=self.place.path, limit=limit)["files"],
                                          self.dest.call("staged", path=path, limit=limit)["files"])
        if look["state"] == "free" or listed():
            click.echo(f"copying to {self.target}")
            self._transfer(path, facts)
            if wrong := listed():
                raise PartError("the copy is not what the source has, so nothing is switched: " + "; ".join(map(registry.clean, wrong[:10])))
        found = self.dest.call("check", path=path)
        if found["tasks"] != facts["tasks"]:
            found["problems"].append(f"{found['tasks']} tickets there, {facts['tasks']} here")
        if found["problems"]:
            raise PartError("nothing is switched:\n" + "\n".join(f"  {p}" for p in found["problems"]))

    def _transfer(self, path: str, facts: dict) -> None:
        """From one end into the other through a pipe, so that it is stored nowhere in between."""
        r, w = os.pipe()
        failed: list[Exception] = []

        def send() -> None:
            try:
                with open(w, "wb") as out:
                    self.source.pack(self.place.path, out)
            except (OSError, RuntimeError, ManifestError) as e:  # said below, on the caller's thread
                failed.append(e)

        sender = threading.Thread(target=send, daemon=True)
        sender.start()
        try:
            with open(r, "rb") as stream:
                self.dest.unpack(stream, path=path, uuid=facts["uuid"], target=self.target, size=facts["size"], entries=facts["entries"])
        finally:
            sender.join()
            if failed and not isinstance(failed[0], BrokenPipeError):  # else the target stopped reading: its own error says why
                raise failed[0]

    def _switch_target(self, facts: dict, path: str, ran: bool) -> None:
        """Register at the target, note it here, and only then start the agent."""
        uuid = facts["uuid"]
        if warning := self.dest.call("register", path=path, uuid=uuid, target=self.target)["warning"]:
            click.echo(registry.clean(warning))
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
                click.echo(f"the move is done, but the agent did not start: {e}: `cl9 agent start` there")

    # ---- a rename that was interrupted ----------------------------------------------------------

    def _renamed(self) -> bool:
        """The folder has its new name already, and the end is missing."""
        if self.to or self.place.at or self.place.path != self.path and os.path.lexists(self.place.path):
            return False
        record = Record.load(Path(self.path))
        return record is not None and (record.what, record.target, record.moved) == ("location", self.target, False) and "arriving" not in record.done

    def _finish_rename(self) -> bool:
        record = Record.load(Path(self.path))
        assert record is not None
        spec = Project.load(Path(self.path)).spec
        self._switch_target({"uuid": spec.uuid, "name": spec.name}, self.path, record.ran)
        _note(spec.uuid, None)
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
# For `-p`: between the switch at the source and the registry entry, only this says where the source is.

def _notes_file() -> Path:
    return env.home() / "state" / "moving.json"


def _notes() -> dict[str, dict[str, str]]:
    try:
        data = json.loads(_notes_file().read_text())
        return {u: {k: str(row[k]) for k in ("name", "source", "target")} for u, row in data.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _note(uuid: str, row: dict[str, str] | None) -> None:
    data = _notes()
    if row is None:
        data.pop(uuid, None)
    else:
        data[uuid] = row
    path = _notes_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)


def unfinished(which: str, target: str) -> Place | None:
    """The source of a move to `target` that has begun here, for the project `which` means."""
    wanted = _target(target)[1]
    rows = [(u, row) for u, row in _notes().items() if row["target"] == wanted]
    fits = projects.fitting(which, [(u, row["name"]) for u, row in rows])
    if len(fits) != 1:
        return None
    uuid, row = rows[fits[0]]
    at = location.parse(row["source"])
    return Place(uuid, row["name"], at.path if at else row["source"], at)
