"""Remotes: other machines, each a name for how SSH reaches it (ADR 0025). `$CL9_HOME/remotes.toml` names them and is the
owner's to edit; what each last answered is kept in `state/remotes.json`, a cache that may be deleted. Every machine stays the
authority over its own projects: here they are only asked for.

Without remotes nothing here starts ssh."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import tempfile
import tomllib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

import click

from . import env, projects
from .broadcast import UUID
from .providers import ssh

T = TypeVar("T")
LOCAL = "local"  # what lists call this machine; no remote can have the name
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
FIELDS = {"project": (str,), "uuid": (str,), "agent": (str, type(None)), "outdated": (bool,), "path": (str,)}  # of `list --json`


@dataclass(frozen=True)
class Remote:
    name: str
    ssh: str  # a destination for ssh
    cl9: str = "cl9"  # the command there


def file() -> Path:
    return env.home() / "remotes.toml"


def cache() -> Path:
    return env.home() / "state" / "remotes.json"


def _read() -> str:
    try:
        return file().read_text()
    except (FileNotFoundError, PermissionError):  # the second: an isolated agent; the file is the operator's
        return ""


def _parse(text: str) -> dict[str, Remote]:
    try:
        out = {}
        for name, r in tomllib.loads(text).get("remotes", {}).items():
            host, cl9 = r["ssh"], r.get("cl9", "cl9")
            if not (isinstance(host, str) and isinstance(cl9, str) and host and cl9) or name == LOCAL:
                raise ValueError(f"remote {name!r}")
            out[name] = Remote(name, host, cl9)
        return out
    except (tomllib.TOMLDecodeError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise click.ClickException(f"wrong entry in {file()}: {type(e).__name__}: {e}") from None


def load() -> dict[str, Remote]:
    return _parse(_read())


def _write(path: Path, text: str) -> None:
    """In one step, so that nobody reads half of it."""
    path = path.resolve()  # a linked file stays linked
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def add(name: str, host: str, cl9: str) -> Remote:
    """Ask the machine for its projects, and only when it answers record it. Nothing is written there."""
    if not NAME.fullmatch(name) or name == LOCAL:
        raise click.ClickException(f"{name!r} cannot name a remote: letters, digits, `.`, `_` and `-`, and not {LOCAL!r}")
    if name in load():
        raise click.ClickException(f"there is a remote {name!r} already: `cl9 remote remove {name}` first")
    for what, value in (("--ssh", host), ("--cl9", cl9)):
        if not value or value != ssh.clean(value) or value.startswith("-"):
            raise click.ClickException(f"{what}: {value!r} is not usable")
    remote = Remote(name, host, cl9)
    answer = _ask(remote)
    if answer.problem:
        raise click.ClickException(f"{name}: {answer.problem}: {answer.detail}; nothing recorded")
    text = _read()
    more = f"[remotes.{_key(name)}]\nssh = {_string(host)}\n" + (f"cl9 = {_string(cl9)}\n" if cl9 != "cl9" else "")
    new = text + ("" if not text else "\n" if text.endswith("\n") else "\n\n") + more
    _parse(new)  # e.g. `remotes = {…}` written by hand: no table can be added to that
    _write(file(), new)
    _remember([answer])
    return remote


def _string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)  # a TOML string too, without control characters


def _key(name: str) -> str:
    return _string(name) if "." in name else name


def remove(name: str) -> None:
    """Forget a remote; what the owner wrote around its table stays."""
    before = load()
    if name not in before:
        raise click.ClickException(f"no remote {name!r}")
    lines = _read().splitlines(keepends=True)
    head = re.compile(rf"""\s*\[\s*remotes\s*\.\s*(["']?){re.escape(name)}\1\s*\]""")
    start = next((n for n, ln in enumerate(lines) if head.match(ln)), None)
    if start is not None:
        end = next((n for n in range(start + 1, len(lines)) if lines[n].lstrip().startswith("[")), len(lines))
        while end > start + 1 and lines[end - 1].lstrip()[:1] in ("", "#"):  # belongs to what follows
            end -= 1
        del lines[start:end]
    text = "".join(lines).strip("\n")
    if start is None or _parse(text) != {k: v for k, v in before.items() if k != name}:
        raise click.ClickException(f"{name!r} is not written as a table of its own: remove it from {file()} by hand")
    _write(file(), text + "\n" if text else "")
    _remember([], forget=name)


# ---- what they answer ---------------------------------------------------------------------------

@dataclass
class Answer:
    """What is known of one remote's projects, and how asking it went."""
    remote: Remote
    rows: list[dict]  # as `list --json` gives them
    seen: str  # when the rows were answered; "" when never
    problem: str = ""  # "" | "not reached" | "no cl9" | "broken off" | "wrong answer"
    detail: str = ""


def _rows(data: object) -> list[dict]:
    """Another machine's `list --json` is data: known fields only, without control characters. ValueError."""
    if not isinstance(data, list):
        raise ValueError("not a list")  # noqa: TRY004 - all of a wrong answer is one kind of error
    out = []
    for row in data:
        if not isinstance(row, dict) or not all(k in row and isinstance(row[k], t) for k, t in FIELDS.items()):
            raise ValueError("not a list of projects")
        kept = {k: ssh.clean(v) if isinstance(v := row[k], str) else v for k in FIELDS}
        if not UUID.fullmatch(kept["uuid"]):
            raise ValueError("a project without a uuid")
        out.append(kept)
    return out


def cached() -> dict[str, tuple[str, list[dict]]]:
    """name -> when, rows. A broken cache is an empty one."""
    try:
        data = json.loads(cache().read_text())
        return {name: (ssh.clean(a["seen"]), _rows(a["projects"])) for name, a in data.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _remember(answers: list[Answer], forget: str = "") -> None:
    data = {name: {"seen": seen, "projects": rows} for name, (seen, rows) in cached().items() if name != forget}
    data |= {a.remote.name: {"seen": a.seen, "projects": a.rows} for a in answers}
    try:
        _write(cache(), json.dumps(data))
    except OSError:
        pass  # it is a cache


def _ask(remote: Remote) -> Answer:
    """One remote's answer now; with a problem it has no rows."""
    try:
        r = ssh.ask(remote.ssh, ["list", "--json"], cl9=remote.cl9)
        if r.returncode != 0:
            raise ValueError(f"`list` there exited {r.returncode}: {ssh.clean(r.stderr.strip()[-200:])}")
        return Answer(remote, _rows(json.loads(r.stdout)), dt.datetime.now().astimezone().isoformat(timespec="seconds"))
    except ssh.NotReached as e:
        problem, detail = "not reached", str(e)
    except ssh.NoCl9 as e:
        problem, detail = "no cl9", str(e)
    except ssh.BrokenOff as e:
        problem, detail = "broken off", str(e)
    except (ValueError, RecursionError) as e:
        problem, detail = "wrong answer", str(e)
    return Answer(remote, [], "", problem, detail)


def _together(f: Callable[[Remote], T], remotes: list[Remote]) -> list[T]:
    if not remotes:
        return []
    with ThreadPoolExecutor(len(remotes)) as pool:
        return list(pool.map(f, remotes))


def ask_all(remotes: dict[str, Remote]) -> list[Answer]:
    """All at the same time. One that gives no answer keeps the last one, and nothing else happens because of it."""
    answers = _together(_ask, list(remotes.values()))
    _remember([a for a in answers if not a.problem])
    before = cached()
    for a in answers:
        if a.problem:
            a.seen, a.rows = before.get(a.remote.name, ("", []))
    return answers


def versions(remotes: dict[str, Remote]) -> list[tuple[str, str]]:
    """For each, whether it is reached ("yes" or why not) and its cl9's version."""
    def one(remote: Remote) -> tuple[str, str]:
        try:
            said = ssh.version(remote.ssh, cl9=remote.cl9)
        except ssh.NotReached:
            return "not reached", "-"
        except ssh.NoCl9:
            return "no cl9", "-"
        found = re.fullmatch(r"cl9, version (\S+)", said)
        return "yes", found[1] if found else "?"  # a key that only allows `list --json` answers that
    return _together(one, list(remotes.values()))


# ---- which project ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Found:
    remote: Remote | None  # None: here
    uuid: str
    name: str
    path: str


def _local() -> list[Found]:
    return [Found(None, e.uuid, m.name if m else "", e.path) for e, m in projects.registered()]


def _there(remotes: dict[str, Remote], known: dict[str, list[dict]]) -> list[Found]:
    return [Found(remote, row["uuid"], row["project"], row["path"]) for name, remote in remotes.items() for row in known.get(name, [])]


def find(which: str, local: bool) -> Found:
    """The one project that `which` means (ADR 0026), here or on a remote; with `local`, here only. The remotes are asked only
    when neither the index nor what they last answered has one. LookupError says why there is none: it never picks one."""
    remotes = {} if local else load()
    all_ = _local() + _there(remotes, {name: rows for name, (_, rows) in cached().items()})
    fits = projects.fitting(which, [(f.uuid, f.name) for f in all_])
    missed = ""
    if not fits and remotes:
        answers = ask_all(remotes)
        all_ = _local() + _there(remotes, {a.remote.name: a.rows for a in answers})
        fits = projects.fitting(which, [(f.uuid, f.name) for f in all_])
        missed = ", ".join(f"{a.remote.name} ({a.problem})" for a in answers if a.problem)
    uuids = {all_[n].uuid.casefold() for n in fits}
    found = [f for f in all_ if f.uuid.casefold() in uuids]  # also where a fitting project's uuid is once more
    if len(found) == 1:
        return found[0]
    if found:
        handles = [(f.uuid, f.name) for f in all_]
        where = "".join(f"\n  {projects.shorten(f.uuid, handles)}  {f.remote.name if f.remote else LOCAL}  "
                        f"{f.name or '(manifest missing)'}  {f.path}" for f in found)
        why = "one uuid is on several machines" if len(uuids) == 1 else "say which by its uuid"
        raise LookupError(f"{which!r} fits several projects, {why}:{where}")
    if local:
        raise LookupError(f"{projects.unfit(which)}; none on this machine fits, nothing ran")
    raise LookupError(projects.unfit(which) + (f"; no answer from {missed}" if missed else "") + "; nothing ran")


def run(remote: Remote, args: list[str]) -> int:
    """Run `cl9 ARGS` on a remote in the user's terminal; its exit code."""
    try:
        return ssh.attach(remote.ssh, args, cl9=remote.cl9)
    except ssh.NotReached as e:
        raise click.ClickException(f"{remote.name}: not reached, nothing ran: {e}") from None
    except ssh.NoCl9 as e:
        raise click.ClickException(f"{remote.name}: no cl9 there, nothing ran: {e}") from None
    except ssh.BrokenOff as e:
        raise click.ClickException(f"{remote.name}: {e}; it is not known whether the command was carried out") from None
