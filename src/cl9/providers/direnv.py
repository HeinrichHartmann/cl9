"""The project's environment from its `.envrc`, through direnv. Without the one or the other it is simply cl9's own."""

from __future__ import annotations

import json
import os
import re
import shutil
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from ..manifest import MANIFEST
from ..parts import Difference, PartError
from .process import attach, capture, found
from .supplied import Supplied

if TYPE_CHECKING:
    from ..project import Project


class Direnv(Supplied):
    def __init__(self, project: Project):
        super().__init__(project)
        self._loaded: dict[str, str] | None = None
        self._refused = ""  # why direnv did not load the .envrc

    def diff(self) -> list[Difference]:
        tools, env = self.project.spec.tools, self.vars()
        out = [Difference("warn", f"direnv did not load .envrc, so cl9's own environment is used: {self._refused}")] if self._refused else []
        if not tools:
            out.append(Difference("info", f"no CLI tools declared: list them under [tools] cli in {MANIFEST}"))
        elif missing := [t for t in tools if not found(t, env)]:
            out.append(Difference("error", f"not on PATH: {', '.join(missing)}: install or expose via .envrc"))
        return out + self._lacking()

    def fix(self) -> None:
        """Nothing: `.envrc` and the tools are the owner's."""

    def help(self) -> str:
        return self._given()

    def vars(self) -> Mapping[str, str]:
        if self._loaded is None:
            self._loaded = {**os.environ}
            if self._used() and self.project.isolation.trusts_env():
                r = capture(["direnv", "export", "json"], cwd=self.project.path)
                if r.returncode != 0:
                    self._refused = re.sub(r"\x1b\[[\d;]*m", "", r.stderr).strip().split("\n")[-1] or "it failed"
                for k, v in (json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {}).items():  # silent when it is loaded already
                    if v is None:
                        self._loaded.pop(k, None)
                    else:
                        self._loaded[k] = v
        return self._loaded

    def argv(self, command: Sequence[str]) -> list[str]:
        return [*(["direnv", "exec", str(self.project.path)] if self._used() else []), *command]

    def run(self, command: Sequence[str]) -> int:
        """PartError when direnv refuses the .envrc: the command never runs in another environment than it was meant for."""
        plain = self.supply(command)
        if (isolated := self.project.isolation.argv(plain)) != plain:
            return attach(isolated, self.project.path, os.environ)
        env = self.vars()
        if self._refused:
            raise PartError(f"direnv did not load .envrc, nothing ran: {self._refused}")
        return attach(self.project.secrets.argv(command, self._variables()), self.project.path, env)

    def has(self, program: str) -> bool:
        return found(program, self.vars())

    def ready(self) -> None:
        """direnv loads the environment when the command starts. Without direnv it would start in another one than the project's."""
        if (self.project.path / ".envrc").exists() and shutil.which("direnv") is None:
            raise PartError("the project has an .envrc, but direnv is not installed")
        self.project.secrets.ready()

    def _used(self) -> bool:
        return (self.project.path / ".envrc").exists() and shutil.which("direnv") is not None
