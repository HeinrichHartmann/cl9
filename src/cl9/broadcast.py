"""Commands about one project, each a function `f(project, ...)` defined once and registered twice (ADR 0005 §4, 0016): under
`cl9` for the project here, and under `cl9 broadcast` for each selected one, one at a time."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shlex
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

import click

from . import projects
from .manifest import MANIFEST, STANDARD, Manifest, ManifestError, find_root
from .migration import in_migration, moving_lines
from .project import Project

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)


class Words(click.Group):
    """A group that keeps the command's words as typed: to say what is going to run, or which command `-p` is for."""

    def resolve_command(self, ctx: click.Context, args: list[str]) -> tuple[str | None, click.Command | None, list[str]]:
        ctx.params["words"] = [*args]
        return super().resolve_command(ctx, args)


class Broadcast(Words):
    pass


class OneProject(click.Command):
    """A command about one project: what `cl9 -p PROJECT` can run."""


CHOSEN = "cl9.project"  # in click's `meta`: uuid and folder of the project that `-p` chose on this machine


@click.group(cls=Broadcast)
@click.option("-p", "--projects", "which", multiple=True, metavar="PROJECTS",
              help="Only these, comma-separated: each by its name or the beginning of its uuid")
@click.option("-l", "--label", "selector", metavar="KEY=VALUE", help="Select projects with this label value")
@click.option("--yes", is_flag=True, help="Do not ask before running a changing command")
@click.option("--keep-going", is_flag=True, help="Continue after a failure (changing commands)")
@click.option("--json", "as_json", is_flag=True, help="Print one JSON array of the commands' JSON output")
def broadcast(**_: object) -> None:
    """Run `cl9 CMD [ARGS]` in every selected project. Options come first, then the default is all projects."""


def here(path: Path | None = None) -> Project:
    """The project that `-p` chose, else the one this folder, or `path`, is in. The one place where a project is picked, so here
    it is said that it is in migration."""
    project = _picked(path)
    if line := in_migration(project.path) or moving_lines().get(project.spec.uuid):
        click.echo(f"{project.spec.name}: {line}", err=True)
    return project


def _picked(path: Path | None) -> Project:
    ctx = click.get_current_context(silent=True)
    if path is None and ctx is not None and CHOSEN in ctx.meta:
        return _chosen(*ctx.meta[CHOSEN])
    root = find_root(path or Path.cwd())
    if root is None:
        raise click.ClickException("not in a cl9 project (no .cl9/project.toml above here)")
    try:
        return Project.load(root)
    except ManifestError as e:
        raise click.ClickException(str(e)) from None


def _chosen(uuid: str, path: Path) -> Project:
    """The project registered at `path`, and no other: not one that has taken its place, nor one around it."""
    if not (path / MANIFEST).is_file():
        raise click.ClickException(f"{path} has no {MANIFEST}: the project has moved or is gone; nothing ran")
    project = _picked(path)
    if project.spec.uuid not in ("", uuid):
        raise click.ClickException(f"{path} has another project by now; nothing ran")
    return project


@dataclass
class Command:
    """What both need to know about a command."""
    name: str
    f: Callable[..., int | None]  # returns the exit code, or raises ClickException
    changes: bool | str  # does it change anything? The name of an option: only with that one
    old_standard: bool  # it also runs on a project of an older standard
    once: Callable[[], dict[str, str]]  # more arguments, made once for all projects

    def here(self, path: Path | None = None, **values: object) -> None:
        click.get_current_context().exit(self.f(here(path), **values, **self.once()) or 0)

    def everywhere(self, path: Path | None = None, **values: object) -> None:
        if path is not None:
            raise click.UsageError("PATH: broadcast runs in the selected projects")
        if values.get("to") is not None:
            raise click.UsageError("--to: broadcast already says which projects")
        ctx = click.get_current_context()
        while not isinstance(ctx.command, Broadcast):
            assert ctx.parent is not None  # registered under one
            ctx = ctx.parent
        changing = bool(values[self.changes]) if isinstance(self.changes, str) else self.changes
        run_all(self, values, changing, **ctx.params)


def command(groups: tuple[click.Group, click.Group], *names: str, changes: bool | str, old_standard: bool = False,
            once: Callable[[], dict[str, str]] = dict, **settings: bool) -> Callable[[Callable[..., int | None]], Callable[..., int | None]]:
    """Register a function under both groups, by its click options and docstring. `names`: the name and its aliases."""
    def register(f: Callable[..., int | None]) -> Callable[..., int | None]:
        params, c = [*reversed(getattr(f, "__click_params__", []))], Command(names[0], f, changes, old_standard, once)
        for group, run in zip(groups, (c.here, c.everywhere), strict=True):
            for name in names:
                kind = OneProject if group is groups[0] else click.Command
                group.add_command(kind(name, params=params, callback=run, help=f.__doc__, context_settings={**settings}))
        return f
    return register


def group(groups: tuple[click.Group, click.Group], name: str, help: str) -> tuple[click.Group, click.Group]:
    one, many = click.Group(name, help=help), click.Group(name, help=help)
    groups[0].add_command(one)
    groups[1].add_command(many)
    return one, many


@dataclass
class Target:
    uuid: str
    short: str
    name: str
    path: str
    manifest: Manifest | None
    state: str = "pending"  # ok | failed | skipped | not run
    exit: int | None = None
    output: str = ""


