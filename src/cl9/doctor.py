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


def agreed(project: Project) -> Project | None:
    """What the isolation has pending: show it, ask, do it. The project afterwards, which may be in another folder; None when the
    owner did not agree. PartError when it cannot be done. `--yes` is no answer to this question; being root can be."""
    lines = project.isolation.pending()
    if not lines:
        return project
    click.echo("this needs your OK:\n" + "\n".join(f"  {ln}" for ln in lines))
    if also := [d.text for d in project.diff("project", "agent") if d.severity != "info"]:
        click.echo("and `--fix` takes care of what it can of this, without asking:\n" + "\n".join(f"  {ln}" for ln in also))
    if not privileges.is_root() and not (sys.stdin.isatty() and click.confirm("do it?")):
        click.echo("not agreed to, nothing changed" + ("" if sys.stdin.isatty() else ": confirm on a terminal"))
        return None
    owner = project.path.stat().st_uid
    path = project.isolation.apply()
    if path == project.path and path.stat().st_uid == owner:
        return project
    os.chdir(path)  # the old folder may be gone
    new = Project.load(path)
    if old := new.state.session:
        click.echo(f"  the conversation {old} stays where it was; a new one begins with the next start")
        new.state.session = ""
        new.state.save(path)
    click.echo(f"the project is now in {path}")
    return new


def run(project: Project, verbose: bool, strict: bool, fix: bool, as_json: bool, yes: bool = False) -> int:
    if not as_json:
        click.echo(str(project.path))
    if fix:
        with contextlib.redirect_stdout(sys.stderr) if as_json else contextlib.nullcontext():
            if yes:
                if not project.spec.uuid and not fixed(project):  # the account carries the uuid
                    return 1
                try:
                    there = agreed(project)
                except (OSError, RuntimeError) as e:
                    click.echo(click.style(f"failed: {e}", fg="red"))
                    return 1
                if there is None:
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
