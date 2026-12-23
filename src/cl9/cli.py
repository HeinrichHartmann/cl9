"""cl9 command line: init, doctor (lint), ls."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import click

from . import __version__, doctor
from . import init as init_mod
from .manifest import HARNESSES, TYPES, Manifest, ManifestError, find_root

COLORS = {"error": "red", "warn": "yellow", "info": "cyan", "ok": "green"}
DEFAULT_ROOT = os.environ.get("CL9_ROOT", str(Path.home() / "Projects"))


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="cl9")
def main() -> None:
    """cl9: scaffold and lint projects to a common standard."""


@main.command()
@click.argument("path", default=".", type=click.Path(file_okay=False, path_type=Path))
@click.option("-n", "--name", help="Project name (default: folder name)")
@click.option("-t", "--type", "ptype", type=click.Choice(TYPES), required=True, help="Project type")
@click.option("--parent", default="", help="Advisory parent project")
@click.option("--harness", type=click.Choice(HARNESSES), default="claude", show_default=True)
@click.option("--dry-run", is_flag=True, help="Show what would change")
@click.option("--force", is_flag=True, help="Overwrite existing standard files")
def init(path: Path, name: str | None, ptype: str, parent: str, harness: str, dry_run: bool, force: bool) -> None:
    """Scaffold PATH to the project standard (never overwrites without --force)."""
    path.mkdir(parents=True, exist_ok=True)
    acts = init_mod.plan_and_apply(path, name=name or path.resolve().name, type=ptype, parent=parent,
                                   harness=harness, force=force, dry_run=dry_run)
    for a in acts:
        color = {"skip": "white", "overwrite": "yellow"}.get(a.verb, "green")
        click.echo(f"  {click.style(a.verb.ljust(9), fg=color)} {a.path}" + (f"  ({a.note})" if a.note else ""))
    if dry_run:
        click.echo("dry run: nothing written")
    else:
        click.echo("next: `cl9 doctor`" + ("" if (path / ".beads").is_dir() else ", `bd init --non-interactive`"))


def _print_findings(findings: list[doctor.Finding], verbose: bool) -> None:
    for f in sorted(findings, key=lambda f: doctor.RANK[f.severity]):
        if f.severity == "ok" and not verbose:
            continue
        line = f"  {click.style(f.severity.ljust(5), fg=COLORS[f.severity])} {f.check:<9} {f.message}"
        click.echo(line + (click.style(f"  → {f.fix}", dim=True) if f.fix else ""))


@main.command("doctor")
@click.argument("path", default=".", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-v", "--verbose", is_flag=True, help="Also show passing checks")
@click.option("--strict", is_flag=True, help="Fail on warnings too")
def doctor_cmd(path: Path, verbose: bool, strict: bool) -> None:
    """Check a project against the standard. Exit 1 on errors (or warnings with --strict)."""
    root = find_root(path) or path.resolve()
    findings = doctor.run(root)
    click.echo(f"{root}")
    _print_findings(findings, verbose)
    w = doctor.worst(findings)
    click.echo(f"result: {click.style(w, fg=COLORS[w])}")
    sys.exit(1 if w == "error" or (strict and w == "warn") else 0)


main.add_command(doctor_cmd, "lint")


@main.command("ls")
@click.argument("root", default=DEFAULT_ROOT, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("-a", "--all", "show_all", is_flag=True, help="Include folders that are not cl9 projects yet")
@click.option("--check", is_flag=True, help="Run doctor on each and show error/warn counts")
def ls(root: Path, show_all: bool, check: bool) -> None:
    """List projects under ROOT (default $CL9_ROOT or ~/Projects)."""
    rows = []
    for d in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        try:
            m = Manifest.load(d)
            name, ptype, parent = m.name, m.type, m.parent
        except ManifestError:
            if not show_all:
                continue
            name, ptype, parent = d.name, "-", ""
        stat = ""
        if check:
            fs = doctor.run(d)
            e = sum(f.severity == "error" for f in fs)
            w = sum(f.severity == "warn" for f in fs)
            stat = click.style(f"{e}E {w}W", fg="red" if e else ("yellow" if w else "green"))
        rows.append((name, ptype, parent, stat, d.name))
    for name, ptype, parent, stat, folder in rows:
        click.echo(f"{name:<24} {ptype:<12} {parent:<14} {stat:<8} {folder if folder != name else ''}")
