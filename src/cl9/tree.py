"""The files of a project that move (ADR 0027 §4): which there are, their checksums, and a tar stream of them.

A stream may come from a machine that is not to be trusted: `unpack` writes files, folders and links that stay below the folder
it was given, and no more of them than it was told to expect.

A project is not still while it is read: git's maintenance, for one, makes and removes files. What is gone by the time it is
looked at is left out, as there is nothing to carry; the source folder itself being gone is an error."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import stat
import tarfile
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

REBUILT = ("node_modules", ".venv", "__pycache__")  # can be built again
MOVING = ".cl9-moving"  # our unfinished copy, beside the folder it is to become
PROCESS_STATE = (".cl9/master.pid", ".cl9/migration.json")
TREE, NOTES = "tree", "notes"  # the two folders of a stream: the project, and what its agent noted for itself

Item = tuple[str, str, str]  # name in the stream, kind (f, d, l), path here


class Refused(RuntimeError):
    """A stream that is not what it should be."""


@dataclass
class Found:
    items: list[Item] = field(default_factory=list)
    left: list[str] = field(default_factory=list)  # can be built again, or is ours and unfinished
    links: list[str] = field(default_factory=list)  # symlinks that lead out of the folder
    special: list[str] = field(default_factory=list)  # sockets and the like
    size: int = 0


@contextlib.contextmanager
def unless_gone(name: str) -> Iterator[None]:
    """Leave out what has vanished since it was listed: `name` in the stream. Not the folder that holds it all."""
    try:
        yield
    except FileNotFoundError:
        if name in (TREE, NOTES):
            raise


def walk(root: Path, prefix: str = TREE) -> Found:
    """All that moves below `root`, sorted. OSError when a folder cannot be read: nothing is left out in silence."""
    found = Found(items=[(prefix, "d", str(root))])

    def visit(folder: Path, rel: str) -> None:
        with os.scandir(folder) as entries:
            listed = sorted(entries, key=lambda e: e.name)
        for e in listed:
            name = f"{rel}{e.name}"
            with unless_gone(name):
                mode = e.stat(follow_symlinks=False).st_mode
                if name in PROCESS_STATE or name.startswith(".cl9/.migration.json."):
                    continue
                if not stat.S_ISREG(mode) and (e.name in REBUILT or e.name.endswith(MOVING)):
                    found.left.append(name)
                elif stat.S_ISLNK(mode):
                    if leads_out(str(root), name):
                        found.links.append(name)
                    else:
                        found.items.append((f"{prefix}/{name}", "l", e.path))
                elif stat.S_ISDIR(mode):
                    at = len(found.items)
                    found.items.append((f"{prefix}/{name}", "d", e.path))
                    try:
                        visit(Path(e.path), f"{name}/")
                    except FileNotFoundError:
                        del found.items[at:]
                        raise
                elif stat.S_ISREG(mode):
                    found.items.append((f"{prefix}/{name}", "f", e.path))
                    found.size += e.stat(follow_symlinks=False).st_size
                else:
                    found.special.append(name)

    visit(root, "")
    return found


def notes(folder: Path | None) -> Found:
    """The files of the agent's notes: plain files only, and the folders above them as needed. `links` and `special`: what
    else is there and stays."""
    if folder is None or not folder.is_dir():
        return Found()
    all_of = walk(folder, NOTES)
    files = [i for i in all_of.items if i[1] == "f"]
    links = [*all_of.links, *(name.partition("/")[2] for name, kind, _ in all_of.items if kind == "l")]
    return Found(files, links=sorted(links), special=all_of.special, size=all_of.size)


def snapshot(items: Iterable[Item]) -> tuple[str, int]:
    """What tells that something changed, without reading it: the names, the mode of each, and size and times of each file.
    And the newest change there is (ctime, ns), after which `changed` looks."""
    out, newest = [], 0
    for name, kind, path in items:
        with unless_gone(name):
            st = os.lstat(path)
            of_file = [st.st_size, st.st_mtime_ns, st.st_ctime_ns] if kind == "f" else [os.readlink(path) if kind == "l" else ""]
            out.append([name, kind, st.st_mode, *of_file])
            newest = max(newest, st.st_ctime_ns)
    return hashlib.sha256(json.dumps(out).encode()).hexdigest(), newest


def changed(items: Iterable[Item], since: int) -> list[str]:
    """The names of the files that changed after `since`, and of the folders where one came or went."""
    out = []
    for name, kind, path in items:
        with unless_gone(name):  # its folder has changed with that, and is named
            st = os.lstat(path)
            if (st.st_mtime_ns if kind == "d" else st.st_ctime_ns) > since and not name.endswith("/.cl9"):  # our record is in there
                out.append(name.partition("/")[2] or ".")
    return out


def digest(path: str | Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def listing(items: Iterable[Item]) -> list[list]:
    """[name, kind, mode, size, checksum or link target] of each."""
    out = []
    for name, kind, path in items:
        with unless_gone(name):
            st = os.lstat(path)
            if kind == "f":
                out.append([name, kind, st.st_mode & 0o777, st.st_size, digest(path)])
            elif kind == "d":
                out.append([name, kind, 0 if name == NOTES else st.st_mode & 0o777, 0, ""])
            else:
                out.append([name, kind, 0, 0, os.readlink(path)])
    return out


def differences(sent: Sequence[list], there: Sequence[list]) -> list[str]:
    a, b = {row[0]: row[1:] for row in sent}, {row[0]: row[1:] for row in there}
    return [*(f"missing: {n}" for n in a if n not in b), *(f"added: {n}" for n in b if n not in a),
            *(f"changed: {n}" for n, row in a.items() if n in b and b[n] != row)]


def pack(items: Iterable[Item], out: IO[bytes]) -> None:
    with tarfile.open(fileobj=out, mode="w|", format=tarfile.PAX_FORMAT, errors="surrogateescape") as tar:
        for name, kind, path in items:
            with unless_gone(name):  # all that can be gone is asked before anything of it is written
                st = os.lstat(path)
                info = tarfile.TarInfo(name)
                info.mode, info.mtime = st.st_mode & 0o777, st.st_mtime
                if kind == "f":
                    info.size = st.st_size
                    with open(path, "rb") as f:
                        tar.addfile(info, f)
                    continue
                info.type = tarfile.DIRTYPE if kind == "d" else tarfile.SYMTYPE
                info.linkname = os.readlink(path) if kind == "l" else ""
                tar.addfile(info)


HEADER_LIMIT = 1024 * 1024  # bytes of one extended header: tarfile holds it in memory


class _Header(tarfile.TarInfo):
    """Refuses a long name or pax record before it is read."""

    def _proc_member(self, tar: tarfile.TarFile):
        extended = (tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.SOLARIS_XHDTYPE, tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK)
        if self.type in extended and self.size > HEADER_LIMIT:
            raise Refused("a header that is too long")
        return super()._proc_member(tar)  # pyright: ignore[reportAttributeAccessIssue]


class _Limited:
    """The stream, but not more of it than announced: a header can claim any length."""

    def __init__(self, raw: IO[bytes], limit: int):
        self.raw, self.left = raw, limit

    def read(self, size: int) -> bytes:
        data = self.raw.read(min(size, self.left + 1))
        self.left -= len(data)
        if self.left < 0:
            raise Refused("more data than the other side announced")
        return data


def _place(base: Path, name: str) -> Path:
    """Where `name` goes below `base`; its folders are made. Nothing on the way may be a link or a file."""
    parts = name.split("/")
    if parts[0] not in (TREE, NOTES) or any(p in ("", ".", "..") or "\0" in p for p in parts):
        raise Refused(f"a name that does not belong here: {name!r}")
    at = base
    for part in parts[:-1]:
        at /= part
        if not os.path.lexists(at):
            at.mkdir(mode=0o700)
        elif not stat.S_ISDIR(os.lstat(at).st_mode):
            raise Refused(f"{name!r} would be written through a link or a file")
    return at / parts[-1]


def unpack(stream: IO[bytes], base: Path, size: int, entries: int) -> None:
    """Below `base`/tree and `base`/notes. `size` bytes in `entries` files, folders and links were announced; a little
    more is taken, for what was written since. Refused, OSError."""
    most, count = size + size // 10 + 16 * 1024 * 1024, entries + entries // 10 + 100
    limited = _Limited(stream, most + count * 4096)
    links: list[tuple[str, Path]] = []
    folders: list[tuple[Path, int, float]] = []
    try:
        with tarfile.open(fileobj=limited, mode="r|", errors="surrogateescape", tarinfo=_Header) as tar:  # pyright: ignore[reportCallIssue, reportArgumentType]
            for member in tar:
                count, most = count - 1, most - max(member.size, 0)
                if count < 0 or most < 0:
                    raise Refused("more files or data than the other side announced")
                path = _place(base, member.name)
                if member.isdir():
                    if not path.is_dir() or path.is_symlink():
                        path.mkdir(mode=0o700)
                    folders.append((path, member.mode & 0o777, member.mtime))
                elif member.issym() and member.name.startswith(f"{TREE}/") and not os.path.isabs(member.linkname):
                    links.append((member.linkname, path))
                elif member.isreg() and not member.issparse():
                    _write(tar, member, path)
                else:
                    raise Refused(f"{member.name!r} is no file, folder or link inside the project")
        while limited.read(65536):  # the rest of the last record, or the sender finds its pipe closed
            pass
        _link(base / TREE, links)
        for path, mode, mtime in reversed(folders):  # the innermost first: a folder may not be writable afterwards
            os.utime(path, (mtime, mtime))
            path.chmod(mode)
    except (tarfile.TarError, ValueError, OverflowError, EOFError) as e:
        raise Refused(f"the stream is damaged: {e}") from None


def _write(tar: tarfile.TarFile, member: tarfile.TarInfo, path: Path) -> None:
    """A new file: what is there already is never written over. No setuid or the like."""
    source = tar.extractfile(member)
    assert source is not None  # a regular file
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        shutil.copyfileobj(source, f)
        os.fchmod(f.fileno(), member.mode & 0o777)
    os.utime(path, (member.mtime, member.mtime))


def _link(root: Path, links: list[tuple[str, Path]]) -> None:
    """The links come last, so that nothing is written through one (a name that has files below it is a folder by now, and
    no link can be made there); then each has to stay inside the project."""
    for target, path in links:
        os.symlink(target, path)
    if out := [str(p) for _, p in links if leads_out(str(root), p.relative_to(root).as_posix())]:
        for _, path in links:
            path.unlink()
        raise Refused(f"a link leads out of the project: {out[0]}")


def leads_out(root: str, name: str) -> bool:
    """Does following the link `name` below `root` leave `root` at any step? Also when it would come back, by the folder's
    own name: the folder is going to be somewhere else."""
    at, todo, followed = name.split("/")[:-1], name.split("/")[-1:], 0
    while todo:
        part = todo.pop(0)
        if part == "..":
            if not at:
                return True
            at.pop()
        elif part not in ("", "."):
            path = os.path.join(root, *at, part)
            if not os.path.islink(path):
                at.append(part)
                continue
            try:
                target, followed = os.readlink(path), followed + 1
            except FileNotFoundError:  # gone just now: a check of safety refuses when in doubt
                return True
            if followed > 40 or os.path.isabs(target):  # the system gives up there too
                return True
            todo[:0] = target.split("/")
    return False


def remove(folder: Path) -> None:
    """Also when some folder in it is read-only."""
    for at, names, _ in os.walk(folder):
        for name in names:
            path = os.path.join(at, name)
            if not os.path.islink(path):
                with contextlib.suppress(FileNotFoundError):
                    os.chmod(path, 0o700)
    shutil.rmtree(folder)
