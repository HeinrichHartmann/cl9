"""Git facts cl9 knows about. Observed, never enforced."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


def git(root: Path, *args: str) -> str | None:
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
        if git(root, "rev-parse", "--is-inside-work-tree") != "true":
            return cls(is_repo=False)
        upstream = git(root, "rev-parse", "--abbrev-ref", "@{u}")
        ahead = behind = None
        if upstream:
            counts = git(root, "rev-list", "--left-right", "--count", "HEAD...@{u}")
            if counts:
                ahead, behind = (int(x) for x in counts.split())
        return cls(True, upstream, ahead, behind, len(cls.dirt(root)))

    @staticmethod
    def dirt(root: Path, *pathspec: str) -> list[str]:
        """Porcelain entries that count as dirt, one per entry. Untracked dirs holding their own
        .git (dir or file: nested repo, worktree, submodule) are skipped; one inside an otherwise
        untracked parent shows as the parent and still counts (accepted)."""
        r = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "-z", *(("--", *pathspec) if pathspec else ())],
                           check=False, capture_output=True)
        fields = r.stdout.decode(errors="surrogateescape").split("\0") if r.returncode == 0 else []
        out, i = [], 0
        while i < len(fields):
            f = fields[i]
            i += 1
            if len(f) < 4:
                continue
            if f[0] in "RC" or f[1] in "RC":
                i += 1  # rename/copy: the extra path field
            if f.startswith("?? ") and (root / f[3:].rstrip("/") / ".git").exists():
                continue
            out.append(f)
        return out

    @staticmethod
    def unclean_reason(root: Path) -> str | None:
        """Why `doctor --fix --yes` must refuse (ADR 0008): not a git repo, or uncommitted/untracked files."""
        if git(root, "rev-parse", "--is-inside-work-tree") != "true":
            return "not a git repo: git is the safety net for --fix --yes; run `git init` and commit first"
        if GitState.dirt(root, ".", ":!.cl9"):  # .cl9/ is never committed
            return "git working tree is not clean: commit or stash first, so changes can be reviewed with `git diff`"
        return None

    @staticmethod
    def untracked_or_modified(root: Path, sub: str) -> list[str]:
        out = git(root, "status", "--porcelain", "--untracked-files=all", "--", sub) or ""
        return [ln[3:] for ln in out.splitlines() if ln]

    @staticmethod
    def hooks_dir(root: Path) -> Path | None:
        """The repo's own hooks dir (.git/hooks), ignoring core.hooksPath."""
        d = git(root, "rev-parse", "--absolute-git-dir")
        return Path(d) / "hooks" if d else None

    @staticmethod
    def tracked(root: Path, sub: str) -> list[str]:
        out = git(root, "ls-files", "--", sub) or ""
        return [ln for ln in out.splitlines() if ln]

    @staticmethod
    def ignored(root: Path, rel: str) -> bool:
        return subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-q", rel], check=False, capture_output=True
        ).returncode == 0
