"""The screen in tmux: one session for each project. Argv builders are separate so tests can assert them."""

from __future__ import annotations

import os
from collections.abc import Sequence

from .. import env
from ..parts import ScreenError
from .process import Timeout, capture, found
from .terminals import TIMEOUT, Terminals


class Tmux(Terminals):
    @staticmethod
    def _argv(*args: str) -> list[str]:
        sock, conf = env.tmux_server(), env.tmux_conf()
        return ["tmux", *(["-f", conf] if conf else []), *(["-L", sock] if sock else []), *args]

    def _run_argv(self, command: Sequence[str]) -> list[str]:
        return self._argv("new-session", "-d", "-s", self._name(), "-c", str(self.project.path), "--", *command)

    def terminals(self) -> list[str]:
        """Sessions that were started in this folder. Without a server there is none."""
        try:
            r = capture(self._argv("-u", "list-sessions", "-F", "#{session_name} #{session_path}"), timeout=TIMEOUT)
        except OSError as e:
            raise ScreenError(f"cannot run tmux: {e}") from None
        except Timeout:
            raise ScreenError(f"tmux did not answer within {TIMEOUT} s") from None
        here = str(self.project.path.resolve())
        found = [line.partition(" ") for line in r.stdout.splitlines()] if r.returncode == 0 else []
        return [name for name, _, path in found if self._ours(name) and os.path.realpath(path) == here]

    def tools(self) -> dict[str, str | None]:
        return {"tmux": "" if found("tmux", os.environ) else None}

    def run(self, command: Sequence[str]) -> None:
        self._launch("tmux new-session", self._run_argv(command))

    def _send_argvs(self, pane: str) -> list[list[str]]:
        """load-buffer (text on stdin), paste as one bracketed paste and delete the buffer, then Enter."""
        buf = f"cl9-send-{os.getpid()}"  # per sending process: concurrent sends never share a buffer
        return [self._argv("load-buffer", "-b", buf, "-"), self._argv("paste-buffer", "-b", buf, "-p", "-d", "-t", pane),
                self._argv("send-keys", "-t", pane, "Enter")]

    def close(self, terminal: str) -> None:
        ok, err = self._call(self._argv("kill-pane", "-t", terminal), timeout=TIMEOUT)
        if not ok:
            raise ScreenError(f"tmux kill-pane failed: {err}")

    def send(self, terminal: str, text: str) -> None:
        for i, argv in enumerate(self._send_argvs(terminal)):
            ok, err = self._call(argv, text if i == 0 else None, TIMEOUT)
            if not ok:
                raise ScreenError(f"tmux send step {i + 1} of 3 failed: {err}", reached=i >= 2)
