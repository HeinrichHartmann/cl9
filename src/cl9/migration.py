"""What a migration is (ADR 0027): a change that carries the project's data along. The runner is `migrate.py`; each migration has a module of its own.
(`migrations/` is something else: the upgrades from one standard to the next, ADR 0004.)"""

from __future__ import annotations

import contextlib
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
LOCK = Path(".cl9/migration.lock")  # held while the record is read and then changed


@contextlib.contextmanager
def locked(path: Path, wait: bool = True) -> Iterator[bool]:
    """A lock that is gone with the process. Without `wait`: False when somebody else has it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


@dataclass
class Record:
    """An unfinished migration, or where the project went. While it is there the agent does not start."""
    what: str
    target: str
    ran: bool = False  # the agent ran before: start it at the end
    moved: bool = False  # the project is not here any more: this folder is what was left behind
    done: dict[str, str] = field(default_factory=dict)  # how far it got, in the migration's own words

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
        os.replace(self._written(root), root / RECORD)

    def create(self, root: Path) -> None:
        """Like `save`, but only when there is none: of two that begin at once, one fails (FileExistsError)."""
        tmp = self._written(root)
        try:
            os.link(tmp, root / RECORD)
        finally:
            tmp.unlink()

    def _written(self, root: Path) -> Path:
        tmp = (root / RECORD).with_name(f".{RECORD.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2) + "\n")
        return tmp

    def remove(self, root: Path) -> None:
        (root / RECORD).unlink(missing_ok=True)

    def text(self) -> str:
        to = f" --to {shlex.quote(self.done['to'])}" if "to" in self.done else ""
        again = f"`cl9 migrate {self.what} {self.target}{to}`"
        if "arriving" in self.done:  # the copy at the target of a move
            return "arriving here by `cl9 migrate location`, which has not finished: run it again on the machine where it was typed"
        away = "elsewhere" in self.done  # typed on another machine: nothing to type here would go on with it
        elsewhere = "run it again on the machine where it was typed"
        if not self.moved:
            if self.what != "location":
                return f"unfinished: {again} goes on with it"
            if away:
                return f"unfinished move to another place: {elsewhere} (`--give-up` there ends it)"
            return f"unfinished: {again} goes on with it, `cl9 migrate location --give-up` gives it up"
        there = f"{self.target} on the machine where the move was typed" if away and not self.target.startswith("ssh://") else self.target
        rest = "" if self.what != "location" or "finished" in self.done else \
            f"; the move is not finished: {elsewhere}" if away else f"; {again} finishes the move"
        return f"this project has moved to {there}; what is here was left behind{rest}"


def hindrance(root: Path) -> str:
    """Why nothing of this project may be started or registered here now; empty when nothing speaks against it."""
    try:
        record = Record.load(root)
    except RuntimeError as e:
        return str(e)
    return record.text() if record else ""


@dataclass
class Options:
    to: Path | None = None  # where to, when the target does not say it
    public: bool = False  # the owner knows that everybody will be able to read it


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
    def switch(self) -> Project | None:
        """The small last step. The project afterwards, which may be in another folder; None when it is not on this machine any more: then
        `record.moved` is saved in the old folder, and the migration has done the rest itself."""

    def note(self, key: str, value: str) -> None:
        """Remember how far it got, now."""
        self.record.done[key] = value
        self.record.save(self.project.path)
