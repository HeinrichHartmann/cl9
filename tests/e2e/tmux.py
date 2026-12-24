"""A private, headless tmux server per test: unique socket, no user config. Killing it simulates a reboot."""

from __future__ import annotations

import subprocess
import time


class Tmux:
    def __init__(self, env: dict):
        self.socket = env["CL9_TMUX"]  # the sandbox's private server, the one `cl9 start` uses
        self.env = env

    def run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        r = subprocess.run(["tmux", "-L", self.socket, "-f", "/dev/null", *args], env=self.env,
                           capture_output=True, text=True, check=False)
        if check and r.returncode != 0:
            raise AssertionError(f"tmux {args} failed: {r.stderr}")
        return r

    def start(self, name: str, command: str, cwd=None) -> str:
        """A detached session running `command`; returns its pane id."""
        args = ["new-session", "-d", "-s", name, "-x", "120", "-y", "30", "-P", "-F", "#{pane_id}"]
        if cwd:
            args += ["-c", str(cwd)]
        return self.run(*args, command).stdout.strip()

    def panes(self) -> list[dict]:
        out = self.run("list-panes", "-a", "-F", "#{pane_id} #{@cl9_project} #{pane_current_command} #{pane_pid}",
                       check=False).stdout
        rows = (line.split(" ") for line in out.splitlines() if line)
        return [dict(zip(("id", "project", "command", "pid"), r, strict=False)) for r in rows]

    def capture(self, pane: str) -> str:
        return self.run("capture-pane", "-p", "-t", pane).stdout

    def wait_for_text(self, pane: str, text: str, timeout: float = 2.0) -> str:
        """Poll the pane; on timeout fail with what the pane shows."""
        end = time.monotonic() + timeout
        while True:
            screen = self.capture(pane)
            if text in screen:
                return screen
            if time.monotonic() > end:
                raise AssertionError(f"{text!r} not in pane {pane} after {timeout}s:\n{screen}")
            time.sleep(0.02)

    def send(self, pane: str, text: str) -> None:
        self.run("send-keys", "-t", pane, text, "Enter")

    def kill(self) -> None:
        self.run("kill-server", check=False)
