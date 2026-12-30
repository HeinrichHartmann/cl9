"""The screen in Herdr, through its CLI `hc`. Argv builders are separate so tests can assert them."""

from __future__ import annotations

import re
from collections.abc import Sequence

from .. import env
from ..parts import ScreenError
from .terminals import TIMEOUT, Terminals


class Herdr(Terminals):
    def _space(self) -> str:
        """`[screen] space`, else a slug of the project name (lowercase, [a-z0-9-])."""
        spec = self.project.spec
        return spec.screen_space or re.sub(r"[^a-z0-9]+", "-", spec.name.lower()).strip("-") or "cl9"

    def _run_argv(self, command: Sequence[str]) -> list[str]:
        spec, space = self.project.spec, self._space()
        return [env.hc(), "run", "--bg", "--no-parent", "--outlive-parent", "--keep", "--name", f"cl9-{spec.id}",
                "--cwd", str(self.project.path), "--label", f"cl9.project={spec.uuid}",
                "--label", f"herdr.space={space}", "--label", f"herdr.tab={space}-master", "--", *command]

    def run(self, command: Sequence[str]) -> None:
        self._launch("hc run", self._run_argv(command))

    def _send_argv(self, terminal: str, text: str) -> list[str]:
        return [env.hc(), "send", terminal, text]

    def close(self, terminal: str) -> None:
        ok, err = self._call([env.hc(), "kill", terminal], timeout=TIMEOUT)
        if not ok:
            raise ScreenError(f"hc kill failed: {err}")

    def send(self, terminal: str, text: str) -> None:
        """`hc send` pastes the text and presses enter itself."""
        ok, err = self._call(self._send_argv(terminal, text), timeout=TIMEOUT)
        if not ok:
            raise ScreenError(f"hc send failed: {err}")
