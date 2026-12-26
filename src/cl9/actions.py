"""Plan/apply engine shared by `init` and `doctor --fix`.

Every change is an Action that is planned first and applied later. Safety rules:
- Creating new files is safe.
- Git is the safety net (ADR 0008): changes to tracked files show in `git diff` and are undone with git.
  The one file outside git's reach is the manifest; it is copied to `.cl9/local/backups/<ts>/` before a rewrite. No other backups.
- External commands (e.g. `bd init`) are marked so the plan shows them.
"""

from __future__ import annotations

import datetime as dt
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .manifest import LOCAL_DIR

# kind -> risk shown in plans
RISK = {
    "create": "new",
    "link": "new",
    "append": "modifies",
    "rewrite": "modifies",
    "move": "moves",
    "delete": "deletes",
    "git-config": "git config",
    "run": "runs external command",
    "skip": "",
}


@dataclass
class Action:
    kind: str
    path: str
    note: str = ""
    apply: Callable[[], object] | None = None
    backup: list[Path] = field(default_factory=list)  # the manifest, copied before it is rewritten
    repair: bool = False  # changes or removes what is there: only `doctor --fix` does it, `init` leaves it as it is

    @property
    def risk(self) -> str:
        return RISK.get(self.kind, self.kind)


def backup_dir(root: Path) -> Path:
    return root / LOCAL_DIR / "backups" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def execute(root: Path, actions: list[Action]) -> Path | None:
    """Apply actions in order. Returns the backup folder if anything was backed up."""
    bdir: Path | None = None
    for a in actions:
        if a.kind == "skip" or a.apply is None:
            continue
        if a.backup:
            bdir = bdir or backup_dir(root)
            for p in a.backup:
                dest = bdir / p.relative_to(root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest, follow_symlinks=False)
        a.apply()
    return bdir
