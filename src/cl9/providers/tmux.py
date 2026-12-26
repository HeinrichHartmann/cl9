"""The screen in tmux: one session for each project. Argv builders are separate so tests can assert them."""

from __future__ import annotations

import os

from .. import env
from ..parts import ScreenError
from .terminals import Terminals


class Tmux(Terminals):
    @staticmethod
    def argv(*args: str) -> list[str]:
        sock, conf = env.tmux_server(), env.tmux_conf()
        return ["tmux", *(["-f", conf] if conf else []), *(["-L", sock] if sock else []), *args]

    def run_argv(self, argv: list[str]) -> list[str]:
        return self.argv("new-session", "-d", "-s", f"cl9-{self.project.spec.id}", "-c", str(self.project.path), "--", *argv)

    def run(self, argv: list[str]) -> None:
        self.launch("tmux new-session", self.run_argv(argv))

    def send_argvs(self, pane: str) -> list[list[str]]:
        """load-buffer (text on stdin), paste as one bracketed paste and delete the buffer, then Enter."""
        buf = f"cl9-send-{os.getpid()}"  # per sending process: concurrent sends never share a buffer
        return [self.argv("load-buffer", "-b", buf, "-"), self.argv("paste-buffer", "-b", buf, "-p", "-d", "-t", pane),
                self.argv("send-keys", "-t", pane, "Enter")]

    def send(self, terminal: str, text: str) -> None:
        for i, argv in enumerate(self.send_argvs(terminal)):
            ok, err = self.call(argv, text if i == 0 else None)
            if not ok:
                raise ScreenError(f"tmux send step {i + 1} of 3 failed: {err}", reached=i >= 2)
