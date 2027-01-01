"""Commands about one project, each a function `f(project, ...)` defined once and registered twice (ADR 0005 §4, 0016): under
`cl9` for the project here, and under `cl9 broadcast` for each selected one, one at a time. Selected projects on other nodes are
run by their own cl9, as `cl9 -p` does it (ADR 0025 §10)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

import click

from . import index, projects, registry
from .location import Location
from .manifest import (
    MANIFEST,
    STANDARD,
    Manifest,
    ManifestError,
    find_root,
    manifest_file,
)
from .migration import in_migration
from .project import Project


class Words(click.Group):
    """A group that keeps the command's words as typed: to say what is going to run, or which command `-p` is for."""

    def resolve_command(self, ctx: click.Context, args: list[str]) -> tuple[str | None, click.Command | None, list[str]]:
        ctx.params["words"] = [*args]
        return super().resolve_command(ctx, args)


class Broadcast(Words):
    pass


class OneProject(click.Command):
    """A command about one project: what `cl9 -p PROJECT` can run."""


class Unrepeated(click.Command):
    """A command with a secret among its words: what is wrong with them is said without repeating any."""

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        try:
            return super().parse_args(ctx, args)
        except click.UsageError:
            raise click.UsageError(f"`{self.name}` takes NAME or NAME=VALUE and nothing more: a value with spaces has to be in quotes",
                                   ctx) from None


class OneSecret(Unrepeated, OneProject):
    pass


CHOSEN = "cl9.project"  # in click's `meta`: uuid and folder of the project that `-p` chose on this machine
ONCE = "cl9.once"  # there too: arguments made on the node that broadcasts, the same for all projects
LOCAL_ONLY = "cl9.local"  # there too: `cl9 --local`
DEEPEST = 100  # how deep an answer may be nested


@click.group(cls=Broadcast)
@click.option("-p", "--projects", "which", multiple=True, metavar="PROJECTS",
              help="Only these, comma-separated: each by its name or the beginning of its uuid")
@click.option("-l", "--label", "selectors", multiple=True, metavar="KEY=VALUE",
              help="Only those with this value of `type`, `status`, a label of their own or `node`; several have to match all")
@click.option("--local", is_flag=True, help="This node only: no other one is asked")
@click.option("--yes", is_flag=True, help="Do not ask before running a changing command")
@click.option("--keep-going", is_flag=True, help="Continue after a failure (changing commands)")
@click.option("--json", "as_json", is_flag=True, help="Print one JSON array of the commands' JSON output")
def broadcast(**_: object) -> None:
    """Run `cl9 CMD [ARGS]` in every selected project, also on other nodes. Options come first, then the default is all
    projects of the registry."""


def here(path: Path | None = None) -> Project:
    """The project that `-p` chose, else the one this folder, or `path`, is in. The one place where a project is picked, so here
    it is said that it is in migration."""
    project = _picked(path)
    if line := in_migration(project.path):
        click.echo(f"{project.spec.name}: {line}", err=True)
    return project


def _picked(path: Path | None) -> Project:
    ctx = click.get_current_context(silent=True)
    if path is None and ctx is not None and CHOSEN in ctx.meta:
        return _chosen(*ctx.meta[CHOSEN])
    root = find_root(path or Path.cwd())
    if root is None:
        raise click.ClickException(f"not in a cl9 project (no {MANIFEST} above here)")
    try:
        project = Project.load(root)
    except ManifestError as e:
        raise click.ClickException(str(e)) from None
    if path is None:
        _say_unregistered(project)
    return project


def _say_unregistered(project: Project) -> None:
    """Only `init` and `import` register (ADR 0031 §7): a command in a folder that is not says so, and goes on."""
    if project.isolation.inside():
        return  # the index is the operator's
    try:
        state, _ = projects.identity_state(project, index.load())
    except index.IndexCorrupt:
        return  # whatever needs the index says so
    if state != "ok":
        click.echo(f"{project.spec.name}: {projects.NOT_REGISTERED}", err=True)


