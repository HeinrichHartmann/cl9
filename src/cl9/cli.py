"""cl9 command line: init, doctor (lint), ls."""

from __future__ import annotations

import sys
from pathlib import Path

import click

from . import __version__, doctor, migrations, projects, skills, steps
from . import init as init_mod
from .actions import Action, execute
from .manifest import (
    HARNESSES,
    SCREEN_MANAGERS,
    STANDARD,
    TASK_PROVIDERS,
    TYPES,
    Manifest,
    ManifestError,
    find_root,
)

COLORS = {"error": "red", "warn": "yellow", "info": "cyan", "ok": "green"}


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="cl9")
def main() -> None:
    """cl9: scaffold and lint projects to a common standard."""


def _print_plan(acts: list[Action]) -> None:
    for a in acts:
        color = {"skip": "white", "run": "magenta", "git-config": "yellow", "move": "yellow",
                 "rewrite": "yellow", "append": "cyan"}.get(a.kind, "green")
        risk = click.style(f"  [{a.risk}]", dim=True) if a.risk and a.kind not in ("create", "link") else ""
        click.echo(f"  {click.style(a.kind.ljust(10), fg=color)} {a.path}" + (f"  ({a.note})" if a.note else "") + risk)


def _apply(root: Path, acts: list[Action]) -> None:
    try:
        bdir = execute(root, acts)
    except (OSError, RuntimeError) as e:  # report and stop; earlier actions stay applied, backups kept
        click.echo(click.style(f"failed: {e}", fg="red"))
        sys.exit(1)
    if bdir:
        click.echo(f"backups: {bdir}")


@main.command()
@click.argument("path", default=".", type=click.Path(file_okay=False, path_type=Path))
@click.option("-n", "--name", help="Project name (default: folder name)")
@click.option("-t", "--type", "ptype", type=click.Choice(TYPES), required=True, help="Project type")
@click.option("--parent", default="", help="Advisory parent project")
@click.option("--harness", type=click.Choice(HARNESSES), default="claude", show_default=True)
@click.option("--session", default="", help="Main session id (resume command is derived)")
@click.option("--resume-args", default="", help="Extra args for the resume command, e.g. '--model Sonnet'")
@click.option("--tasks-provider", type=click.Choice(TASK_PROVIDERS), default="beads", show_default=True)
@click.option("--screen-manager", type=click.Choice(SCREEN_MANAGERS), default="herdr", show_default=True)
@click.option("--dry-run", is_flag=True, help="Show the plan, write nothing")
def init(path: Path, name: str | None, ptype: str, parent: str, harness: str, session: str,
         resume_args: str, tasks_provider: str, screen_manager: str, dry_run: bool) -> None:
    """Make PATH a cl9 project: create what is missing and register it. Refuses on a cl9 project."""
    if not path.is_dir():
        raise click.UsageError(f"{path} is not a directory")
    root = path.resolve()
    try:
        _, acts = init_mod.plan(root, name=name or path.name, type=ptype, parent=parent, harness=harness,
                                session=session, resume_args=resume_args, tasks_provider=tasks_provider,
                                screen_manager=screen_manager)
    except init_mod.AlreadyInitialised as e:
        raise click.ClickException(str(e)) from None
    click.echo(str(root))
    _print_plan(acts)
    if dry_run:
        click.echo("dry run: nothing written")
        return
    _apply(root, acts)
    click.echo("next: `cl9 doctor`")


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
@click.option("--fix", is_flag=True, help="Show the plan of safe repairs")
@click.option("--yes", is_flag=True, help="With --fix: apply the plan")
def doctor_cmd(path: Path, verbose: bool, strict: bool, fix: bool, yes: bool) -> None:
    """Check a project against the standard. Exit 1 on errors (or warnings with --strict)."""
    root = find_root(path) or path.resolve()
    click.echo(f"{root}")
    if fix:
        try:
            m = Manifest.load(root)
        except ManifestError as e:
            raise click.ClickException(f"{e}; run `cl9 init` first") from None
        if m.standard < STANDARD:
            acts = migrations.plan(root, m.standard)
            _print_plan(acts)
            if not yes:
                click.echo("plan only: re-run with --fix --yes to migrate; further repairs are planned after that")
                return
            _apply(root, acts)
            m = Manifest.load(root)
        acts = steps.plan(root, m, steps.FIX_STEPS)
        if not acts:
            click.echo("nothing to fix")
        else:
            _print_plan(acts)
            if not yes:
                click.echo("plan only: re-run with --fix --yes to apply")
                return
            _apply(root, acts)
        click.echo("")
    findings = doctor.run(root) + doctor.check_skill()
    _print_findings(findings, verbose)
    w = doctor.worst(findings)
    click.echo(f"result: {click.style(w, fg=COLORS[w])}")
    sys.exit(1 if w == "error" or (strict and w == "warn") else 0)


main.add_command(doctor_cmd, "lint")


@main.group()
def skill() -> None:
    """Manage the cl9 agent skill (~/.agents/skills/cl9, linked from ~/.claude/skills)."""


@skill.command("install")
def skill_install() -> None:
    """Install or update the skill for this cl9 version."""
    for line in skills.install():
        click.echo(f"  {line}")


@skill.command("status")
def skill_status() -> None:
    """Show whether the installed skill matches this cl9 version."""
    sev, msg = skills.status()
    click.echo(f"  {click.style(sev.ljust(5), fg=COLORS[sev])} {msg}")
    sys.exit(0 if sev == "ok" else 1)


@main.command("ls")
@click.option("--check", is_flag=True, help="Run doctor on each and show error/warn counts")
def ls(check: bool) -> None:
    """List the projects in the index."""
    for e, m in projects.registered():
        if m is None:
            click.echo(f"{e.id:<4} {'(manifest missing)':<24} {e.path}")
            continue
        stat = ""
        if m.standard < STANDARD:
            stat = click.style("needs `cl9 doctor --fix`", fg="yellow")
        elif check:
            fs = doctor.run(Path(e.path))
            ne = sum(f.severity == "error" for f in fs)
            nw = sum(f.severity == "warn" for f in fs)
            stat = click.style(f"{ne}E {nw}W", fg="red" if ne else ("yellow" if nw else "green"))
        click.echo(f"{e.id:<4} {m.name:<24} {m.type:<12} {m.parent:<14} {e.path}  {stat}")
