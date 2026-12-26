"""`cl9 broadcast`: run one cl9 command in each selected project, one at a time (ADR 0005 §4)."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import click

from . import env, msgs, projects
from .manifest import STANDARD, Manifest

# command words -> flags that make it change something; commands not listed are changing
READ_ONLY = {("info",): set(), ("doctor",): {"--fix"}, ("msg", "ls"): set(), ("msg", "show"): set(),
             ("task", "list"): set(), ("wiki", "list"): set(), ("presentation", "list"): set()}
JSON = {("info",), ("doctor",), ("msg", "ls"), ("msg", "show"), ("task", "list"), ("wiki", "list"), ("presentation", "list")}  # commands with --json


def table_key(words: list[str]) -> tuple[str, ...]:
    """The table key: the first two words when that pair is listed, else the first word."""
    return tuple(words[:2]) if tuple(words[:2]) in READ_ONLY else tuple(words[:1])


def read_only(words: list[str]) -> bool:
    k = table_key(words)
    return k in READ_ONLY and not READ_ONLY[k] & set(words[len(k):])


@dataclass
class Target:
    id: int
    name: str
    path: str
    manifest: Manifest | None
    state: str = "pending"  # ok | failed | skipped | not run
    exit: int | None = None
    output: str = ""

    def skip_reason(self, cmd: str) -> str:
        if self.manifest is None:
            return "manifest missing"
        if cmd == "doctor":  # the upgrader: runs on every standard
            return ""
        return "needs `cl9 doctor --fix`" if self.manifest.standard < STANDARD else ""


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


def run_one(argv: list[str], root: str, merge: bool, extra_env: dict[str, str]) -> subprocess.Popen[str]:
    """The child cl9: project as cwd, stdin /dev/null; stderr merged into stdout unless `merge` is false."""
    return subprocess.Popen(argv, cwd=root, env={**os.environ, **extra_env}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT if merge else None, text=True)


@click.command(context_settings={"ignore_unknown_options": True, "allow_interspersed_args": False,
                                 "help_option_names": ["-h", "--help"]})
@click.option("-l", "--label", "selector", metavar="KEY=VALUE", help="Select projects with this label value")
@click.option("--yes", is_flag=True, help="Do not ask before running a changing command")
@click.option("--keep-going", is_flag=True, help="Continue after a failure (changing commands)")
@click.option("--json", "as_json", is_flag=True, help="Print one JSON array of the commands' JSON output")
@click.argument("words", nargs=-1, type=click.UNPROCESSED)
def broadcast(selector: str | None, yes: bool, keep_going: bool, as_json: bool, words: tuple[str, ...]) -> None:
    """Run `cl9 CMD [ARGS]` in every selected project. Options come first, then [IDS] (comma-separated, default all)."""
    rest = list(words)
    ids = [int(i) for i in rest.pop(0).split(",")] if rest and re.fullmatch(r"\d+(,\d+)*", rest[0]) else []
    if not rest:
        raise click.UsageError("no command given")
    cmd, args = rest[0], rest[1:]
    if cmd == "broadcast":
        raise click.ClickException("broadcast cannot run broadcast")
    if as_json and table_key(rest) not in JSON:
        raise click.ClickException(f"`{cmd}` has no --json")
    label = None
    if selector:
        key, sep, value = selector.partition("=")
        if not sep:
            raise click.UsageError("-l expects key=value")
        label = (key, value)
    ro = read_only(rest)
    if as_json and not ro and not yes:
        raise click.ClickException("--json with a changing command requires --yes")
    targets = select(ids, label)
    say = lambda s="": click.echo(s, err=as_json)
    child_env = {"CL9_MSG_ID": msgs.new_id()} if cmd == "send" else {}  # one id for all targets
    say(f"cl9 {shlex.join([cmd, *args])}  on {len(targets)} projects:")
    if child_env:
        say(f"msg id: {child_env['CL9_MSG_ID']}")
    for t in targets:
        say(f"  {t.id:<4} {t.name}")
    if not ro and not yes:
        if not sys.stdin.isatty():
            raise click.ClickException("changing command: confirm on a terminal or pass --yes; nothing ran")
        click.confirm("run?", abort=True)
    stopped = False
    for t in targets:
        if reason := t.skip_reason(cmd):
            t.state = "skipped"
            say(f"{t.id} {t.name}| skipped: {reason}")
        elif stopped:
            t.state = "not run"
        else:
            argv = env.project_argv(Path(t.path), [*env.cl9_bin(), cmd, *args, *(['--json'] if as_json else [])])
            proc = run_one(argv, t.path, not as_json, child_env)
            lines = []
            assert proc.stdout is not None  # stdout=PIPE
            for line in proc.stdout:
                lines.append(line)
                if not as_json:
                    click.echo(f"{t.id} {t.name}| {line}", nl=False)
            t.exit, t.output = proc.wait(), "".join(lines)
            t.state = "ok" if t.exit == 0 else "failed"
            stopped = t.state == "failed" and not ro and not keep_going
    count = {s: sum(t.state == s for t in targets) for s in ("ok", "failed", "skipped", "not run")}
    if as_json:
        click.echo(json.dumps([{"id": t.id, "name": t.name, "path": t.path, "exit": t.exit, "result": _parse(t.output)}
                               for t in targets], indent=2))
    say("summary: " + ", ".join(f"{n} {s}" for s, n in count.items()))
    sys.exit(1 if count["failed"] else 0)


def _parse(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return None
