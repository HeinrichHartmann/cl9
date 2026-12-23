"""Git facts cl9 knows about. Observed, never enforced."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


def _git(root: Path, *args: str) -> str | None:
    r = subprocess.run(["git", "-C", str(root), *args], check=False, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


@dataclass
class GitState:
    is_repo: bool
    upstream: str | None = None
    ahead: int | None = None
    behind: int | None = None
    dirty: int = 0

    @classmethod
    def read(cls, root: Path) -> GitState:
        if _git(root, "rev-parse", "--is-inside-work-tree") != "true":
            return cls(is_repo=False)
        upstream = _git(root, "rev-parse", "--abbrev-ref", "@{u}")
        ahead = behind = None
        if upstream:
            counts = _git(root, "rev-list", "--left-right", "--count", "HEAD...@{u}")
            if counts:
                ahead, behind = (int(x) for x in counts.split())
        status = _git(root, "status", "--porcelain") or ""
        return cls(True, upstream, ahead, behind, len([ln for ln in status.splitlines() if ln]))

    @staticmethod
    def untracked_or_modified(root: Path, sub: str) -> list[str]:
        out = _git(root, "status", "--porcelain", "--untracked-files=all", "--", sub) or ""
        return [ln[3:] for ln in out.splitlines() if ln]

    @staticmethod
    def ignored(root: Path, rel: str) -> bool:
        return subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-q", rel], check=False, capture_output=True
        ).returncode == 0
