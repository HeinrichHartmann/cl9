"""The project's environment from mise (ADR 0022): tools and variables in one place. mise also supplies what cl9's parts need;
which mise tool has which program is known only here."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence

from .. import env
from ..parts import Difference, Environment, Home, Missing, PartError
from .process import attach, capture, found

TOOLS = {"claude": "claude", "cl9": "pipx:HeinrichHartmann/cl9", "bd": "github:gastownhall/beads", "gh": "gh", "opencode": "opencode"}
CONFIG = ".config/mise/conf.d/cl9.toml"  # in the home of a project user
INSTALL = "curl https://mise.run | sh"


class Mise(Environment):
    _vars: Mapping[str, str] | None = None

    def diff(self) -> list[Difference]:
        if not found(env.mise(), os.environ):
            return [Difference("error", f"mise is not installed: {INSTALL}")]
        return [Difference("error", f"`{n}` is not installed, and mise has no tool for it here: the host has to provide it")
                for n in self.project.needs() if not self.has(n)]

    def fix(self) -> None:
        """Nothing: tools are installed when they are needed (`ready`)."""

    def help(self) -> str:
        return "- Tools: mise. A tool this project needs goes into `mise.toml`; it is installed at the next start, or now with `mise install`."

    def home(self, home: Home) -> list[Missing]:
        """What the parts need, in the user's own mise file: the repository's is not cl9's to change."""
        q = json.dumps
        text = ("# written by cl9: what it needs to work for this project\n[settings]\n"
                f"trusted_config_paths = [{q(str(home.project))}]\n\n[tools]\n"
                + "".join(f"{q(TOOLS[n])} = \"latest\"\n" for n in self.project.needs() if n in TOOLS))
        return [] if home.read(CONFIG) == text else [home.write(CONFIG, text, "the tools cl9 needs, and trust in the project's mise files")]

    def has(self, program: str) -> bool:
        return program in TOOLS and not self.project.isolation.trusts_env() or found(program, self.vars())

    def ready(self) -> None:
        """Install what is declared and missing, then look for each program."""
        if not found(env.mise(), os.environ):
            raise PartError(f"mise is not installed: {INSTALL}")
        r = capture([env.mise(), "install", "--yes"], cwd=self.project.path)
        if r.returncode != 0:
            raise PartError(f"mise install failed: {self._said(r.stderr)}")
        needs = self.project.needs()
        r = capture(self.argv(["sh", "-c", 'for p; do command -v "$p" >/dev/null || echo "$p"; done', "sh", *needs]), cwd=self.project.path)
        if r.returncode != 0:
            raise PartError(f"mise exec failed: {self._said(r.stderr)}")
        if missing := r.stdout.split():
            raise PartError(f"not in the project's environment: {', '.join(missing)}; `cl9 doctor --fix --yes`, or add it to mise.toml")

    def vars(self) -> Mapping[str, str]:
        if self._vars is None:
            self._vars = {**os.environ}
            if self.project.isolation.trusts_env() and found(env.mise(), os.environ):
                r = capture([env.mise(), "env", "--json"], cwd=self.project.path)
                if r.returncode == 0 and r.stdout.strip():
                    self._vars = {**self._vars, **json.loads(r.stdout)}
        return self._vars

    def argv(self, command: Sequence[str]) -> list[str]:
        return [env.mise(), "exec", "--", *command]

    def run(self, command: Sequence[str]) -> int:
        self.ready()
        return attach(self.project.isolation.argv(self.argv(command)), self.project.path, os.environ)

    @staticmethod
    def _said(err: str) -> str:
        lines = [ln.strip() for ln in err.splitlines() if "ERROR" in ln and "Run with --verbose" not in ln and "ERROR Version" not in ln]
        return "; ".join(lines[:3]) or err.strip()[-300:] or "no message"
