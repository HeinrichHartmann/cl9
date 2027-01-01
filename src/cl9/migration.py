"""What a migration is (ADR 0027): a change that carries the project's data along. The runner is `migrate.py`; each migration has a module of its own.
(`migrations/` is something else: the upgrades from one standard to the next, ADR 0004.)"""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import shlex
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .project import Project

RECORD = Path(".cl9/migration.json")
HANDOVER = Path(".cl9/handover.md")
EXPORTED = Path(".cl9/exported.json")  # the mark `cl9 export` leaves: {to: STORE/UUID, snapshot, taken, time}


def exported(root: Path) -> str:
    """The line that says where the project in this folder was exported to; empty when it was not."""
    try:
        said = json.loads((root / EXPORTED).read_text())
        where = f"to {said['to']}, snapshot {str(said['snapshot'])[:8]}"
    except (FileNotFoundError, NotADirectoryError):
        return ""
    except (OSError, ValueError, KeyError, TypeError):
        where = f"({root / EXPORTED} cannot be read)"
    return f"this project was exported {''.join(c for c in where if c.isprintable())}: `cl9 import {shlex.quote(str(root))}` opens it here again"


def mark_exported(root: Path, to: str, snapshot: str, taken: str) -> None:
    path = root / EXPORTED
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)
    with open(tmp, "x") as f:  # new: never through a link
        f.write(json.dumps({"to": to, "snapshot": snapshot, "taken": taken, "time": now()}) + "\n")
    os.replace(tmp, path)


@contextlib.contextmanager
def locked(path: Path, wait: bool = True, follow: bool = True) -> Iterator[bool]:
    """A lock that is gone with the process. Without `wait`: False when somebody else has it. Its folder has to be there.
    Without `follow`, a link at `path` is an OSError."""
    extra = 0 if follow else os.O_NOFOLLOW
    with open(path, "a", opener=lambda p, flags: os.open(p, flags | extra, 0o666)) as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _since(text: object) -> str:
    return f"in migration since {str(text)[:16].replace('T', ' ')}" if text else "in migration"


@dataclass
class Record:
    """The status "in migration" of a project. While it is there the agent does not start."""
    what: str
    target: str
    ran: bool = False  # the agent ran before: start it at the end
    done: dict[str, str] = field(default_factory=dict)  # how far it got, in the migration's own words
    since: str = ""  # when the owner said yes

    @classmethod
    def load(cls, root: Path) -> Record | None:
        """None when there is none. RuntimeError when it cannot be read: unknown is not finished."""
        try:
            return cls(**json.loads((root / RECORD).read_text()))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, TypeError) as e:
            raise RuntimeError(f"cannot read {root / RECORD}: {e}") from None

    def save(self, root: Path) -> None:
        path = root / RECORD
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2) + "\n")
        os.replace(tmp, path)

    def remove(self, root: Path) -> None:
        (root / RECORD).unlink(missing_ok=True)

    def resume(self) -> str:
        """What the owner does to go on with it."""
        to = f" --to {shlex.quote(self.done['to'])}" if "to" in self.done else ""
        return f"`cl9 migrate {self.what} {shlex.quote(self.target)}{to}` goes on with it"

    def text(self) -> str:
        return f"unfinished, {_since(self.since)}: {self.resume()}"


def in_migration(root: Path) -> str:
    """The line that warns of an unfinished migration of the project in this folder; empty when there is none."""
    try:
        record = Record.load(root)
    except RuntimeError as e:
        return str(e)
    return f"{_since(record.since)}: {record.resume()}" if record else ""


def hindrance(root: Path) -> str:
    """Why nothing of this project may be started or registered here now; empty when nothing speaks against it."""
    if gone := exported(root):
        return gone
    try:
        record = Record.load(root)
    except RuntimeError as e:
        return str(e)
    return record.text() if record else ""


@dataclass
class Options:
    to: Path | None = None  # where to, when the target does not say it
    public: bool = False  # the owner knows that everybody will be able to read it
    retry_for: float = 1800.0  # seconds after which a service that keeps failing is given up (#176)


class Migration(ABC):
    """One way from here to a target. `carry` and `switch` look at what is there already: they may be run again after a failure."""
    new_conversation = False  # the agent cannot go on with its conversation afterwards

    def __init__(self, project: Project, target: str, options: Options, record: Record):
        self.project, self.target, self.options, self.record = project, target, options, record

    @abstractmethod
    def plan(self) -> list[str]:
        """What comes along, what does not, and every command that needs root, as lines to show. Empty when there is nothing to do; PartError when it
        cannot be done. Changes nothing."""

    @abstractmethod
    def carry(self) -> None:
        """Copy, and verify the copy. The project is still what it was. PartError when it fails."""

    @abstractmethod
    def switch(self) -> Project:
        """The small last step. The project afterwards, which may be in another folder."""

    def note(self, key: str, value: str) -> None:
        """Remember how far it got, now."""
        self.record.done[key] = value
        self.record.save(self.project.path)
