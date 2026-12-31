"""`cl9 snapshot` (ADR 0028, 0031): what goes into a snapshot, and what the owner is asked. How it is stored is the part's:
`project.snapshot`."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import stat
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

import click

from . import migration, projects, resticignore
from .manifest import (
    LOCAL_DIR,
    MANIFEST,
    Manifest,
    ManifestError,
)
from .parts import PartError, SnapshotRow
from .project import Project, listed

# never in a snapshot, relative to the project's folder: what is this machine's or this run's. The rest is `.resticignore`'s
LEFT_OUT = (str(LOCAL_DIR), ".cl9/master.pid", str(migration.RECORD), str(migration.EXPORTED),  # the state of processes here
            str(migration.RECORD.with_name(f".{migration.RECORD.name}.*")))  # what an interrupted write of the record left
# of the harness, in the folder of what was restored
CONVERSATION, HARNESS = "conversation", "harness.json"


T = TypeVar("T")


def _size(n: int) -> str:
    size, unit = float(n), "B"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            break
        size /= 1024
    return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"


def _line(s: SnapshotRow) -> str:
    return f"{s.id[:8]}  {datetime.fromisoformat(s.time).astimezone():%Y-%m-%d %H:%M}  {_size(s.size)}" + ("" if s.whole else "  incomplete")


def _part(do: Callable[[], T]) -> T:
    try:
        return do()
    except (OSError, PartError) as e:
        raise click.ClickException(str(e)) from None


def create(project: Project, force: bool = False, yes: bool = False) -> SnapshotRow:
    """Take a snapshot of the whole project now: the folder with uncommitted work and its secrets, its tickets, and the
    agent's conversation and notes. The first time shows the size and asks, which `yes` answers. A cache folder that nobody has decided about stops it,
    unless `force`."""
    if why := migration.hindrance(project.path):
        raise click.ClickException(f"no snapshot: {why}")
    caches = project.caches()
    if undecided := undecided_caches(caches):
        if not force:
            raise click.ClickException(f"no snapshot: {undecided}\n`cl9 doctor --fix` excludes them; a `!name` line in "
                                       f"{resticignore.FILE} keeps one; `--force` takes them as they are now")
        click.echo(f"warning: {undecided}; they go into the snapshot", err=True)
    paths: dict[str, Path | str] = {f"{CONVERSATION}/{name}": path for name, path in (project.agent.memory() or {}).items()}
    for part in project.parts.values():
        paths |= _part(part.export)

    def agree(size: int) -> None:
        click.echo(f"no repository yet at {project.spec.snapshot_location}: the first snapshot, {_size(size)}")
        if yes:
            return
        if not sys.stdin.isatty():
            raise click.ClickException("the first snapshot needs your yes: run it on a terminal, or pass --yes; nothing was made")
        if not click.confirm("make the repository and take the snapshot?"):
            raise click.ClickException("nothing made")

    done = _part(lambda: project.snapshot.create(paths, LEFT_OUT, agree))
    click.echo(f"{project.spec.name}: snapshot taken, {_line(done)}")
    click.echo(f"  files: {done.new} new, {done.changed} changed; added {_size(done.added)}; total {_size(done.size)}")
    if caches.excluded:
        click.echo(f"  left out as caches: {listed(caches.excluded)}")
    harness = paths.get(HARNESS)
    if isinstance(harness, str) and (missing := json.loads(harness)["missing"]):
        click.echo(f"warning: the conversation is not in it: {missing}", err=True)
    return done


def undecided_caches(caches: resticignore.Caches) -> str:
    """What stands in the way of a snapshot, and of an export; empty when nothing does."""
    if not caches.unconsidered:
        return ""
    return f"cache folders that {resticignore.FILE} says nothing about: {listed(caches.unconsidered)}"


def snapshots(project: Project) -> None:
    """Show the snapshots: ID, time, size."""
    for s in _part(project.snapshot.list):
        click.echo(_line(s))


def drop(project: Project, wanted: str) -> None:
    if not re.fullmatch(r"[0-9a-f]+", wanted):
        raise click.ClickException(f"{wanted!r} is no ID: name one snapshot by its ID, whole or its beginning, as `cl9 snapshot list` shows it")
    if not sys.stdin.isatty():
        raise click.ClickException("a snapshot is deleted only after a yes on a terminal; nothing deleted")
    there = _part(project.snapshot.list)
    found = [s for s in there if s.id.startswith(wanted)]
    if len(found) != 1:
        raise click.ClickException((f"several snapshots begin with {wanted}: " + ", ".join(s.id[:12] for s in found) if found
                                    else f"no snapshot begins with {wanted}") + "; nothing deleted")
    click.echo(_line(found[0]))
    if len(there) == 1:
        click.echo("this is the last snapshot: afterwards there is none")
    click.confirm("delete it? This cannot be undone", abort=True)
    _part(lambda: project.snapshot.drop(found[0].id))


def restore(project: Project, id: str) -> None:
    """Put the project back as the latest snapshot, or ID, has it: unpacked beside its folder, then the two change places.
    The folder from before stays, under a name with the time."""
    path = project.path
    # the new folder is its maker's: of another user's project the one who runs cl9 could neither swap nor open it
    if path.stat().st_uid != os.geteuid() or project.isolation.inside():
        raise click.ClickException("restore replaces the folder, which cl9 cannot do from inside an isolation or for a project "
                                   "with a user of its own; nothing done")
    _idle(project)
    there = _part(project.snapshot.list)
    found = there[-1:] if id == "latest" else [s for s in there if s.id.startswith(id)]
    one = found[0] if len(found) == 1 else None  # else the tool says what is wrong
    warning = one and not one.whole and f"the snapshot {one.id[:8]} is incomplete: not all of the project could be read when it was made"
    if warning:
        click.echo(f"warning: {warning}", err=True)
    unpacked = path.with_name(f".{path.name}.cl9-restoring")
    if os.path.lexists(unpacked):
        raise click.ClickException(f"{unpacked} is left from an earlier restore: look at it and remove it, then again; nothing done")
    _part(lambda: unpack(project, one.id if one else id, unpacked))
    _same(project, unpacked)
    _idle(project)  # it may have been started meanwhile
    kept = _free(path.with_name(f".{path.name}.cl9-before-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"))
    try:
        unpacked.chmod(stat.S_IMODE(path.stat().st_mode))
        os.rename(path, kept)
        try:
            os.rename(unpacked, path)
        except OSError:
            os.rename(kept, path)
            raise
    except OSError as e:
        raise click.ClickException(f"not swapped, the project is as it was and the snapshot is in {unpacked}: {e}") from None
    click.echo(f"{project.spec.name}: restored {path}")
    click.echo(f"as it was before: {kept}; a shell that is in it stays there until `cd {shlex.quote(str(path))}`")
    _say_rest(path)
    if warning:
        click.echo(f"warning: {warning}; what is in {path} is not all of the project", err=True)


def _free(path: Path) -> Path:
    """`path`, or with a number where that is taken: two restores within a second."""
    found, nth = path, 1
    while os.path.lexists(found):
        nth += 1
        found = path.with_name(f"{path.name}-{nth}")
    return found


def unpack(project: Project, id: str, target: Path) -> None:
    """One snapshot of this project into `target`, a new or empty folder that is in no project. PartError when it cannot."""
    if why := projects.nested(target):  # `target` is to be new or empty, so no project can be in it
        raise click.ClickException(why)
    project.snapshot.restore(id, target)


def _idle(project: Project) -> None:
    if why := migration.hindrance(project.path):
        raise click.ClickException(f"no restore: {why}")
    if running := project.agent.status():
        raise click.ClickException(f"the agent is running in {running.terminal}: `cl9 agent stop` first; nothing done")


def _same(project: Project, unpacked: Path) -> None:
    """What takes the project's place has to be this project. A link in the manifest's place is the agent's to make."""
    try:
        same = not (unpacked / MANIFEST).is_symlink() and Manifest.load(unpacked).uuid == project.spec.uuid
    except (OSError, ManifestError):
        same = False
    if not same:
        raise click.ClickException(f"the snapshot has no {MANIFEST} of this project: nothing replaced, it is unpacked in {unpacked}")


