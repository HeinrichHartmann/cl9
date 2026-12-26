"""Nothing is a provider too (ADR 0016): it has nothing, plans nothing and says so."""

from __future__ import annotations

from collections.abc import Callable

from ..parts import Findings, Plan, Rows, Screen, ScreenError, Tasks, TasksError


class NoTasks(Tasks):
    def status(self) -> None:
        return None

    def check(self) -> Findings:
        return []

    def plan(self) -> Plan:
        return []

    def brief(self) -> str:
        return "- Tasks: none managed by cl9."

    def list(self) -> Rows:
        raise TasksError("This project has no task provider.", "none")

    def comments(self, task: str, listed: Callable[[], Rows]) -> Rows:
        raise KeyError(task)

    def signature(self) -> bytes:
        return b""


class NoScreen(Screen):
    def status(self) -> None:
        return None

    def check(self) -> Findings:
        return []

    def plan(self) -> Plan:
        return []

    def brief(self) -> str:
        return ""

    def require(self) -> None:
        raise ScreenError("no screen manager configured")

    def run(self, argv: list[str]) -> None:
        self.require()

    def send(self, terminal: str, text: str) -> None:
        self.require()
