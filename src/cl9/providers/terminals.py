"""What the screen managers have in common: a program that is told to run or type something."""

from __future__ import annotations

from ..parts import Findings, Plan, Screen, ScreenError
from .process import capture


class Terminals(Screen):
    def status(self) -> None:
        """cl9 does not look at the screen: whether the agent runs, and where, its hook records."""

    def check(self) -> Findings:
        return []

    def plan(self) -> Plan:
        return []

    def brief(self) -> str:
        return ""

    def call(self, argv: list[str], input: str | None = None) -> tuple[bool, str]:
        """(it worked, what it said on stderr)."""
        try:
            r = capture(argv, input=input)
        except OSError as e:
            raise ScreenError(f"cannot run {argv[0]}: {e}") from None
        return r.returncode == 0, r.stderr.strip()

    def launch(self, what: str, argv: list[str]) -> None:
        """Start the agent; a taken name gets the plain explanation."""
        ok, err = self.call(argv)
        if ok:
            return
        if any(w in err.lower() for w in ("duplicate", "already exists", "already in use")):
            raise ScreenError(f"a terminal cl9-{self.project.spec.id} is still open; resume the master session there or close it "
                              f"({what}: {err})")
        raise ScreenError(f"{what} failed: {err}")
