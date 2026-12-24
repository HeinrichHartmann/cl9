"""Screen-manager adapters: each is a thin CLI wrapper with `running(m)`, `start(m, root)` (add-start) and
`send(m, text)` (add-send-msg). Argv builders are separate so tests can assert them. Only `send` types into a session."""

from __future__ import annotations

import json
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


class Tmux:
    @staticmethod
    def session(m: Manifest) -> str:
        return f"cl9-{m.id}"

    @staticmethod
    def argv(*args: str) -> list[str]:
        sock, conf = env.tmux_server(), env.tmux_conf()
        return ["tmux", *(["-f", conf] if conf else []), *(["-L", sock] if sock else []), *args]

    def running(self, m: Manifest) -> bool:
        # `=`: exact session name, not a prefix (cl9-1 vs cl9-10)
        return _run(self.argv("has-session", "-t", "=" + self.session(m))).returncode == 0

    def start_argv(self, m: Manifest, root: Path) -> list[str]:
        return self.argv("new-session", "-d", "-s", self.session(m), "-c", str(root), "-e", "CL9_MASTER=1", "--",
                         *m.launch_argv(root))

    def start(self, m: Manifest, root: Path) -> None:
        r = _run(self.start_argv(m, root))
        if r.returncode != 0:
            raise ScreenError(f"tmux new-session failed: {r.stderr.strip()}")

    def send_argvs(self, m: Manifest) -> list[list[str]]:
        """load-buffer (text on stdin), paste as one bracketed paste and delete the buffer, then Enter."""
        buf, target = self.session(m), "=" + self.session(m) + ":"  # exact session, its current pane
        return [self.argv("load-buffer", "-b", buf, "-"), self.argv("paste-buffer", "-b", buf, "-p", "-d", "-t", target),
                self.argv("send-keys", "-t", target, "Enter")]

    def send(self, m: Manifest, text: str) -> None:
        for i, argv in enumerate(self.send_argvs(m)):
            r = _run(argv, text if i == 0 else None)
            if r.returncode != 0:
                raise ScreenError(f"tmux send step {i + 1} of 3 failed: {r.stderr.strip()}", reached=i >= 2)


class Herdr:
    def ls_argv(self, m: Manifest) -> list[str]:
        return [env.hc(), "ls", "--json", "--label", f"cl9.project={m.uuid}"]

    @staticmethod
    def space(m: Manifest) -> str:
        """`[screen] space`, else a slug of the project name (lowercase, [a-z0-9-])."""
        return m.screen_space or re.sub(r"[^a-z0-9]+", "-", m.name.lower()).strip("-") or "cl9"

    def start_argv(self, m: Manifest, root: Path) -> list[str]:
        space = self.space(m)
        return [env.hc(), "run", "--bg", "--no-parent", "--outlive-parent", "--keep", "--name", f"cl9-{m.id}",
                "--cwd", str(root), "--label", f"cl9.project={m.uuid}",
                "--label", f"herdr.space={space}", "--label", f"herdr.tab={space}-master", "--", "env", "CL9_MASTER=1",
                *m.launch_argv(root)]

    @staticmethod
    def parse_ls(text: str) -> bool:
        """True when `hc ls --json` lists at least one terminal (a list, or an object holding one)."""
        try:
            data = json.loads(text)
        except ValueError:
            raise ScreenError("hc ls --json: unreadable output") from None
        if isinstance(data, dict):
            data = data.get("terminals", [])
        return bool(data)

    def running(self, m: Manifest) -> bool:
        r = _run(self.ls_argv(m))
        if r.returncode != 0:
            raise ScreenError(f"hc ls failed: {r.stderr.strip()}")
        return self.parse_ls(r.stdout)

    def start(self, m: Manifest, root: Path) -> None:
        r = _run(self.start_argv(m, root))
        if r.returncode != 0:
            raise ScreenError(f"hc run failed: {r.stderr.strip()}")

    def send_argv(self, m: Manifest, text: str) -> list[str]:
        return [env.hc(), "send", f"cl9-{m.id}", text]

    def send(self, m: Manifest, text: str) -> None:
        """`hc send` pastes the text and presses enter itself."""
        r = _run(self.send_argv(m, text))
        if r.returncode != 0:
            raise ScreenError(f"hc send failed: {r.stderr.strip()}")


def adapter(m: Manifest) -> Tmux | Herdr | None:
    """The adapter of `[screen] manager`; None for none, missing or unknown."""
    return Tmux() if m.screen_manager == "tmux" else Herdr() if m.screen_manager == "herdr" else None
