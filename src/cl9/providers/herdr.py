"""The screen in Herdr, through its CLI `hc`. Argv builders are separate so tests can assert them."""

from __future__ import annotations

import re

from .. import env
from ..parts import ScreenError
from .terminals import Terminals


class Herdr(Terminals):
    def space(self) -> str:
        """`[screen] space`, else a slug of the project name (lowercase, [a-z0-9-])."""
        spec = self.project.spec
        return spec.screen_space or re.sub(r"[^a-z0-9]+", "-", spec.name.lower()).strip("-") or "cl9"

    def run_argv(self, argv: list[str]) -> list[str]:
        spec, space = self.project.spec, self.space()
        return [env.hc(), "run", "--bg", "--no-parent", "--outlive-parent", "--keep", "--name", f"cl9-{spec.id}",
                "--cwd", str(self.project.path), "--label", f"cl9.project={spec.uuid}",
                "--label", f"herdr.space={space}", "--label", f"herdr.tab={space}-master", "--", *argv]

    def run(self, argv: list[str]) -> None:
        self.launch("hc run", self.run_argv(argv))

    def send_argv(self, terminal: str, text: str) -> list[str]:
        return [env.hc(), "send", terminal, text]

    def send(self, terminal: str, text: str) -> None:
        """`hc send` pastes the text and presses enter itself."""
        ok, err = self.call(self.send_argv(terminal, text))
        if not ok:
            raise ScreenError(f"hc send failed: {err}")
