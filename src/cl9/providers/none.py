"""Nothing is a provider too (ADR 0016): it has nothing, differs in nothing and fixes nothing."""

from __future__ import annotations

from collections.abc import Sequence

from ..parts import (
    Comment,
    Difference,
    PartError,
    Screen,
    ScreenError,
    Task,
    TaskRow,
    Tasks,
)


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
