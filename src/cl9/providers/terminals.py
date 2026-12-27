"""What the screen managers have in common: a program that is told to run or type something."""

from __future__ import annotations

from ..parts import Difference, Screen, ScreenError
from .process import Timeout, capture

TIMEOUT = 10  # seconds to send: a screen manager that hangs must not hold up the daemon's round


class Terminals(Screen):
    """cl9 does not look at the screen yet, so there is nothing to compare (ADR 0015, step 3)."""

    def diff(self) -> list[Difference]:
        return []

    def fix(self) -> None: ...

    def help(self) -> str:
        return ""

    def _call(self, argv: list[str], input: str | None = None, timeout: float | None = None) -> tuple[bool, str]:
        """(it worked, what it said on stderr). A launch has no timeout: an agent that comes up late would be forgotten."""
        try:
            r = capture(argv, input=input, timeout=timeout)
        except OSError as e:
            raise ScreenError(f"cannot run {argv[0]}: {e}") from None
        except Timeout:  # it may have done its work all the same
            raise ScreenError(f"{argv[0]} did not answer within {timeout} s", reached=True) from None
        return r.returncode == 0, r.stderr.strip()

    def _launch(self, what: str, argv: list[str]) -> None:
        """Start the agent; a taken name gets the plain explanation."""
        ok, err = self._call(argv)
        if ok:
            return
        if any(w in err.lower() for w in ("duplicate", "already exists", "already in use")):
            raise ScreenError(f"a terminal cl9-{self.project.spec.id} is still open; resume the master session there or close it "
                              f"({what}: {err})")
        raise ScreenError(f"{what} failed: {err}")
