"""Nothing is a provider too (ADR 0016): it has nothing, differs in nothing and fixes nothing."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from ..parts import (
    Comment,
    Difference,
    Isolation,
    PartError,
    Screen,
    ScreenError,
    Task,
    TaskRow,
    Tasks,
)
from . import account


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

    def list(self) -> list[TaskRow]:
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

    def settle(self, approve: Callable[[list[str]], bool]) -> Path:
        return self.project.path

    def waiting(self) -> list[str]:
        return ["- nono: the project would run without isolation"] if self._agreed().exists() else []

    def agree(self) -> None:
        self._agreed().unlink(missing_ok=True)

    def _agreed(self) -> Path:
        return self.project.path / ".cl9/nono.approved.json"

    def _leaving(self) -> str:
        if self.waiting():
            return "the project ran inside nono, and the manifest asks for no isolation now: `cl9 start` on a terminal asks whether to go on without"
        return self._foreign()

    def _foreign(self) -> str:
        user = account.other(self.project.path)
        return f"the project belongs to the user {user}, but the manifest asks for no isolation: set [isolation] provider = \"unix-user\"" if user else ""


class UnknownIsolation(NoIsolation):
    """The manifest asks for something this cl9 does not know. Nothing starts: it would have less isolation than meant."""

    def _foreign(self) -> str:
        return "the manifest asks for an isolation this cl9 does not have, nothing is started or changed"

    def waiting(self) -> list[str]:
        return []


class NoScreen(Screen):
    def diff(self) -> list[Difference]:
        return []

    def fix(self) -> None: ...

    def help(self) -> str:
        return ""

    def run(self, command: Sequence[str]) -> None:
        raise ScreenError("no screen manager configured")

    def send(self, terminal: str, text: str) -> None:
        raise ScreenError("no screen manager configured")
