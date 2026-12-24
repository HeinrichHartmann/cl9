"""What cl9 knows about beads in a project (ADR 0002). Observed; changes go through actions."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import env
from .gitstate import git

INIT_ARGS = ["init", "--skip-agents", "--skip-hooks", "--non-interactive", "--quiet"]
HOOK_SUFFIXES = (".backup", ".old")


@dataclass
class BeadsState:
    store: bool
    hooks_path: str | None = None  # core.hooksPath if it points into .beads
    displaced: list[Path] = field(default_factory=list)  # hooks beads moved aside
    agents_blocks: list[str] = field(default_factory=list)  # BEGIN BEADS ... markers in briefs

    @classmethod
    def read(cls, root: Path) -> BeadsState:
        st = cls(store=(root / ".beads").is_dir())
        hp = git(root, "config", "--local", "--get", "core.hooksPath")
        if hp and ".beads" in Path(hp).parts:
            st.hooks_path = hp
            hdir = (root / hp) if not Path(hp).is_absolute() else Path(hp)
            if hdir.is_dir():
                st.displaced = sorted(p for p in hdir.iterdir() if p.suffix in HOOK_SUFFIXES)
        for name in ("AGENTS.md", "CLAUDE.md"):
            p = root / name
            if p.is_file() and not p.is_symlink():
                st.agents_blocks += [f"{name}: {m}" for m in re.findall(r"<!-- BEGIN (BEADS[^>]*?) -->", p.read_text())]
        return st


def available() -> bool:
    return shutil.which(env.bd()) is not None


def init_cmd() -> list[str]:
    return [env.bd(), *INIT_ARGS]


def init(root: Path) -> None:
    r = subprocess.run(init_cmd(), cwd=root, check=False, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"bd init failed: {(r.stderr or r.stdout).strip()}")
