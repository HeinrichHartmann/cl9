"""Isolation by nono (ADR 0021): the same user, but writing only in the project. It prevents accidents, not sabotage: the rules
are a plain nono file in the project, which the agent may edit too. What counts is the copy the owner last agreed to.

cl9 does not judge the rules: whether they work, on this system too, nono says itself in a dry run."""

from __future__ import annotations

import difflib
import json
import os
from collections.abc import Sequence
from importlib import resources
from pathlib import Path

from .. import env
from ..parts import AGREED, Difference, Isolation, PartError
from . import nono_gate
from .process import capture, found

RULES = Path(".cl9/nono.json")
MARK = "NONO_CAP_FILE"  # nono sets it for what it runs
PRESETS = resources.files("cl9").joinpath("nono")  # files to start from
DEFAULT = "project"


def _lines(rules: str) -> list[str]:
    """One value on each line, however the file is laid out: only what the rules say is a change."""
    try:
        return json.dumps(json.loads(rules), indent=2).splitlines()
    except ValueError:  # comments, or a mistake
        return rules.splitlines()


class Nono(Isolation):
    _shown = ""  # the rules as `pending` last showed them

    def diff(self) -> list[Difference]:
        if self.inside():
            return []
        if why := self._missing():
            return [Difference("error", why)]
        rules = self.project.path / RULES
        if not rules.exists():
            return [Difference("warn", f"{RULES} missing")]
        out = [Difference("error", why)] if (why := self._refused(rules)) else []
        if self.pending():
            out.append(Difference("warn", f"{RULES} has changed: `cl9 doctor --fix --yes` shows what, and asks; until then the rules from before apply"))
        if not nono_gate.launcher_current():
            out.append(Difference("warn", f"the launcher {nono_gate.launcher()} is out of date: `cl9 doctor --fix`"))
        if self._outdated():
            out.append(Difference("warn", f"the rule for `cl9-gate` in {AGREED} is out of date: `cl9 doctor --fix`"))
        return out

    def fix(self) -> None:
        """Write the preset when there are no rules; the owner's rules are never touched. The gate's rule in the agreed copy is
        cl9's own and kept current (ADR 0032 §4)."""
        rules, agreed = self.project.path / RULES, self.project.path / AGREED
        if self.inside():
            return
        nono_gate.write_launcher()
        if rules.exists():
            if new := self._outdated():
                print(f"  write {AGREED}: the rule for `cl9-gate`; it applies from the next start")
                agreed.write_text(new)
            return
        text = self._preset()
        print(f"  write {RULES}: nono's rules for this project, yours to edit")
        rules.parent.mkdir(parents=True, exist_ok=True)
        rules.write_text(text)
        if not agreed.exists():
            agreed.write_text(nono_gate.add(text, self.project))

    def help(self) -> str:
        return ("- To reach another project from the sandbox: `cl9-gate send PROJECT TEXT`, `cl9-gate task PROJECT TITLE [-d TEXT]`, "
                "`cl9-gate reply ID`; `cl9-gate list` says who is there (`cl9-gate` lists them all).\n"
                f"- You run inside nono: by default you can write in this folder, not elsewhere. The sandbox guards against accidents; it does not take "
                f"away your agency. Your rules are in `{RULES}`, and they are yours to shape: when your work needs more (installing a tool on this "
                "machine, reading or tending other projects), find what is refused with `nono why`, add the narrowest grant that does the job to that "
                "file, tell the owner what and why, and ask for `cl9 doctor --fix --yes` and a restart. Do not work around it in the meantime.")

    def argv(self, command: Sequence[str]) -> list[str]:
        if self.inside():
            return [*command]
        if why := self._missing():
            raise PartError(why)
        agreed = self.project.path / AGREED
        if not agreed.exists():
            raise PartError(f"no rules for nono were agreed to yet: `cl9 doctor --fix --yes` ({RULES})")
        if why := self._refused(agreed):
            raise PartError(why)
        nono_gate.write_launcher()  # the rule pins it; unchanged, it is left alone
        return [*self._nono(agreed), "--", *command]

    def inside(self) -> bool:
        return MARK in os.environ

    def pending(self) -> list[str]:
        rules, agreed = self.project.path / RULES, self.project.path / AGREED
        if self.inside() or not rules.exists():
            return []
        self._shown = rules.read_text()
        old = _lines(nono_gate.remove(agreed.read_text())) if agreed.exists() else []
        return [ln for ln in difflib.ndiff(old, _lines(nono_gate.remove(self._shown))) if ln[0] in "+-" and ln[1:].strip()]

    def moves(self) -> bool:
        return False

    def leave(self, to: Path) -> list[str]:
        return []

    def apply(self) -> Path:
        nono_gate.write_launcher()
        if self._shown:
            (self.project.path / AGREED).write_text(nono_gate.add(self._shown, self.project))
        return self.project.path

    def trusts_env(self) -> bool:
        return self.inside()

    def _outdated(self) -> str:
        """What the agreed rules should say when the gate's rule in them is not current; else empty."""
        agreed = self.project.path / AGREED
        if not agreed.exists():
            return ""
        text = agreed.read_text()
        new = nono_gate.add(text, self.project)
        return "" if _lines(new) == _lines(text) else new

    def _preset(self) -> str:
        name = self.project.spec.isolation_preset or DEFAULT
        there = {p.name.removesuffix(".json"): p for p in PRESETS.iterdir() if p.name.endswith(".json")}
        if name not in there:
            raise PartError(f"unknown [spec.isolation] preset {name!r}; there are: {', '.join(sorted(there))}")
        return there[name].read_text()

    @staticmethod
    def _nono(rules: Path, *options: str) -> list[str]:
        return [env.nono(), "-s", "run", *options, "--profile", str(rules), "--allow-cwd"]

    @staticmethod
    def _missing() -> str:
        """The host provides nono on PATH; cl9 does not install it, and mise is not asked for it."""
        return "" if found(env.nono(), os.environ) else "nono is not installed: the host has to provide `nono` on PATH (https://nono.sh)"

    def _refused(self, rules: Path) -> str:
        """Why nono would not start with these rules here; empty when it would."""
        r = capture([*self._nono(rules, "--dry-run"), "--", "true"], cwd=self.project.path)
        if r.returncode == 0:
            return ""
        said = next((ln.strip() for ln in r.stderr.splitlines() if ln.startswith("nono:")), f"nono: exit {r.returncode}")
        return f"{rules.relative_to(self.project.path)}: {said}" + (" (`nono pull NAME` gets it)" if "Profile not found" in said else "")
