"""Isolation by nono (ADR 0021): the same user, but writing only in the project. It prevents accidents, not sabotage: the rules
are a plain nono file in the project, which the agent may edit too. What counts is the copy the owner last agreed to."""

from __future__ import annotations

import difflib
import os
import sys
from collections.abc import Callable, Sequence
from importlib import resources
from pathlib import Path

from .. import env
from ..parts import Difference, Isolation, PartError
from .process import capture, found

RULES = Path(".cl9/nono.json")
APPROVED = Path(".cl9/nono.approved.json")
PACK = "nolabs-ai/claude"
MARK = "NONO_CAP_FILE"  # nono sets it for what it runs


def shipped(name: str) -> str:
    return resources.files("cl9").joinpath(f"nono/{name}.json").read_text()


class Nono(Isolation):
    """Writes in the project, reads the project and the tools."""
    _flavour = "nono"

    def diff(self) -> list[Difference]:
        if self.inside():
            return []
        if why := self._impossible():
            return [Difference("error", why)]
        rules = self.project.path / RULES
        if not rules.exists():
            return [Difference("warn", f"{RULES} missing")]
        out = []
        r = capture([env.nono(), "profile", "validate", str(rules)])
        if r.returncode != 0:
            out.append(Difference("error", f"{RULES} is not valid: `nono profile validate {RULES}`"))
        if self.waiting():
            out.append(Difference("warn", f"{RULES} has changed: `cl9 start` on a terminal shows what, and asks"))
        if self._is_other_default(rules.read_text()):
            out.append(Difference("warn", f"{RULES} is the default of another provider than {self._flavour}"))
        return out

    def fix(self) -> None:
        """Write the default once. A file somebody has edited is never touched."""
        rules, approved = self.project.path / RULES, self.project.path / APPROVED
        if self.inside():
            return
        if why := self._impossible():
            raise PartError(why)
        if not rules.exists() or self._is_other_default(rules.read_text()):
            print(f"  write {RULES}: nono's rules for this project, yours to edit")
            rules.parent.mkdir(parents=True, exist_ok=True)
            new = not rules.exists() and not approved.exists()
            rules.write_text(shipped(self._flavour))
            if new:
                approved.write_text(shipped(self._flavour))

    def help(self) -> str:
        return (f"- You run inside nono: you can write in this folder, not elsewhere. Your rules are in `{RULES}`. When something is refused, look "
                "with `nono why`; for more access, agree on it with the owner, edit that file and ask for a restart. Do not work around it.")

    def argv(self, command: Sequence[str]) -> list[str]:
        if self.inside():
            return [*command]
        if why := self._impossible():
            raise PartError(why)
        approved = self.project.path / APPROVED
        if not approved.exists():
            raise PartError(f"no rules for nono were agreed to yet: `cl9 doctor --fix`, then `cl9 start` on a terminal ({RULES})")
        return [env.nono(), "-s", "run", "--profile", str(approved), "--allow-cwd", "--", *command]

    def inside(self) -> bool:
        return MARK in os.environ

    def settle(self, approve: Callable[[list[str]], bool]) -> Path:
        return self.project.path

    def waiting(self) -> list[str]:
        rules, approved = self.project.path / RULES, self.project.path / APPROVED
        if self.inside() or not rules.exists():
            return []
        old = approved.read_text().splitlines() if approved.exists() else []
        return [ln for ln in difflib.ndiff(old, rules.read_text().splitlines()) if ln[0] in "+-" and ln[1:].strip()]

    def agree(self) -> None:
        (self.project.path / APPROVED).write_text((self.project.path / RULES).read_text())

    def _impossible(self) -> str:
        if not found(env.nono(), os.environ):
            return "nono is not installed: https://nono.sh"
        if capture([env.nono(), "profile", "show", PACK]).returncode != 0:
            return f"nono has no profile {PACK} yet: `nono pull {PACK}`"
        return ""

    def _is_other_default(self, text: str) -> bool:
        return text in {shipped(c._flavour) for c in (Nono, NonoGlobalRead)} - {shipped(self._flavour)}


class NonoGlobalRead(Nono):
    """Writes in the project, reads everything."""
    _flavour = "nono-global-read"

    def _impossible(self) -> str:
        if sys.platform != "darwin":
            return "`nono-global-read` works only on macOS, where nono can open a folder and still close parts of it; use `nono` or `unix-user`"
        return super()._impossible()