def _chosen(uuid: str, path: Path) -> Project:
    """The project registered at `path`, and no other: not one that has taken its place, nor one around it."""
    if not manifest_file(path):
        raise click.ClickException(f"{path} has no {MANIFEST}: the project has moved or is gone; nothing ran")
    project = _picked(path)  # with a path: `-p` chose it, from the registry or from another machine's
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
    # for a command with an argument NAME[=VALUE] whose value is a secret: how to ask for the value of NAME
    secret: Callable[[str], str] | None = None
    reads: bool = False  # it reads stdin when no -f says otherwise
    passes_yes: bool = False  # its --yes answers what broadcast's --yes answers too
    here_only: Callable[[], dict] = dict  # more arguments of the one-project command; broadcast has none

    def here(self, path: Path | None = None, **values: object) -> None:
        ctx = click.get_current_context()
        project = here(path)
        if self.secret:
            values = self.read(apart(values))
        ctx.exit(self.f(project, **values, **{**self.once(), **self.here_only(), **ctx.meta.get(ONCE, {})}) or 0)

    def read(self, values: dict[str, object]) -> dict[str, object]:
        """With the secret value, asked for unless the words gave it."""
        assert self.secret is not None
        if values["value"] is None:
            values = {**values, "value": self.secret(str(values["name"]))}
        if not values["value"]:
            raise click.ClickException("empty value, nothing stored")
        return values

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


def apart(values: dict[str, object]) -> dict[str, object]:
    """NAME=VALUE, split at the first `=`; without one the value is None, to be asked for."""
    name, sep, value = str(values["name"]).partition("=")
    return {**values, "name": name, "value": value if sep else None}


def command(groups: tuple[click.Group, click.Group], *names: str, changes: bool | str, old_standard: bool = False,
            once: Callable[[], dict[str, str]] = dict, secret: Callable[[str], str] | None = None, reads: bool = False,
            passes_yes: bool = False, here_only: Callable[[], dict] = dict,
            **settings: bool) -> Callable[[Callable[..., int | None]], Callable[..., int | None]]:
    """Register a function under both groups, by its click options and docstring. `names`: the name and its aliases."""
    def register(f: Callable[..., int | None]) -> Callable[..., int | None]:
        params, c = [*reversed(getattr(f, "__click_params__", []))], Command(names[0], f, changes, old_standard, once, secret, reads, passes_yes, here_only)
        one, many = (OneSecret, Unrepeated) if secret else (OneProject, click.Command)
        for group, run in zip(groups, (c.here, c.everywhere), strict=True):
            for name in names:
                kind = one if group is groups[0] else many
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
    state: str = "pending"  # ok | failed | skipped | not run | left out
    exit: int | None = None
    output: str = ""
    node: str = ""
    at: Location | None = None  # None: on this node
    labels: dict | None = None  # None: not known
    standard: int = 0
    problem: str = ""  # why it is left out


def select(uuids: list[str], label: tuple[str, str] | None) -> list[Target]:
    """The projects of the index, or those of them with these uuids, and with this label. Not one that is active at two locations:
    cl9 does not choose."""
    reg, twice = projects.registered(), projects.doubled(index.load())
    want = {u.casefold() for u in uuids}
    out = []
    for e, m in reg:
        if e.uuid in twice or uuids and e.uuid.casefold() not in want:
            continue
        if label and (m is None or m.selector_labels().get(label[0]) != label[1]):
            continue
        out.append(Target(e.uuid, projects.short(e.uuid, reg), m.name if m else "(manifest missing)", e.path, m))
    return out


def gather(uuids: list[str], wanted: list[tuple[str, str]], local: bool, changing: bool = False) -> list[Target]:
    """The projects of the registry, on all nodes or with `local` on this one, with these uuids (none: all) and all these
    attributes, by name. Each node is asked for the attributes of its projects, unless `uuids` or `node` rules it out. A
    project whose attributes cannot be had is in the list, with the reason; so is, for a `changing` command, one here that is
    gone."""
    entries, manifests = registry.entries(local), {e.path: m for e, m in projects.registered()}
    handles, places = [(uuid, name) for uuid, name, _, _ in entries], {}
    for uuid, _, at, path in entries:
        places.setdefault(uuid.casefold(), []).append(str(at or path))
    want, found = {u.casefold() for u in uuids}, {}
    for uuid, name, at, path in entries:
        node, key = registry.node(at), uuid.casefold()
        if uuids and key not in want or any(k == "node" and v.casefold() != node.casefold() for k, v in wanted):
            continue
        t = Target(uuid, projects.shorten(uuid, handles), name or registry.MISSING, path, None if at else manifests.get(path), node=node, at=at)
        if not at:
            if t.manifest and t.manifest.uuid.casefold() not in ("", key):  # another project lies there now
                t.name, t.problem = registry.name_of(uuid) or registry.MISSING, registry.OTHER
            elif t.manifest:
                t.labels, t.standard = t.manifest.selector_labels(), t.manifest.standard
            elif changing:
                t.problem = "manifest missing"
            else:
                t.labels = {}
        if len(places[key]) > 1:  # it never picks one (ADR 0025 §3)
            t.problem = "its uuid is in several places: " + ", ".join(places[key])
        found.setdefault(key, t)  # once, also when it is in several places
    there = [t for t in found.values() if t.at and not t.problem]
    for t, (problem, row) in zip(there, registry.reach([(t.uuid, t.at) for t in there if t.at]), strict=True):
        if problem:
            t.problem = problem
        else:
            t.name, t.labels, t.standard = row["project"], row["labels"], row["standard"]
    matches = lambda t: t.labels is None or all(k == "node" or t.labels.get(k) == v for k, v in wanted)
    return sorted(filter(matches, found.values()), key=lambda t: ("" if t.name == registry.MISSING else t.name.casefold(), t.uuid))


