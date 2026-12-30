"""`cl9 backup` (ADR 0028): what goes into a backup, and what the owner is asked. How it is stored is the part's: `project.backup`."""

from __future__ import annotations

import os
import re
import sys
import tempfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TypeVar

import click

from . import migration, projects, tree
from .manifest import (
    LOCAL_DIR,
    MANIFEST,
    ManifestError,
    backup_secrets,
    location_problem,
)
from .parts import PartError, Snapshot
from .project import Project

# never in a backup, relative to the project's folder: the secrets (one gets new ones), what is this machine's or this run's,
# and what can be built again
LEFT_OUT = ("secrets", str(LOCAL_DIR), *tree.PROCESS_STATE, f"**/*{tree.MOVING}", *(f"**/{name}" for name in tree.REBUILT))


T = TypeVar("T")


def _size(n: int) -> str:
    size, unit = float(n), "B"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            break
        size /= 1024
    return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"


def _line(s: Snapshot) -> str:
    return f"{s.id[:8]}  {datetime.fromisoformat(s.time).astimezone():%Y-%m-%d %H:%M}  {_size(s.size)}" + ("" if s.whole else "  incomplete")


def _part(do: Callable[[], T]) -> T:
    try:
        return do()
    except (OSError, PartError) as e:
        raise click.ClickException(str(e)) from None


def _inside(project: Project) -> list[str]:
    """What is never in a backup of the registered projects that lie in this one: their secrets and their machine-local state."""
    root, out = project.path.resolve(), []
    for entry, spec in projects.registered():
        inner = Path(entry.path).resolve()
        if root not in inner.parents:
            continue
        try:
            keeps = spec is None or Project(inner, spec).secrets.names() is not None
        except (OSError, PartError):
            keeps = True
        folder = re.sub(r"([*?\[\\])", r"\\\1", inner.relative_to(root).as_posix())  # a name is no pattern
        out += [f"{folder}/{name}" for name in (str(LOCAL_DIR), *(["secrets"] if keeps else []))]
    return out


def create(project: Project) -> None:
    """Back up now: the folder with uncommitted work, its tickets, the agent's notes and the names of the secrets. The first
    time shows the size and asks."""
    if why := migration.hindrance(project.path) or migration.moving_lines().get(project.spec.uuid):
        raise click.ClickException(f"not backed up, the project is in migration: {why}")
    try:
        names = project.secrets.names() or []
    except PartError:  # the backup says what is wrong
        names = []
    paths: dict[str, Path | str] = {"secrets.txt": "".join(f"{n}\n" for n in names)}
    if memory := project.agent.memory():
        paths["notes"] = memory
    for part in project.parts.values():
        paths |= _part(part.export)

    def agree(size: int) -> None:
        click.echo(f"no repository yet at {project.spec.backup_location}: the first backup, {_size(size)}")
        if not sys.stdin.isatty():
            raise click.ClickException("the first backup needs your yes: run it on a terminal; nothing was made")
        if not click.confirm("make the repository and back up?"):
            raise click.ClickException("nothing made")

    exclude = [*LEFT_OUT, *_part(lambda: _inside(project)), *project.spec.backup_exclude]
    done = _part(lambda: project.backup.create(paths, exclude, agree))
    click.echo(f"{project.spec.name}: backed up, {_line(done)}")


def snapshots(project: Project) -> None:
    """Show the snapshots: ID, time, size."""
    for s in _part(project.backup.list):
        click.echo(_line(s))


def check(project: Project) -> None:
    """Is the repository intact and readable? Reads a sample of the data."""
    _part(project.backup.check)


def drop(project: Project, wanted: str) -> None:
    if not re.fullmatch(r"[0-9a-f]+", wanted):
        raise click.ClickException(f"{wanted!r} is no ID: name one snapshot by its ID, whole or its beginning, as `cl9 backup list` shows it")
    if not sys.stdin.isatty():
        raise click.ClickException("a backup is deleted only after a yes on a terminal; nothing deleted")
    there = _part(project.backup.list)
    found = [s for s in there if s.id.startswith(wanted)]
    if len(found) != 1:
        raise click.ClickException((f"several snapshots begin with {wanted}: " + ", ".join(s.id[:12] for s in found) if found
                                    else f"no snapshot begins with {wanted}") + "; nothing deleted")
    click.echo(_line(found[0]))
    if len(there) == 1:
        click.echo("this is the last snapshot: afterwards there is no backup")
    click.confirm("delete it? This cannot be undone", abort=True)
    _part(lambda: project.backup.drop(found[0].id))


def restore(project: Project, id: str, to: str) -> None:
    target = Path(os.path.abspath(os.path.expanduser(to)))
    there = _part(project.backup.list)
    found = there[-1:] if id == "latest" else [s for s in there if s.id.startswith(id)]
    one = found[0] if len(found) == 1 else None  # else the tool says what is wrong
    warning = one and not one.whole and f"the snapshot {one.id[:8]} is incomplete: not all of the project could be read when it was made"
    if warning:
        click.echo(f"warning: {warning}", err=True)
    _part(lambda: project.backup.restore(one.id if one else id, target))
    click.echo(f"restored to {target}; it is not registered")
    _say_rest(target)
    if warning:
        click.echo(f"warning: {warning}; what is in {target} is not all of the project", err=True)


def restore_from(source: str, id: str, to: str, ask: Callable[[str], str]) -> None:
    """Without the project: LOCATION/UUID says where, and the secrets come from the environment or the terminal."""
    location, _, uuid = source.rstrip("/").rpartition("/")
    if not projects.UUID.fullmatch(uuid):
        raise click.ClickException(f"--from takes LOCATION/UUID, the project's uuid last (got {source!r})")
    if problem := location_problem(location):
        raise click.ClickException(problem.replace("`backup.location`", "the location"))
    target = Path(os.path.abspath(os.path.expanduser(to)))
    try:
        taken = target.exists() and (not target.is_dir() or any(target.iterdir()))
    except OSError as e:
        raise click.ClickException(str(e)) from None
    if taken:
        raise click.ClickException(f"{target} is not a new or empty folder")
    missing = [n for n in backup_secrets(location) if not os.environ.get(n)]
    if missing and not sys.stdin.isatty():
        raise click.ClickException(f"set {', '.join(missing)} in the environment, or run it on a terminal to be asked")
    for name in missing:
        if not (value := ask(name).removesuffix("\n")):
            raise click.ClickException("empty value, nothing restored")
        os.environ[name] = value
    with tempfile.TemporaryDirectory() as empty:
        restore(Project.of_backup(Path(empty), location, uuid), id, str(target))


def _say_rest(target: Path) -> None:
    """What the files alone do not bring back. No link is followed: the agent may have put it into the snapshot."""
    own = target / ".cl9"
    restored = own / "restored"
    try:
        if own.is_symlink() or restored.is_symlink() or (target / MANIFEST).is_symlink():
            return
        notes, tickets = restored / "notes", restored / "tickets.jsonl"
        if notes.is_dir() and not notes.is_symlink():
            memory = Project.load(target).agent.memory()
            click.echo(f"the agent's notes are in {notes}" + (f"; its place for them is {memory}" if memory else ""))
        if tickets.is_file() and not tickets.is_symlink():
            click.echo(f"the tickets are also exported to {tickets}, should their database not open")
    except PermissionError:
        click.echo(f"{target} is closed to you; what else was restored is in {restored}")
    except (OSError, ManifestError):
        return
