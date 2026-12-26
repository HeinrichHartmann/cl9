"""The agent in OpenCode."""

from __future__ import annotations

import shlex

from .claude import ClaudeCode


class OpenCode(ClaudeCode):
    """Only its command line is its own. cl9 has no status hook for OpenCode; the folder gets the one for Claude Code like
    every other, which records nothing about an OpenCode session."""

    def resume_argv(self, session: str, extra: str = "") -> list[str]:
        return ["opencode", "--session", session, *shlex.split(extra)]

    def start(self) -> None:
        """OpenCode takes no id for a new session, so a fresh one stays unrecorded."""
        self.project.screen.require()
        self._launch(self.launch_argv())