def named(which: tuple[str, ...], local: bool = False) -> list[str]:
    """The uuids of the projects that `-p` names, as `cl9 -p` finds one. An error when one of them does not say which project
    is meant."""
    out = []
    for word in (w for value in which for w in value.split(",")):
        try:
            out.append(registry.find(word.strip(), local, among_stopped=False).uuid)
        except LookupError as e:
            raise click.ClickException(str(e.args[0])) from None
    return out


def parse_to(to: str) -> tuple[list[str], tuple[str, str] | None]:
    """Who an entry of the schedule means, as `select` takes it: `all`, whole uuids separated by commas, or a label
    `key=value`. No names: an agent can change its project's name (ADR 0026). ValueError."""
    if to == "all":
        return [], None
    parts = [p.strip() for p in to.split(",")]
    if all(projects.UUID.fullmatch(p) for p in parts):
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
def streams(out: TextIO | io.TextIOBase, err: TextIO | io.TextIOBase, feed: bytes | None = None) -> Iterator[None]:
    """Print there, and read `feed`, or nothing."""
    stdin = sys.stdin
    with open(os.devnull) if feed is None else io.TextIOWrapper(io.BytesIO(feed), encoding="utf-8") as sys.stdin, \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            yield
        finally:
            sys.stdin = stdin


def run_one(c: Command, t: Target, values: dict[str, object], as_json: bool, there: list[str], once: dict[str, str],
            feed: bytes | None) -> None:
    """In this process for a project here; on another node its cl9 runs the words `there`, as for `cl9 -p`. `feed`: what each
    project gets as its stdin."""
    buffer, lines = io.StringIO(), Prefixed(sys.stdout, f"{t.short} {t.name}| ")
    with streams(buffer, sys.stderr, feed) if as_json else streams(lines, lines, feed):
        try:
            if t.at:
                stdin = os.fsencode(str(values["value"])) if c.secret else feed or b""
                t.exit = registry.run(registry.Place(t.uuid, t.name, t.path, t.at), there, stdin, once)
            else:
                assert t.manifest is not None  # else it was skipped
                if feed is not None and hasattr(values.get("file"), "read"):  # opened once: each gets its own copy
                    values = {**values, "file": sys.stdin}
                t.exit = c.f(Project(Path(t.path), t.manifest), **values) or 0
        except click.ClickException as e:
            click.echo(f"Error: {e.format_message()}", err=True)
            t.exit = e.exit_code
        except Exception as e:  # noqa: BLE001 - this project's failure, not the end of the broadcast
            click.echo(f"Error: {type(e).__name__}: {e}", err=True)
            t.exit = 1
        lines.finish()
    t.state, t.output = "ok" if t.exit == 0 else "failed", buffer.getvalue()


def _name_length(words: list[str]) -> int:
    """How many of the words name the command: 2 for `secrets set`."""
    cmd, n = broadcast, 0
    while isinstance(cmd, click.Group) and n < len(words) and words[n] in cmd.commands:
        cmd, n = cmd.commands[words[n]], n + 1
    return n


def _file_named(value: object) -> bool:
    """Whether -f names a file, not stdin."""
    return value is not None and str(value if isinstance(value, Path) else getattr(value, "name", value)) not in ("-", "<stdin>")


def _feed(c: Command, given: object) -> bytes | None:
    """What all projects read: stdin, where the command takes it, or the file that click opened for -f. Read once."""
    if given is None and not c.reads or isinstance(given, Path) and _file_named(given):
        return None  # no stdin, or a path that each project reads by itself
    try:
        return given.read().encode() if _file_named(given) else sys.stdin.buffer.read()  # type: ignore[attr-defined]
    except (OSError, UnicodeDecodeError) as e:
        raise click.ClickException(str(e)) from None


