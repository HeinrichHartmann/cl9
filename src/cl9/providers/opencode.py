"""The agent in OpenCode."""

from __future__ import annotations

from .claude import ClaudeCode


class OpenCode(ClaudeCode):
    """cl9 has no status hook for OpenCode. The folder gets the one for Claude Code like every other; it records nothing
    about an OpenCode session."""

    def _resume(self, session: str) -> list[str]:
        return ["--session", session]

    def start(self) -> None:
        """OpenCode takes no id for a new conversation, so a fresh one stays unrecorded."""
        self.project.environment.ready()
        self._launch(self.command())

    def _came_up(self) -> None:
        """It has no hook, so there is nothing to wait for."""

    def here(self) -> str:
        return ""
