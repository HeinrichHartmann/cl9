"""The project's environment from mise (ADR 0022): tools and variables in one place. mise also supplies what cl9's parts need;
which mise tool has which program is known only here."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence

from .. import __version__, env
from ..parts import Difference, Home, Missing, PartError
from .account import other as owned
from .process import attach, capture, found
from .supplied import Supplied

TOOLS = {"cl9": "pipx:HeinrichHartmann/cl9", "bd": "github:gastownhall/beads", "gh": "gh", "opencode": "opencode", "gopass": "gopass"}
# mise does not take a version younger than a day when asked for the latest: cl9 is asked for as the operator has it
VERSION = {"cl9": f"v{__version__}"}
CONFIG = ".config/mise/conf.d/cl9.toml"  # in the home of a project user
EVERYBODY = "/usr/local/bin:/usr/bin:/bin:/usr/local/share/mise/shims"
INSTALL = "curl https://mise.run | sh"


class Mise(Supplied):
    _vars: Mapping[str, str] | None = None

    def diff(self) -> list[Difference]:
        if not found(env.mise(), os.environ):
            return [Difference("error", f"mise is not installed: {INSTALL}")]
        return [Difference("error", f"`{n}` is not installed: the host has to provide it, for all users")
                for n in self.project.needs() if not self.has(n)] + self._lacking()

    def fix(self) -> None:
        """Nothing: tools are installed when they are needed (`ready`)."""

    def help(self) -> str:
        return ("- Tools: mise. A tool this project needs goes into `mise.toml`; it is installed at the next start, or now with `mise install`."
                + (f"\n{given}" if (given := self._given()) else ""))

    def home(self, home: Home) -> list[Missing]:
        """What the parts need, in the user's own mise file: the repository's is not cl9's to change."""
        q = json.dumps
        text = ("# written by cl9: what it needs to work for this project\n[settings]\n"
                f"trusted_config_paths = [{q(str(home.project))}]\n\n[tools]\n"
                + "".join(f"{q(TOOLS[n])} = {q(VERSION.get(n, 'latest'))}\n" for n in self.project.needs() if n in TOOLS))
        return [] if home.read(CONFIG) == text else [home.write(CONFIG, text, "the tools cl9 needs, and trust in the project's mise files")]

    def has(self, program: str) -> bool:
        if self.project.isolation.trusts_env():
            return found(program, self.vars())
        # another user's PATH; before there is that user, what is there for everybody
        look, home = ["sh", "-c", 'command -v "$0"', program], self.project.path
        theirs = ["env", "MISE_EXEC_AUTO_INSTALL=false", *self.argv(look)] if owned(home) else look
        return program in TOOLS or capture(theirs, cwd=home, env={"PATH": EVERYBODY}).returncode == 0

    def ready(self) -> None:
        self._install()
        self.project.secrets.ready()

    def _install(self) -> None:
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
            raise PartError(f"not in the project's environment: {', '.join(missing)}; `claude` and `git` come from the host, for all users; others from `cl9 doctor --fix --yes` or mise.toml")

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
        self._install()  # also with locked secrets: `gopass insert` works then
        return attach(self.project.isolation.argv(self.supply(command)), self.project.path, os.environ)

    @staticmethod
    def _said(err: str) -> str:
        lines = [ln.strip() for ln in err.splitlines() if "ERROR" in ln and "Run with --verbose" not in ln and "ERROR Version" not in ln]
        return "; ".join(lines[:3]) or err.strip()[-300:] or "no message"
