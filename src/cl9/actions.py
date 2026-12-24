"""Plan/apply engine shared by `init` and `doctor --fix`.

Every change is an Action that is planned first and applied later. Safety rules:
- Creating new files is safe.
- Before an existing file is modified or moved, it is copied to `.cl9/local/backups/<ts>/`,
  because git may not exist or the file may not be tracked; the backup is the undo.
- Git config changes record the old value in the backup folder.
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
    "append": "modifies (backed up)",
    "rewrite": "modifies (backed up)",
    "move": "moves (backed up)",
    "git-config": "git config (old value saved)",
    "run": "runs external command",
    "skip": "",
}


@dataclass
class Action:
    kind: str
    path: str
    note: str = ""
    apply: Callable[[], object] | None = None
    backup: list[Path] = field(default_factory=list)  # existing files to copy before applying
    saved: str = ""  # extra text to save (e.g. old git config value)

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
        if a.backup or a.saved:
            bdir = bdir or backup_dir(root)
            for p in a.backup:
                if p.exists() or p.is_symlink():
                    dest = bdir / p.relative_to(root)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dest, follow_symlinks=False)
            if a.saved:
                bdir.mkdir(parents=True, exist_ok=True)
                with (bdir / "saved.txt").open("a") as f:
                    f.write(f"{a.kind} {a.path}: {a.saved}\n")
        a.apply()
    return bdir