def run_all(c: Command, values: dict[str, object], changing: bool, *, which: tuple[str, ...], words: list[str], selectors: tuple[str, ...],
            local: bool, yes: bool, keep_going: bool, as_json: bool) -> None:
    """Run a command in the selected projects, in the order of their names."""
    if as_json and "as_json" not in values:
        raise click.ClickException(f"`{c.name}` has no --json")
    wanted = [(k, v) for k, sep, v in (s.partition("=") for s in selectors) if sep]
    if len(wanted) != len(selectors):
        raise click.UsageError("-l expects key=value")
    if as_json and changing and not yes:
        raise click.ClickException("--json with a changing command requires --yes")
    n = _name_length(words)
    there, shown = [*words[:n], *(["--json"] if as_json else []), *words[n:]], words
    if c.passes_yes and yes:
        values, there = {**values, "yes": True}, [*there[:n], "--yes", *there[n:]]
    if c.secret:  # the value is in no words that are shown or sent
        values = apart(values)
        if values["value"] == "":
            raise click.ClickException("empty value, nothing stored")
        there, shown = [*words[:n], "--", str(values["name"])], [*words[:n], str(values["name"])]
    local = local or click.get_current_context().meta.get(LOCAL_ONLY, False)
    targets = gather(named(which, local) if which else [], wanted, local, changing)
    run, left = [t for t in targets if not t.problem], [t for t in targets if t.problem]
    say = lambda s="": click.echo(s, err=as_json)
    say(f"cl9 {shlex.join(shown)}  on {len(run)} projects:")
    once = c.once()
    values = {**values, **once, **({"as_json": True} if as_json else {})}
    for k, v in once.items():
        say(f"{k.replace('_', ' ')}: {v}")
    elsewhere = any(t.at for t in targets)  # then the node is said
    line = lambda t: f"  {t.short}  {t.name}" + (f"  ({t.node})" if elsewhere else "")
    for t in run:
        say(line(t))
    if left:
        say("left out:")
        for t in left:
            t.state = "left out"
            say(f"{line(t)}: {t.problem}")
        if changing and not keep_going:
            raise click.ClickException(f"{len(left)} project(s) left out: nothing ran; --keep-going runs the others")
    if any(t.at for t in run) and _file_named(values.get("file")):
        raise click.UsageError("-f names a file on this node, which the others cannot read: add --local, or select by -p or -l node=")
    if changing and not yes:
        if not sys.stdin.isatty():
            raise click.ClickException("changing command: confirm on a terminal or pass --yes; nothing ran")
        click.confirm("run?", abort=True)
    if c.secret and run:
        values = c.read(values)
    feed = _feed(c, values.get("file")) if run else None
    stopped = False
    for t in run:
        reason = "manifest missing" if not t.at and t.manifest is None else \
            "needs `cl9 doctor --fix`" if t.standard < STANDARD and not c.old_standard else ""
        if reason:
            t.state = "skipped"
            say(f"{t.short} {t.name}| skipped: {reason}")
        elif stopped:
            t.state = "not run"
        else:
            run_one(c, t, values, as_json, there, once, feed)
            stopped = t.state == "failed" and changing and not keep_going
    count = {s: sum(t.state == s for t in targets) for s in ("ok", "failed", "skipped", "not run")}
    if as_json:
        click.echo(json.dumps([{"uuid": t.uuid, "name": t.name, "path": t.path, "node": t.node, "exit": t.exit, "result": _parse(t.output),
                                **({"problem": t.problem} if t.problem else {})} for t in targets], indent=2))
    say("summary: " + ", ".join(f"{n} {s}" for s, n in count.items()) + (f", {len(left)} left out" if left else ""))
    if left:
        say("left out: " + ", ".join(f"{t.name} ({t.node})" for t in left))
    click.get_current_context().exit(1 if count["failed"] or left else 0)


def _parse(text: str):
    """The JSON a project answered; None when it is none, or nested deeper than any real answer: indented, its size grows with the
    square of the depth, and a few kilobytes would fill the memory."""
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None
    level = [value]
    for _ in range(DEEPEST):
        level = [x for v in level if isinstance(v, (list, dict)) for x in (v.values() if isinstance(v, dict) else v)]
        if not level:
            return value
    return None
