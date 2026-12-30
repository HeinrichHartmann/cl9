"""What both environments do about credentials (ADR 0023): a part says that it needs one, for what; here is known how it is provided.

Today every kind is an entry in the secrets provider that somebody has put there. A kind that can be made, such as a GitHub token through an
App (#62), gets its maker here; the parts that need it do not change."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import urlencode

from ..parts import Credential, Difference, Environment


@dataclass(frozen=True)
class Kind:
    variable: str  # where the tools look for it
    entry: str  # its name in the secrets provider


KINDS = {"github": Kind("GH_TOKEN", "github/token")}


def how_to_get(c: Credential) -> str:
    """For a person. The link fills in everything but the repository, which GitHub lets nobody preset."""
    owner, _, name = c.scope.partition("/")
    return f"A fine-grained GitHub token for only {c.scope}: https://github.com/settings/personal-access-tokens/new?" + urlencode({
        "name": f"cl9 {name}"[:40], "description": f"cl9 agent of {c.scope}", "target_name": owner, "expires_in": 365,
        "contents": "write", "issues": "write", "pull_requests": "write", "actions": "read"})


class Supplied(Environment):
    def supply(self, command: Sequence[str]) -> list[str]:
        return self.argv(self.project.secrets.argv(command, self._variables()))

    def _variables(self) -> dict[str, str]:
        kinds = [KINDS[c.kind] for c in self.project.credentials()]
        return {k.variable: k.entry for k in kinds}

    def _lacking(self) -> list[Difference]:
        """Credentials the parts need and nobody has provided. Without a secrets provider the owner has decided to do without."""
        there = self.project.secrets.names()
        return [] if there is None else [
            Difference("warn", f"credential missing: {c.kind} for {c.scope}. {how_to_get(c)} . Then, in the project: `cl9 run -- gopass insert -f {KINDS[c.kind].entry}`")
            for c in self.project.credentials() if KINDS[c.kind].entry not in there]

    def _given(self) -> str:
        """For the agent's instructions."""
        if self.project.secrets.names() is None or not self.project.credentials():
            return ""
        given = ", ".join(f"`{KINDS[c.kind].variable}` ({c.kind}, for {c.scope} only)" for c in self.project.credentials())
        return f"- Credentials in your environment, when they were provided: {given}. When one is missing, ask the owner."
