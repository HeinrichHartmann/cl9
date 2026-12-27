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
from .manifest import STANDARD, Manifest, ManifestError, find_root
from .project import Project

IDS = re.compile(r"\d+(,\d+)*")


class Broadcast(click.Group):
    """A group that takes the projects' ids before the command."""

    def resolve_command(self, ctx: click.Context, args: list[str]) -> tuple[str | None, click.Command | None, list[str]]:
        ctx.params["ids"] = [int(i) for i in args.pop(0).split(",")] if IDS.fullmatch(args[0]) else []
        if not args:
            ctx.fail("no command given")
        ctx.params["words"] = [*args]
        return super().resolve_command(ctx, args)


@click.group(cls=Broadcast)
@click.option("-l", "--label", "selector", metavar="KEY=VALUE", help="Select projects with this label value")
@click.option("--yes", is_flag=True, help="Do not ask before running a changing command")
@click.option("--keep-going", is_flag=True, help="Continue after a failure (changing commands)")
@click.option("--json", "as_json", is_flag=True, help="Print one JSON array of the commands' JSON output")
def broadcast(**_: object) -> None:
    """Run `cl9 CMD [ARGS]` in every selected project. Options come first, then [IDS] (comma-separated, default all)."""


def here(path: Path | None = None) -> Project:
    """The project this folder is in."""
    root = find_root(path or Path.cwd())
    if root is None:
        raise click.ClickException("not in a cl9 project (no .cl9/project.toml above here)")
    try:
        return Project.load(root)
    except ManifestError as e:
        raise click.ClickException(str(e)) from None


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
        if values.get("to"):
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
                group.add_command(click.Command(name, params=params, callback=run, help=f.__doc__, context_settings={**settings}))
        return f
    return register


def group(groups: tuple[click.Group, click.Group], name: str, help: str) -> tuple[click.Group, click.Group]:
    one, many = click.Group(name, help=help), click.Group(name, help=help)
    groups[0].add_command(one)
    groups[1].add_command(many)
    return one, many


@dataclass
class Target:
    id: int
    name: str
    path: str
    manifest: Manifest | None
    state: str = "pending"  # ok | failed | skipped | not run
    exit: int | None = None
    output: str = ""


def select(ids: list[int], label: tuple[str, str] | None) -> list[Target]:
    reg = projects.registered()
    unknown = set(ids) - {e.id for e, _ in reg}
    if unknown:
        raise click.ClickException(f"unknown project id: {', '.join(map(str, sorted(unknown)))}")
    out = []
    for e, m in reg:
        if ids and e.id not in ids:
            continue
        if label and (m is None or m.selector_labels().get(label[0]) != label[1]):
            continue
        out.append(Target(e.id, m.name if m else "(manifest missing)", e.path, m))
    return out


def parse_to(to: str) -> tuple[list[int], tuple[str, str] | None]:
    """Who an entry of the schedule means, as `select` takes it: `all`, ids `1,4` or a label `key=value`. ValueError."""
    if to == "all":
        return [], None
    if IDS.fullmatch(to):
        return [int(i) for i in to.split(",")], None
    key, _, value = to.partition("=")
    if key and value:
        return [], (key, value)
    raise ValueError(f"`to` is {to!r}: expected `key=value`, ids like `1,4` or `all`")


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
    buffer, lines = io.StringIO(), Prefixed(sys.stdout, f"{t.id} {t.name}| ")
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


def run_all(c: Command, values: dict[str, object], changing: bool, *, ids: list[int], words: list[str], selector: str | None, yes: bool,
            keep_going: bool, as_json: bool) -> None:
    """Run a command in the selected projects, in the order of their ids."""
    if as_json and "as_json" not in values:
        raise click.ClickException(f"`{c.name}` has no --json")
    key, sep, value = (selector or "").partition("=")
    if selector and not sep:
        raise click.UsageError("-l expects key=value")
    if as_json and changing and not yes:
        raise click.ClickException("--json with a changing command requires --yes")
    targets = select(ids, (key, value) if selector else None)
    say = lambda s="": click.echo(s, err=as_json)
    say(f"cl9 {shlex.join(words)}  on {len(targets)} projects:")
    more = c.once()
    values = {**values, **more, **({"as_json": True} if as_json else {})}
    for k, v in more.items():
        say(f"{k.replace('_', ' ')}: {v}")
    for t in targets:
        say(f"  {t.id:<4} {t.name}")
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
            say(f"{t.id} {t.name}| skipped: {reason}")
        elif stopped:
            t.state = "not run"
        else:
            run_one(c, t, values, as_json)
            stopped = t.state == "failed" and changing and not keep_going
    count = {s: sum(t.state == s for t in targets) for s in ("ok", "failed", "skipped", "not run")}
    if as_json:
        click.echo(json.dumps([{"id": t.id, "name": t.name, "path": t.path, "exit": t.exit, "result": _parse(t.output)}
                               for t in targets], indent=2))
    say("summary: " + ", ".join(f"{n} {s}" for s, n in count.items()))
    click.get_current_context().exit(1 if count["failed"] else 0)


def _parse(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return None