def _say_rest(target: Path) -> None:
    """What else is there, and where. No link is followed: the agent may have put it into the snapshot."""
    own = target / ".cl9"
    restored = own / "restored"
    secrets = target / "secrets"
    try:
        for folder in (target, restored):  # asked outright: whether `Path.is_dir` says that it may not look depends on Python's version
            with contextlib.suppress(FileNotFoundError, NotADirectoryError):
                os.listdir(folder)
        if not secrets.is_symlink() and secrets.is_dir() and any(f.name != ".gitignore" for f in secrets.iterdir()):
            click.echo(f"the secrets are in {secrets}")
        if own.is_symlink() or restored.is_symlink() or (target / MANIFEST).is_symlink():
            return
        harness, conversation, tickets = restored / HARNESS, restored / CONVERSATION, restored / "tickets.jsonl"
        if harness.is_file() and not harness.is_symlink():
            _say_harness(harness)
        if conversation.is_dir() and not conversation.is_symlink():
            notes = (Project.load(target).agent.memory() or {}).get("memory")
            click.echo(f"the agent's conversation and notes are in {conversation}" + (f"; its place for the notes is {notes}" if notes else ""))
        if tickets.is_file() and not tickets.is_symlink():
            click.echo(f"the tickets are also exported to {tickets}, should their database not open")
    except PermissionError:
        click.echo(f"{target} is closed to you; what else was restored is in {restored}")
    except (OSError, ManifestError):
        return


def harness(record: Path) -> dict[str, str]:
    """What a snapshot says of the harness it was made with: name, version, session, missing. Empty when it does not say. The file is
    the agent's to write: only plain words are taken."""
    if record.is_symlink():
        return {}
    try:
        with record.open() as f:
            said = json.loads(f.read(65536))
        out = {k: str(said.get(k, "")) for k in ("name", "version", "session", "missing")}
    except (OSError, ValueError, AttributeError):
        return {}
    plain = re.fullmatch(r"[\w-]{1,30}", out["name"]) and re.fullmatch(r"[\w.+-]{0,40}", out["version"])
    return out if plain else {}


def _say_harness(record: Path) -> None:
    """The harness the snapshot was made with."""
    if not (said := harness(record)):
        return
    click.echo(f"made with {said['name']} {said['version'] or '(version unknown)'}")
    if (missing := said["missing"]) and missing.isprintable():
        click.echo(f"the conversation is not in it: {missing[:300]}")
