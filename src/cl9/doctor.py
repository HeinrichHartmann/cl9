"""`cl9 doctor`: what differs from the standard and the spec, and `--fix`."""

from __future__ import annotations

import contextlib
import json
import os
import sys
from dataclasses import asdict

import click

from . import privileges, skills
from .parts import Difference
from .project import Project

COLORS = {"error": "red", "warn": "yellow", "info": "cyan", "ok": "green"}  # the worst first
Found = dict[str, list[Difference]]  # by the part's name


def look(project: Project) -> Found:
    sev, msg = skills.status()
    return {**{name: project.diff(name) for name in ("project", *project.parts)},
            "skill": [] if sev == "ok" else [Difference(sev, f"{msg}: cl9 skill install")]}


def worst(found: Found) -> str:
    there = {d.severity for ds in found.values() for d in ds}
    return next((s for s in COLORS if s in there), "ok")


def show(found: Found, verbose: bool = False) -> None:
    lines = [(d.severity, name, d.text) for name, ds in found.items() for d in ds]
    if verbose:
        lines += [("ok", name, "") for name, ds in found.items() if not ds]
    for sev, name, text in sorted(lines, key=lambda ln: [*COLORS].index(ln[0])):
        click.echo(f"  {click.style(sev.ljust(5), fg=COLORS[sev])} {name:<13} {text}".rstrip())


def fixed(project: Project) -> bool:
    """Fix it; False when that failed, which is reported here. What was done before stays."""
    try:
        project.fix()
    except (OSError, RuntimeError) as e:
        click.echo(click.style(f"failed: {e}", fg="red"))
        return False
    return True


def approve(commands: list[str]) -> bool:
    """Show what is about to run as root, and ask: always, unless cl9 was started as root. `--yes` is no answer to this."""
    click.echo("as root:")
    for c in commands:
        click.echo(f"  {c}")
    if privileges.is_root():
        return True
    if not sys.stdin.isatty():
        click.echo("confirm on a terminal, or run `sudo cl9 doctor --fix --yes`")
        return False
    return click.confirm("run them with sudo?")


def settled(project: Project) -> Project | None:
    """The project where its isolation wants it; None when that failed, which is reported here."""
    try:
        owner = project.path.stat().st_uid
        path = project.isolation.settle(approve)
        if path.stat().st_uid == owner:  # nothing to do, or only a rule for sudo
            return project
        os.chdir(path)  # the old folder may be gone
        new = Project.load(path)
        if old := new.spec.main.session:
            click.echo(f"  the conversation {old} stays with your user; the project's own begins with the next start")
            new.spec.main.session, new.spec.main.resume = "", []
            new.save()
        click.echo(f"the project is now in {path}")
        return new
    except (OSError, RuntimeError) as e:
        click.echo(click.style(f"failed: {e}", fg="red"))
        return None


def run(project: Project, verbose: bool, strict: bool, fix: bool, as_json: bool, yes: bool = False) -> int:
    if not as_json:
        click.echo(str(project.path))
    if fix:
        with contextlib.redirect_stdout(sys.stderr) if as_json else contextlib.nullcontext():
            if yes:
                if not project.spec.uuid and not fixed(project):  # the account carries the uuid
                    return 1
                if (there := settled(project)) is None:
                    return 1
                project = there
            if not fixed(project):
                return 1
    found = look(project)
    result = worst(found)
    if as_json:
        click.echo(json.dumps({"result": result, "findings": [{"part": name, **asdict(d)} for name, ds in found.items() for d in ds]}, indent=2))
    else:
        show(found, verbose)
        click.echo(f"result: {click.style(result, fg=COLORS[result])}")
    return 1 if result == "error" or (strict and result == "warn") else 0