def select(uuids: list[str], label: tuple[str, str] | None) -> list[Target]:
    """The projects of the index, or those of them with these uuids, and with this label."""
    reg = projects.registered()
    want = {u.casefold() for u in uuids}
    out = []
    for e, m in reg:
        if uuids and e.uuid.casefold() not in want:
            continue
        if label and (m is None or m.selector_labels().get(label[0]) != label[1]):
            continue
        out.append(Target(e.uuid, projects.short(e.uuid, reg), m.name if m else "(manifest missing)", e.path, m))
    return out


def named(which: tuple[str, ...]) -> list[str]:
    """The uuids of the projects that `-p` names. An error when one of them does not say which project is meant."""
    reg, out = projects.registered(), []
    for word in (w for value in which for w in value.split(",")):
        try:
            out.append(projects.resolve(word.strip(), reg).uuid)
        except LookupError as e:
            raise click.ClickException(str(e.args[0])) from None
    return out


def parse_to(to: str) -> tuple[list[str], tuple[str, str] | None]:
    """Who an entry of the schedule means, as `select` takes it: `all`, whole uuids separated by commas, or a label
    `key=value`. No names: an agent can change its project's name (ADR 0026). ValueError."""
    if to == "all":
        return [], None
    parts = [p.strip() for p in to.split(",")]
    if all(UUID.fullmatch(p) for p in parts):
        return [p.lower() for p in parts], None
    key, _, value = to.partition("=")
    if key and value:
        return [], (key, value)
    raise ValueError(f"`to` is {to!r}: expected `key=value`, `all` or whole uuids, comma-separated (`cl9 list --json`)")


class Prefixed(io.TextIOBase):
    """Passes on what is written, with a prefix before each line, as soon as the line is complete."""

    def __init__(self, out: TextIO, prefix: str):
        self.out, self.prefix, self.rest = out, prefix, ""

    def write(self, s: str) -> int:
        *lines, self.rest = (self.rest + s).split("\n")
        self.out.write("".join(f"{self.prefix}{ln}\n" for ln in lines))
        self.out.flush()
        return len(s)

    def finish(self) -> None:
        if self.rest:
            self.write("\n")


@contextlib.contextmanager
def streams(out: TextIO | io.TextIOBase, err: TextIO | io.TextIOBase) -> Iterator[None]:
    """Print there, and read nothing."""
    stdin = sys.stdin
    with open(os.devnull) as sys.stdin, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            yield
        finally:
            sys.stdin = stdin


def run_one(c: Command, t: Target, values: dict[str, object], as_json: bool) -> None:
    assert t.manifest is not None  # else it was skipped
    buffer, lines = io.StringIO(), Prefixed(sys.stdout, f"{t.short} {t.name}| ")
    with streams(buffer, sys.stderr) if as_json else streams(lines, lines):
        try:
            t.exit = c.f(Project(Path(t.path), t.manifest), **values) or 0
        except click.ClickException as e:
            click.echo(f"Error: {e.format_message()}", err=True)
            t.exit = e.exit_code
        except Exception as e:  # noqa: BLE001 - this project's failure, not the end of the broadcast
            click.echo(f"Error: {type(e).__name__}: {e}", err=True)
            t.exit = 1
        lines.finish()
    t.state, t.output = "ok" if t.exit == 0 else "failed", buffer.getvalue()


def run_all(c: Command, values: dict[str, object], changing: bool, *, which: tuple[str, ...], words: list[str], selector: str | None, yes: bool,
            keep_going: bool, as_json: bool) -> None:
    """Run a command in the selected projects, in the order of their names."""
    if as_json and "as_json" not in values:
        raise click.ClickException(f"`{c.name}` has no --json")
    key, sep, value = (selector or "").partition("=")
    if selector is not None and not sep:
        raise click.UsageError("-l expects key=value")
    if as_json and changing and not yes:
        raise click.ClickException("--json with a changing command requires --yes")
    targets = select(named(which), (key, value) if selector else None)
    say = lambda s="": click.echo(s, err=as_json)
    say(f"cl9 {shlex.join(words)}  on {len(targets)} projects:")
    more = c.once()
    values = {**values, **more, **({"as_json": True} if as_json else {})}
    for k, v in more.items():
        say(f"{k.replace('_', ' ')}: {v}")
    for t in targets:
        say(f"  {t.short}  {t.name}")
    if changing and not yes:
        if not sys.stdin.isatty():
            raise click.ClickException("changing command: confirm on a terminal or pass --yes; nothing ran")
        click.confirm("run?", abort=True)
    stopped = False
    for t in targets:
        reason = "manifest missing" if t.manifest is None else \
            "needs `cl9 doctor --fix`" if t.manifest.standard < STANDARD and not c.old_standard else ""
        if reason:
            t.state = "skipped"
            say(f"{t.short} {t.name}| skipped: {reason}")
        elif stopped:
            t.state = "not run"
        else:
            run_one(c, t, values, as_json)
            stopped = t.state == "failed" and changing and not keep_going
    count = {s: sum(t.state == s for t in targets) for s in ("ok", "failed", "skipped", "not run")}
    if as_json:
        click.echo(json.dumps([{"uuid": t.uuid, "name": t.name, "path": t.path, "exit": t.exit, "result": _parse(t.output)}
                               for t in targets], indent=2))
    say("summary: " + ", ".join(f"{n} {s}" for s, n in count.items()))
    click.get_current_context().exit(1 if count["failed"] else 0)


def _parse(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return None
