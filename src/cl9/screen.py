"""Screen-manager adapters: each is a thin CLI wrapper with `start(m, root)` and `send(terminal, text)`, where
`terminal` is the pane/terminal id recorded in `.cl9/master.pid`. Argv builders are separate so tests can assert them.
Only `send` types into a session."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from . import env
from .manifest import Manifest


class ScreenError(Exception):
    def __init__(self, msg: str, reached: bool = False):
        super().__init__(msg)
        self.reached = reached  # the text may already have reached the pane


def _run(argv: list[str], input: str | None = None) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(argv, capture_output=True, text=True, check=False, input=input)
    except OSError as e:
        raise ScreenError(f"cannot run {argv[0]}: {e}") from None


def _start_failed(what: str, stderr: str, m: Manifest) -> str:
    """The error for a failed launch; a taken name gets the plain explanation."""
    err = stderr.strip()
    if any(w in err.lower() for w in ("duplicate", "already exists", "already in use")):
        return (f"a terminal cl9-{m.id} is still open; resume the master session there or close it "
                f"({what}: {err})")
    return f"{what} failed: {err}"


class Tmux:
    @staticmethod
    def session(m: Manifest) -> str:
        return f"cl9-{m.id}"

    @staticmethod
    def argv(*args: str) -> list[str]:
        sock, conf = env.tmux_server(), env.tmux_conf()
        return ["tmux", *(["-f", conf] if conf else []), *(["-L", sock] if sock else []), *args]

    def start_argv(self, m: Manifest, root: Path, argv: list[str] | None = None) -> list[str]:
        return self.argv("new-session", "-d", "-s", self.session(m), "-c", str(root),
                         "--", *(argv or m.launch_argv(root)))

    def start(self, m: Manifest, root: Path, argv: list[str] | None = None) -> None:
        """Start the master; `argv` overrides the launch command (a fresh session with its id)."""
        r = _run(self.start_argv(m, root, argv))
        if r.returncode != 0:
            raise ScreenError(_start_failed("tmux new-session", r.stderr, m))

    def send_argvs(self, pane: str) -> list[list[str]]:
        """load-buffer (text on stdin), paste as one bracketed paste and delete the buffer, then Enter."""
        buf = f"cl9-send-{os.getpid()}"  # per sending process: concurrent sends never share a buffer
        return [self.argv("load-buffer", "-b", buf, "-"), self.argv("paste-buffer", "-b", buf, "-p", "-d", "-t", pane),
                self.argv("send-keys", "-t", pane, "Enter")]

    def send(self, pane: str, text: str) -> None:
        for i, argv in enumerate(self.send_argvs(pane)):
            r = _run(argv, text if i == 0 else None)
            if r.returncode != 0:
                raise ScreenError(f"tmux send step {i + 1} of 3 failed: {r.stderr.strip()}", reached=i >= 2)


class Herdr:
    @staticmethod
    def space(m: Manifest) -> str:
        """`[screen] space`, else a slug of the project name (lowercase, [a-z0-9-])."""
        return m.screen_space or re.sub(r"[^a-z0-9]+", "-", m.name.lower()).strip("-") or "cl9"

    def start_argv(self, m: Manifest, root: Path, argv: list[str] | None = None) -> list[str]:
        space = self.space(m)
        return [env.hc(), "run", "--bg", "--no-parent", "--outlive-parent", "--keep", "--name", f"cl9-{m.id}",
                "--cwd", str(root), "--label", f"cl9.project={m.uuid}",
                "--label", f"herdr.space={space}", "--label", f"herdr.tab={space}-master", "--", *(argv or m.launch_argv(root))]

    def start(self, m: Manifest, root: Path, argv: list[str] | None = None) -> None:
        r = _run(self.start_argv(m, root, argv))
        if r.returncode != 0:
            raise ScreenError(_start_failed("hc run", r.stderr, m))

    def send_argv(self, terminal: str, text: str) -> list[str]:
        return [env.hc(), "send", terminal, text]

    def send(self, terminal: str, text: str) -> None:
        """`hc send` pastes the text and presses enter itself."""
        r = _run(self.send_argv(terminal, text))
        if r.returncode != 0:
            raise ScreenError(f"hc send failed: {r.stderr.strip()}")


def adapter(m: Manifest) -> Tmux | Herdr | None:
    """The adapter of `[screen] manager`; None for none, missing or unknown."""
    return Tmux() if m.screen_manager == "tmux" else Herdr() if m.screen_manager == "herdr" else None


def for_terminal(terminal: str) -> tuple[Tmux | Herdr, str] | None:
    """(adapter, id) for a `master.pid` terminal (`tmux:<pane>`, `herdr:<id>`); None for `-` or unknown."""
    kind, _, ident = terminal.partition(":")
    if not ident:
        return None
    return (Tmux(), ident) if kind == "tmux" else (Herdr(), ident) if kind == "herdr" else None
