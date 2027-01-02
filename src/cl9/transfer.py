"""`cl9 export` and `cl9 import` (ADR 0031 §3): a project leaves one machine and opens on another. An export is a snapshot that ends
with the project leaving; an import unpacks one and places the project by the target's `node.toml`."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
import uuid
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import click

from . import (
    doctor,
    index,
    migration,
    migrations,
    node,
    privileges,
    projects,
    registry,
    resticignore,
    sending,
    snapshot,
)
from .location import Location
from .manifest import (
    MANIFEST,
    STANDARD,
    Manifest,
    ManifestError,
    find_root,
    location_problem,
    manifest_file,
)
from .migrate_isolation import set_up
from .parts import PartError, SnapshotRow
from .project import Project, nesting
from .projects import UUID

RESTORED = Path(".cl9/restored")


# ---- export -------------------------------------------------------------------------------------

def export(project: Project, store: str | None, delete: bool, force: bool, yes: bool) -> None:
    """Stop the agent, take a snapshot, note the project as not there, and mark its folder. All that can be refused is refused
    before the agent is stopped."""
    path, ident = project.path, project.spec.uuid
    _operator(project)
    if why := migration.hindrance(path):
        raise click.ClickException(f"no export: {why}")
    if index.load().old:
        raise index.IndexOld
    if store:
        project = Project(path, replace(project.spec, snapshot="restic", snapshot_location=_store(store)))
    if not project.snapshot.taken:
        raise click.ClickException(f"say where to: `--to STORE`, or set `[spec.snapshot]` in {MANIFEST}")
    store = project.snapshot_location
    if (folder := re.sub(r"^local:", "", store)).startswith("/") and Path(folder).resolve().is_relative_to(path.resolve()):
        raise click.ClickException(f"{store} is inside the project: the snapshot has to be elsewhere")
    if delete:
        _removable(path)
    if (rec := project.agent.status()) and rec.state in sending.BUSY and not force:
        raise click.ClickException(f"the agent is {rec.state}; wait, or use --force")
    if (undecided := snapshot.undecided_caches(project.caches())) and not force:
        raise click.ClickException(f"no export: {undecided}\n`cl9 doctor --fix` excludes them; a `!name` line keeps one; `--force` takes them")
    first = not _part(project.snapshot.list)  # also: the repository is reached and the password opens it
    if first and not yes and not sys.stdin.isatty():
        raise click.ClickException("the first snapshot needs your yes: run it on a terminal, or pass --yes; nothing was done")
    if delete:
        click.echo(f"{path} will be removed. Not in the snapshot, and lost with it:")
        click.echo("\n".join(f"  {ln}" for ln in resticignore.left_out(path)) or "  nothing")
    if delete and not yes:
        _confirm(f"remove {path} once the snapshot is taken?",
                 "--delete needs your yes: run it on a terminal, or pass --yes; nothing was done")
    if rec:
        _part(project.agent.stop)
        click.echo(f"{project.spec.name}: agent stopped")
    done = snapshot.create(project, force, yes)
    if project.agent.status():
        raise click.ClickException("the agent was started again meanwhile: not exported; the snapshot stays")
    if not (listed := next((s for s in _part(project.snapshot.list) if s.id == done.id and s.whole), None)):
        raise click.ClickException(f"the snapshot {done.id[:8]} is not listed in {store}: not exported")
    address = f"{store.rstrip('/')}/{ident}"
    _leave(project, address, listed)
    if delete:
        try:
            _remove(path)
        except OSError as e:
            raise click.ClickException(f"exported to {address}, but not all of {path} is removed: {e}") from None
    click.echo(f"{project.spec.name}: exported to {address}" + (f"; {path} is removed" if delete else ""))
    click.echo(f"open it with: cl9 import {address}")


def _leave(project: Project, address: str, taken: SnapshotRow) -> None:
    """Mark the folder and the registry, and only then tag the snapshot, which says to `import` that the project has left: there
    is no tagged snapshot beside a folder that is not marked."""
    path, ident, place = project.path, project.spec.uuid, str(project.path.resolve())
    _part(lambda: migration.mark_exported(path, address, taken.id, taken.time))
    try:
        registry.gone(ident, place)
        tagged = project.snapshot.tag_exported(taken.id)
    except BaseException as e:
        if _untagged(project, taken.time):
            (path / migration.EXPORTED).unlink(missing_ok=True)
            registry.gone(ident, place, found=True)
        else:
            click.echo(f"warning: cannot tell whether the snapshot is marked as exported, so {path} stays marked: "
                       f"`cl9 import {shlex.quote(str(path))}` opens it here again, with `--force` if it says so", err=True)
        if isinstance(e, (OSError, PartError)):
            raise click.ClickException(f"{e}\nnot exported") from None
        raise
    with contextlib.suppress(OSError):  # the mark's time finds the snapshot too
        migration.mark_exported(path, address, tagged.id, tagged.time)


def _untagged(project: Project, time: str) -> bool:
    """Make sure that the snapshot taken then has no exported tag: tagging may fail after the tag is there."""
    try:
        for s in project.snapshot.list():
            if s.time == time and s.exported:
                project.snapshot.untag_exported(s.id)
    except (OSError, PartError):
        return False
    return True


def _operator(project: Project) -> None:
    """Export is the operator's: it ends the project's agent, which can therefore not be the caller."""
    here = project.agent.here()
    if project.isolation.inside() or here and (here == project.state.session or find_root(Path.cwd()) == project.path.resolve()):
        raise click.ClickException("`cl9 export` is the operator's command, run outside the project and not by its agent; nothing done")


def _removable(path: Path) -> None:
    worktrees = path / ".git/worktrees"
    why = ""
    if path.is_mount() or path == Path.home() or path in Path.home().parents:
        why = "it is a mount point or holds your home"
    elif path.stat().st_uid != os.geteuid():
        why = "it belongs to another user: export without --delete, and remove it with that user"
    elif worktrees.is_dir() and any(worktrees.iterdir()):
        why = "it has git worktrees, which would lose their repository: `git worktree list`, then `git worktree remove`"
    if why:
        raise click.ClickException(f"{path} cannot be removed, {why}; nothing done")


def _remove(folder: Path) -> None:
    """With the folders in it that are read-only, as some tools leave them. No link is followed."""
    for at, dirs, _ in os.walk(folder):
        for d in [at, *(os.path.join(at, d) for d in dirs)]:
            if not os.path.islink(d):
                with contextlib.suppress(OSError):
                    os.chmod(d, os.stat(d).st_mode | 0o700)
    shutil.rmtree(folder)


# ---- import -------------------------------------------------------------------------------------

def import_(source: str, to: str | None, yes: bool, force: bool) -> None:
    """STORE/UUID unpacked and placed, or the folder `source` registered where it is. Nothing is started."""
    if index.load().old:
        raise index.IndexOld
    folder = Path(os.path.expanduser(source))
    if manifest_file(folder):
        if to:
            raise click.UsageError("a folder is registered where it is: --to goes with STORE/UUID")
        _in_place(folder.resolve(), yes, force)
        return
    store, ident = _address(source)
    _from_store(_store(store), ident, Path(os.path.expanduser(to)).resolve() if to else None, force)


def import_there(at: Location, source: str, to: str | None, yes: bool, force: bool) -> None:
    """`import` on another machine, with its `node.toml`, environment and registry, and the project added here."""
    if index.load().old:
        raise index.IndexOld
    _, ident = _address(source)
    idx = index.load()
    _refuse_active(ident, [e.place for e in idx.entries()
                           if e.uuid == ident and not idx.stopped(e) and index.node_of(e.place) != str(at.machine)])
    if code := registry.attach(at, ["import", source, *(["--to", to] if to else []), *(["--yes"] if yes else []),
                                  *(["--force"] if force else [])]):
        sys.exit(code)
    place = registry.imported(at, ident)
    registry.apply([place])
    click.echo(f"added {place}")


def _address(source: str) -> tuple[str, str]:
    store, _, ident = source.rstrip("/").rpartition("/")
    if not (store and UUID.fullmatch(ident)):
        raise click.ClickException(f"{source!r} is neither a folder of a cl9 project (no {MANIFEST} there) nor STORE/UUID, "
                                   "as `cl9 export` prints it")
    return store, ident


def _store(store: str) -> str:
    """A folder given relative to here, as restic runs elsewhere."""
    return store if ":" in store else os.path.abspath(os.path.expanduser(store))


def _refuse_active(ident: str, places: list[str]) -> None:
    if places:
        raise click.ClickException(f"{ident} is active at {', '.join(places)}: a project has one instance. `cl9 export` it there first; "
                                   "`cl9 registry refresh` notes what is gone already. Nothing imported")


def _target(target: Path, ident: str) -> None:
    """Whether the project can be put here."""
    if why := nesting(target):
        raise click.ClickException(f"{why}; nothing imported")
    if target.is_symlink() or target.exists() and (not target.is_dir() or any(target.iterdir())):
        if not target.is_symlink() and projects.holds(str(target), ident):  # an import that stopped halfway
            raise click.ClickException(f"{target} holds this project already: run `cl9 import {shlex.quote(str(target))}` to finish; "
                                       "nothing imported")
        raise click.ClickException(f"{target} is there already and not an empty folder; nothing imported")
    idx = index.load()
    _refuse_active(ident, [e.place for e in idx.entries() if e.uuid == ident and not idx.stopped(e) and e.place != str(target)])


def _from_store(store: str, ident: str, to: Path | None, force: bool) -> None:
    settings = node.load()
    if settings.problem:
        raise click.ClickException(settings.problem)
    if problem := location_problem(store):
        raise click.ClickException(problem)
    with tempfile.TemporaryDirectory() as scratch:
        empty = Path(scratch).resolve()
        source = Project.of_snapshot(empty, store, ident)
        own_user = Project(empty, replace(source.spec, isolation="")).isolation.moves()  # by the node's default
        if not (to or own_user):
            raise click.ClickException("say where to: `--to DIR`")
        if to:
            _target(to, ident)
        there = _part(source.snapshot.list)
        if not there:
            raise click.ClickException(f"no snapshot of {ident} in {store}")
        if not there[-1].exported:
            why = (f"the newest snapshot {there[-1].id[:8]} of {ident} in {store} is no export that waits for its import "
                   "(not taken by `cl9 export`, or imported already): the project may still be active elsewhere")
            if not force:
                raise click.ClickException(f"{why}. `cl9 export` it there first, or `--force`; nothing imported")
            click.echo(f"warning: {why}", err=True)
        if not there[-1].whole:
            click.echo(f"warning: the snapshot {there[-1].id[:8]} is incomplete: not all of the project is in it", err=True)
        base = to.parent if to else Path.home()  # without --to, on the way to the home of the project's own user
        staging = base / f".cl9-importing-{ident[:8]}"
        if os.path.lexists(staging):
            raise click.ClickException(f"{staging} is left from an earlier import: look at it and remove it, then again")
        try:
            _part(lambda: staging.mkdir(parents=True))
            _part(lambda: snapshot.unpack(source, there[-1].id, staging))
            spec = _manifest(staging, ident, store)
            if not to and (Path(spec.name).name != spec.name or spec.name in ("", ".", "..")):
                raise click.ClickException(f"the name {spec.name!r} is no folder's name: say where to with --to DIR")
            target = to or (base / spec.name).resolve()
            _target(target, ident)
            said = snapshot.harness(staging / RESTORED / snapshot.HARNESS)
            _harness_fits(said, Project(staging, spec), empty)
            release = _claim(source, there[-1], force) if there[-1].exported else _nothing
            try:
                os.rename(staging, target)  # an empty folder there gives way
            except BaseException as e:
                if os.path.lexists(staging):  # not placed
                    release()
                if isinstance(e, OSError):
                    raise click.ClickException(f"{e}; nothing imported") from None
                raise
        finally:
            if os.path.lexists(staging):
                _remove(staging)
        _open(target, said, release)


def _claim(source: Project, row: SnapshotRow, force: bool) -> Callable[[], None]:
    """Take the export for this import, so that there is no second one: the snapshot loses its tag. A snapshot that is newer by
    then says that the project is active elsewhere. Returns what gives the export back, for an import that then places nothing."""

    def release() -> None:
        try:
            if not (at := next((s for s in source.snapshot.list() if s.time == row.time), None)):
                raise PartError(f"the snapshot {row.id[:8]} is not listed")
            if not at.exported:
                source.snapshot.tag_exported(at.id)
        except (OSError, PartError) as e:
            click.echo(f"warning: the snapshot is not marked as exported again ({e}): another import needs `--force`", err=True)

    try:
        freed = source.snapshot.untag_exported(row.id)
    except (OSError, PartError) as e:
        raise click.ClickException(f"{e}\nan import claims the export: it needs write access to the store; nothing imported") from None
    except BaseException:  # such as Ctrl-C, with the tag gone or not
        release()
        raise
    try:
        _newest(source, freed.id, force)
    except BaseException:
        release()
        raise
    return release


def _newest(source: Project, claimed: str, force: bool) -> None:
    """Whether nothing was added to the store while the export was looked at and claimed."""
    try:
        there = source.snapshot.list()
        why = "" if there and there[-1].id == claimed else (
            f"the claimed snapshot {claimed[:8]} is not the newest: the project may be active elsewhere")
    except (OSError, PartError) as e:
        why = f"cannot tell whether there is a newer snapshot than the claimed one: {e}"
    if why:
        if not force:
            raise click.ClickException(f"{why}. `--force` goes on nevertheless; nothing imported")
        click.echo(f"warning: {why}", err=True)


def _nothing() -> None:
    """Nothing was claimed."""


def _manifest(folder: Path, ident: str, store: str) -> Manifest:
    try:
        if not (folder / MANIFEST).is_symlink() and (spec := Manifest.load(folder)).uuid == ident:
            return spec
    except (OSError, ManifestError):
        pass
    raise click.ClickException(f"the snapshot in {store} has no {MANIFEST} of {ident}; nothing imported")


def _harness_fits(said: dict[str, str], project: Project, empty: Path) -> None:
    """A harness older than the one that wrote the conversation may not read it."""
    if not (wrote := _numbers(said.get("version", ""))):
        return
    here, spec = "", replace(project.spec, isolation="none")
    for where in (project.path, empty):  # the project's environment may not load yet: then what is on the PATH
        line = Project(where, spec).agent.export().get(snapshot.HARNESS, "{}")
        if here := json.loads(line).get("version", ""):
            break
    if not here:
        click.echo(f"warning: cannot tell which {spec.agent.provider} is here; the conversation was written by {said['version']}", err=True)
    elif _numbers(here) < wrote:
        raise click.ClickException(f"{spec.agent.provider} here is {here}, older than the {said['version']} that wrote the "
                                   "conversation: update it first; nothing imported")


def _numbers(version: str) -> tuple[int, ...]:
    found = re.match(r"\d+(\.\d+)*", version)
    return tuple(int(n) for n in found[0].split(".")) if found else ()


def _open(target: Path, said: dict[str, str], release: Callable[[], None]) -> None:
    """Set up what was just unpacked in `target`: a user of its own where it needs one, its conversation, the registry."""
    with _to_finish(target):
        project = Project.load(target)
        project.state.isolation_agreed = project.state.isolation_default = ""  # agreed to on another node
        project.state.save(target)
        session = project.state.session
        resume = bool(session) and not said.get("missing") and (target / RESTORED / snapshot.CONVERSATION / f"{session}.jsonl").is_file()
    if project.isolation.moves():
        project = _own_user(project, release)  # says itself how to go on
    with _to_finish(project.path):
        resume = _conversation(project) and resume
        if not resume:
            project.state.session = ""
            project.state.save(project.path)
            if session:
                click.echo("warning: the conversation did not come along: the next start begins a new one", err=True)
        registry.apply([registry.Place(project.spec.uuid, project.spec.name, str(project.path))])
        _part(project.secrets.fix)
        if not doctor.fixed(project):
            with contextlib.suppress(OSError, PartError):
                project.agent.fix()  # the hooks name the folder
            click.echo("warning: not all is set up: `cl9 doctor` says what is missing", err=True)
        click.echo(f"{project.spec.name}: imported to {project.path}")
        click.echo(f"next: `cl9 agent start` in {project.path}" + (" resumes the conversation" if resume else ""))


@contextlib.contextmanager
def _to_finish(folder: Path) -> Iterator[None]:
    """The project is in `folder`, and its export is claimed: whatever stops the import, say how to finish it."""
    try:
        yield
    except BaseException:
        click.echo(f"{folder} is in place, but the import is not finished: run `cl9 import {shlex.quote(str(folder))}` to finish", err=True)
        raise


def _own_user(project: Project, release: Callable[[], None]) -> Project:
    """As `cl9 migrate isolation unix-user` does it: the commands as root are shown and asked once."""
    target = project.path
    try:
        lines = project.isolation.pending()
        click.echo("this needs your OK:\n" + "\n".join(f"  {ln}" for ln in lines))
        if not privileges.is_root() and not (sys.stdin.isatty() and click.confirm("do it?")):
            raise PartError("not agreed to" + ("" if sys.stdin.isatty() else ": confirm on a terminal"))
    except (PartError, click.Abort) as e:
        _remove(target)
        release()
        raise click.ClickException(f"{e}; nothing imported" if str(e) else "nothing imported") from None
    try:
        return set_up(project, lines)
    except (OSError, RuntimeError) as e:
        raise click.ClickException(f"{e}\nwhat was done stays. In the project's folder ({target}, or where the `mv` above put it): "
                                   "`cl9 migrate isolation unix-user` goes on, then `cl9 import .`") from None


def _conversation(project: Project) -> bool:
    """Put what was restored of the conversation where the harness looks; False when that failed, which is said here."""
    source = project.path / RESTORED / snapshot.CONVERSATION
    if source.is_symlink() or not source.is_dir():
        return False
    try:
        project.agent.place(source)
    except (OSError, PartError) as e:
        click.echo(f"warning: {e}", err=True)
        return False
    return True


def _in_place(folder: Path, yes: bool, force: bool) -> None:
    """Register a folder that has the manifest, such as a clone (ADR 0031 §3)."""
    if why := nesting(folder):
        raise click.ClickException(why)
    try:
        spec = Manifest.load(folder)
    except ManifestError as e:
        raise click.ClickException(str(e)) from None
    if not spec.uuid:
        if spec.standard < STANDARD:  # a manifest is written only as of this standard
            migrations.run(folder, spec.standard)
            spec = Manifest.load(folder)
        spec.uuid = str(uuid.uuid4())
        click.echo(f"write {MANIFEST}: the project had no uuid")
        spec.save(folder)
    mark = folder / migration.EXPORTED
    was, claim = None, None
    if gone := migration.exported(folder):
        click.echo(gone)
        claim = _unused_since_export(Project(folder, spec), force)
        if not yes:
            _confirm("open it here again? If it was imported elsewhere, there will be two",
                     "opening an exported folder needs your yes: run it on a terminal, or pass --yes")
        was = mark.read_bytes()
        mark.unlink()
    try:
        found = registry.plan_import([str(folder)])
        if problems := found.errors + found.warns:
            raise click.ClickException("\n".join([*problems, "nothing added"]))
        if claim:
            _claim(*claim, force)
    except BaseException:
        if was is not None:
            mark.write_bytes(was)
        raise
    if not (places := [*found.new, *found.moved, *found.back]):
        click.echo(f"{spec.name}: registered already")
        return
    registry.apply(places, found.replaced)
    click.echo(f"{spec.name}: registered at {folder}")
    # an import that stopped halfway has left the conversation here
    project = Project.load(folder)
    session, files = project.state.session, project.agent.memory() or {}
    there = files.get(f"{session}.jsonl")
    if session and there and (folder / RESTORED / snapshot.CONVERSATION / f"{session}.jsonl").is_file() and not there.exists():
        _conversation(project)


def _unused_since_export(project: Project, force: bool) -> tuple[Project, SnapshotRow] | None:
    """An exported folder is opened again only while its export is not imported and its store has nothing newer: else the project
    may have been worked on elsewhere, and this folder is behind. Returns the export that opening it claims, as `_claim` takes it."""
    claim = None
    try:
        said = json.loads((project.path / migration.EXPORTED).read_text())
        store, ident = _address(str(said["to"]))
        exported, taken = str(said["snapshot"]), str(said.get("taken"))
        spec = replace(project.spec, uuid=ident, snapshot="restic", snapshot_location=store)
        source = Project(project.path, spec)
        there = source.snapshot.list()
    except (OSError, ValueError, KeyError, TypeError, PartError, click.ClickException) as e:
        why = f"cannot tell whether the project was used elsewhere since: {e}"
    else:
        # by its time too: a snapshot that is tagged anew has another id
        at = next((n for n, s in enumerate(there) if s.id == exported or s.time == taken), None)
        if at is None:
            why = f"the exported snapshot {exported[:8]} is not in {store}: cannot tell whether the project was used elsewhere since"
        else:
            claim = (source, there[at]) if there[at].exported else None
            if since := there[at + 1:]:
                why = (f"{store} has a newer snapshot {since[-1].id[:8]} than the exported one: the project was imported and worked "
                       f"on elsewhere. `cl9 import {store}/{ident}` brings that here")
            elif not claim:
                why = f"the export {exported[:8]} in {store} was imported already: the project may be active elsewhere"
            else:
                return claim
    if not force:
        raise click.ClickException(f"{why}\n`--force` opens this folder nevertheless; nothing done")
    click.echo(f"warning: {why}", err=True)
    return claim


# ---- both ---------------------------------------------------------------------------------------

def _confirm(question: str, without: str) -> None:
    if not sys.stdin.isatty():
        raise click.ClickException(without)
    if not click.confirm(question):
        raise click.ClickException("not agreed to, nothing done")


def _part(do):
    try:
        return do()
    except (OSError, PartError) as e:
        raise click.ClickException(str(e)) from None
