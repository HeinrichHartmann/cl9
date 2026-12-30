"""What the screen managers have in common: a program that is told to run or type something."""

from __future__ import annotations

import re

from ..parts import Difference, Screen, ScreenError
from .process import Timeout, capture

TIMEOUT = 10  # seconds to send: a screen manager that hangs must not hold up the daemon's round
NAME_LIMIT = 32  # Herdr's, which also allows only a-z 0-9 - _ (tmux refuses `.` and `:`)
NUMBERED = re.compile(r"cl9-\d+")  # what terminals were called before standard 5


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

    def _name(self) -> str:
        """`math-b0a1`: the project's name and the beginning of its uuid (ADR 0026)."""
        spec = self.project.spec
        tail = f"-{spec.uuid[:4]}"
        name = re.sub(r"[^a-z0-9_-]", "-", spec.name.lower()).lstrip("-") or "cl9"
        return name[:NAME_LIMIT - len(tail)] + tail

    def _ours(self, name: str) -> bool:
        """A terminal of this folder or project with this name is one cl9 has started for it: also under an earlier name of
        the project, and with a number from before standard 5."""
        uuid = self.project.spec.uuid
        return bool(NUMBERED.fullmatch(name) or uuid and name.endswith(f"-{uuid[:4]}"))

    def _open(self) -> list[str]:
        """The names of the terminals that are open for this project."""
        return []

    def _still_open(self, name: str, what: str) -> ScreenError:
        return ScreenError(f"a terminal {name} is still open; resume the master session there or close it ({what})")

    def _launch(self, what: str, argv: list[str]) -> None:
        """Start the agent, unless a terminal of the project is still open; a taken name gets the plain explanation."""
        if found := self._open():
            raise self._still_open(found[0], f"{what} not run")
        ok, err = self._call(argv)
        if ok:
            return
        if any(w in err.lower() for w in ("duplicate", "already exists", "already in use")):
            raise self._still_open(self._name(), f"{what}: {err}")
        raise ScreenError(f"{what} failed: {err}")
