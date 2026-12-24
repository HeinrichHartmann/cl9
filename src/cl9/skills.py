"""Install the cl9 agent skill the openspec way.

The real copy lives in ~/.agents/skills/cl9 (read by OpenCode, Codex and other Agent Skills tools);
~/.claude/skills/cl9 is a relative symlink to it, because Claude Code only reads ~/.claude/skills.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from . import __version__, env

NAME = "cl9"


@dataclass
class Paths:
    home: Path

    @property
    def agents(self) -> Path:
        return self.home / ".agents" / "skills" / NAME

    @property
    def claude(self) -> Path:
        return self.home / ".claude" / "skills" / NAME


def rendered() -> str:
    return files("cl9").joinpath("skill/SKILL.md").read_text().replace("{version}", __version__)


def installed_version(path: Path) -> str | None:
    f = path / "SKILL.md"
    if not f.is_file():
        return None
    m = re.search(r'^\s*version:\s*"?([^"\n]+)"?', f.read_text(), re.MULTILINE)
    return m.group(1) if m else "?"


def install(home: Path | None = None) -> list[str]:
    p = Paths(home or env.skill_home())
    done = []
    p.agents.mkdir(parents=True, exist_ok=True)
    (p.agents / "SKILL.md").write_text(rendered())
    done.append(f"wrote   {p.agents / 'SKILL.md'} ({__version__})")
    p.claude.parent.mkdir(parents=True, exist_ok=True)
    target = os.path.relpath(p.agents, p.claude.parent)
    if p.claude.is_symlink() or p.claude.exists():
        if p.claude.is_symlink() and os.readlink(p.claude) == target:
            done.append(f"ok      {p.claude} -> {target}")
            return done
        if not p.claude.is_symlink():
            raise FileExistsError(f"{p.claude} exists and is not a symlink; move it away first")
        p.claude.unlink()
    p.claude.symlink_to(target)
    done.append(f"linked  {p.claude} -> {target}")
    return done


def status(home: Path | None = None) -> tuple[str, str]:
    """(severity, message) for doctor."""
    p = Paths(home or env.skill_home())
    v = installed_version(p.agents)
    if v is None:
        return "warn", f"skill not installed in {p.agents}"
    if not (p.claude.is_symlink() and p.claude.resolve() == p.agents.resolve()):
        return "warn", f"{p.claude} is not a link to {p.agents}"
    if v != __version__:
        return "warn", f"skill is {v}, cl9 is {__version__}"
    return "ok", f"skill {v} installed (~/.agents, linked from ~/.claude)"
