"""`cl9 doctor`: what differs from the standard and the spec, and `--fix`."""

from __future__ import annotations

import contextlib
import json
import sys
from dataclasses import asdict

import click

from . import skills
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


def run(project: Project, verbose: bool, strict: bool, fix: bool, as_json: bool) -> int:
    if not as_json:
        click.echo(str(project.path))
    if fix:
        with contextlib.redirect_stdout(sys.stderr) if as_json else contextlib.nullcontext():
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
