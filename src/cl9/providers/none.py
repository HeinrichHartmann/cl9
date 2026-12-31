"""Nothing is a provider too (ADR 0016): it has nothing, differs in nothing and fixes nothing."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from ..parts import (
    AGREED,
    NO_SECRETS,
    Agent,
    Comment,
    Difference,
    Isolation,
    PartError,
    Running,
    Screen,
    ScreenError,
    Secrets,
    Snapshot,
    SnapshotRow,
    Takeover,
    Task,
    TaskRow,
    Tasks,
)
from . import account

NO_SNAPSHOT = ('this project has no snapshots: add [snapshot] with provider = "restic" and location = "..." to cl9.toml')


class NoSnapshot(Snapshot):
    taken = False

    def diff(self) -> list[Difference]:
        return []

    def fix(self) -> None: ...

    def help(self) -> str:
        return ""

    def create(self, paths: Mapping[str, Path | str], exclude: Sequence[str], agree: Callable[[int], None]) -> SnapshotRow:
        raise PartError(NO_SNAPSHOT)

    def list(self) -> Sequence[SnapshotRow]:
        raise PartError(NO_SNAPSHOT)

    def tag_exported(self, id: str) -> SnapshotRow:
        raise PartError(NO_SNAPSHOT)

    def untag_exported(self, id: str) -> SnapshotRow:
        raise PartError(NO_SNAPSHOT)

    def restore(self, id: str, target: Path) -> None:
        raise PartError(NO_SNAPSHOT)

    def drop(self, id: str) -> None:
        raise PartError(NO_SNAPSHOT)


class NoTasks(Tasks):
    def diff(self) -> list[Difference]:
        return []

    def fix(self) -> None: ...

    def help(self) -> str:
        return "- Tasks: none managed by cl9."

    def get(self, id: str) -> Task:
        raise KeyError(id)

    def comments(self, id: str) -> Sequence[Comment]:
        raise KeyError(id)

    def create(self, title: str, text: str, sender: str = "", public: bool = False) -> str:
        raise PartError("This project has no task provider.")

    def list(self, everything: bool = False) -> list[TaskRow]:
        if everything:  # for a migration, which counts them: there never were any
            return []
        raise PartError("This project has no task provider.")

    def check_take(self, tasks: Sequence[tuple[Task, Sequence[Comment]]]) -> Takeover:
        raise PartError("This project has no task provider.")

    def take(self, tasks: Sequence[tuple[Task, Sequence[Comment]]], done: Mapping[str, str], note: Callable[[str, str], None], public: bool = False) -> None:
        raise PartError("This project has no task provider.")


class NoIsolation(Isolation):
    """The project runs as whoever runs cl9. A project that has a user of its own does not get out by changing its manifest."""

    def diff(self) -> list[Difference]:
        return [Difference("error", why)] if (why := self._leaving()) else []

    def fix(self) -> None:
        if why := self._foreign():
            raise PartError(why)

    def help(self) -> str:
        return ""

    def argv(self, command: Sequence[str]) -> list[str]:
        if why := self._leaving():
            raise PartError(why)
        return [*command]

    def inside(self) -> bool:
        return False

    def pending(self) -> list[str]:
        return ["- all rules: the project would run without isolation"] if (self.project.path / AGREED).exists() else []

    def moves(self) -> bool:
        return False

    def bound(self) -> str:
        return self._foreign()

    def leave(self, to: Path) -> list[str]:
        return []

    def apply(self) -> Path:
        (self.project.path / AGREED).unlink(missing_ok=True)
        return self.project.path

    def trusts_env(self) -> bool:
        return not self._foreign()

    def _leaving(self) -> str:
        if self.pending():
            return "the project ran isolated, and its manifest asks for no isolation now: `cl9 doctor --fix --yes` asks whether to go on without"
        return self._foreign()

    def _foreign(self) -> str:
        user = account.other(self.project.path)
        return (f"the project belongs to the user {user}, but the manifest asks for no isolation: `cl9 migrate isolation none --to PATH` brings it "
                "back to you, or set [isolation] provider = \"unix-user\"") if user else ""


class UnknownIsolation(NoIsolation):
    """The manifest asks for something this cl9 does not know. Nothing starts: it would have less isolation than meant."""

    def _foreign(self) -> str:
        return "the manifest asks for an isolation this cl9 does not have, nothing is started or changed"

    def pending(self) -> list[str]:
        return []


class BrokenNode(UnknownIsolation):
    """The project leaves its isolation to the node, and the node's file cannot be read."""

    def _foreign(self) -> str:
        return f"nothing is started or changed: {self.project.node.problem}"


class NoSecrets(Secrets):
    """Also for a provider this cl9 does not have: nothing is read, set or touched."""

    def diff(self) -> list[Difference]:
        return []

    def fix(self) -> None: ...

    def help(self) -> str:
        return ""

    def names(self) -> list[str] | None:
        return None

    def argv(self, command: Sequence[str]) -> list[str]:
        return [*command]

    def get(self, name: str) -> int:
        raise PartError(NO_SECRETS)

    def set(self, name: str, value: str) -> None:
        raise PartError(NO_SECRETS)


class NoScreen(Screen):
    def diff(self) -> list[Difference]:
        return []

    def fix(self) -> None: ...

    def help(self) -> str:
        return ""

    def run(self, command: Sequence[str]) -> None:
        raise ScreenError("no screen manager configured")

    def close(self, terminal: str) -> None:
        raise ScreenError("no screen manager configured")

    def send(self, terminal: str, text: str) -> None:
        raise ScreenError("no screen manager configured")

    def terminals(self) -> list[str]:
        return []


class UnknownAgent(Agent):
    """The manifest asks for an agent this cl9 does not have."""

    def diff(self) -> list[Difference]:
        return []

    def fix(self) -> None: ...

    def help(self) -> str:
        return ""

    def status(self) -> Running | None:
        return None

    def start(self) -> None:
        self.command()

    def stop(self) -> None: ...

    def outdated(self) -> bool:
        return False

    def memory(self) -> Mapping[str, Path] | None:
        return None

    def here(self) -> str:
        return ""

    def place(self, source: Path) -> None:
        raise PartError("the agent's provider is unknown to this cl9: its conversation is not carried")

    def command(self) -> list[str]:
        raise PartError(f"unknown agent provider {self.project.spec.agent.provider!r}")
