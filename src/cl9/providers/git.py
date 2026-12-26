"""Storage in git, and the facts about a repository that all storage providers share. Observed, never enforced."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..actions import Action
from ..manifest import MANIFEST
from ..parts import ERROR, INFO, OK, WARN, Finding, Findings, Plan, Storage
from .process import capture


def in_repo(root: Path) -> bool:
    """Is there a repository in the folder or around it? Asked on the file system: in a plain folder git is never started."""
    return any((d / ".git").exists() for d in (root, *root.parents))


def git(root: Path, *args: str) -> str | None:
    """What git prints; None when it fails or there is no repository."""
    if not in_repo(root):
        return None
    r = capture(["git", "-C", str(root), *args])
    return r.stdout.strip() if r.returncode == 0 else None


def origin(root: Path) -> str:
    """The configured URL of `origin`; empty when there is none."""
    return git(root, "config", "--get", "remote.origin.url") or ""


def dirt(root: Path, *paths: str, folders: bool = True) -> list[str] | None:
    """The changed and untracked files; None when git cannot say. With `folders` an untracked folder is one entry, and one
    holding its own .git (dir or file: nested repo, worktree, submodule) is skipped; inside an otherwise untracked
    parent it shows as the parent and still counts (accepted)."""
    if not in_repo(root):
        return None
    r = capture(["git", "-C", str(root), "status", "--porcelain", "-z", *([] if folders else ["--untracked-files=all"]), "--", *paths])
    if r.returncode != 0:
        return None
    fields, out, i = r.stdout.split("\0"), [], 0
    while i < len(fields):
        f = fields[i]
        i += 1
        if len(f) < 4:
            continue
        if f[0] in "RC" or f[1] in "RC":
            i += 1  # rename/copy: the extra path field
        if folders and f.startswith("?? ") and (root / f[3:].rstrip("/") / ".git").exists():
            continue
        out.append(f[3:])
    return out


@dataclass
class RepoState:
    is_repo: bool
    upstream: str | None = None
    ahead: int | None = None
    behind: int | None = None
    dirty: int = 0


class Repository(Storage):
    """What git says about the folder. Used as it is when the spec names no storage (before standard 3) or an unknown one:
    the repository is checked and nothing is planned."""

    local_ok = False  # a repository without a remote is as it should be

    def status(self) -> RepoState:
        root = self.project.path
        if git(root, "rev-parse", "--is-inside-work-tree") != "true":
            return RepoState(is_repo=False)
        upstream = git(root, "rev-parse", "--abbrev-ref", "@{u}")
        ahead = behind = None
        if upstream:
            counts = git(root, "rev-list", "--left-right", "--count", "HEAD...@{u}")
            if counts:
                ahead, behind = (int(x) for x in counts.split())
        return RepoState(True, upstream, ahead, behind, len(dirt(root) or []))

    def check(self) -> Findings:
        st = self.status()
        if not st.is_repo:
            return [Finding(WARN, "git", "not a git repository: no durable history, no remote sessions", "cl9 doctor --fix")]
        out = self.check_private()
        if not st.upstream and self.local_ok and not origin(self.project.path):
            out.append(Finding(INFO, "git", "local only: no remote"))
        elif not st.upstream:
            out.append(Finding(WARN, "git", "no upstream branch", "git push -u origin <branch>"))
        elif st.ahead and st.behind:
            out.append(Finding(WARN, "git", f"diverged from {st.upstream}: {st.ahead} ahead, {st.behind} behind",
                               "git pull --rebase, then push"))
        elif st.ahead:
            out.append(Finding(INFO, "git", f"{st.ahead} commits not pushed", "git push"))
        elif st.behind:
            out.append(Finding(INFO, "git", f"{st.behind} commits behind {st.upstream}", "git pull"))
        if st.dirty:
            out.append(Finding(INFO, "git", f"{st.dirty} uncommitted changes"))
        return out or [Finding(OK, "git", f"in sync with {st.upstream}")]

    def check_private(self) -> Findings:
        """`.cl9/` never gets into a repository."""
        root, out = self.project.path, []
        if (root / ".cl9").is_dir() and capture(["git", "-C", str(root), "check-ignore", "-q", MANIFEST.as_posix()]).returncode != 0:
            out.append(Finding(ERROR, "git", ".cl9/ is not gitignored: portfolio facts would be committed", "cl9 doctor --fix"))
        tracked = [ln for ln in (git(root, "ls-files", "--", ".cl9") or "").splitlines() if ln]
        if tracked:
            out.append(Finding(ERROR, "git", f"{len(tracked)} files under .cl9/ are tracked in git", "git rm -r --cached .cl9"))
        return out

    def plan(self) -> Plan:
        return []

    def publish(self) -> Plan:
        return []

    def brief(self) -> str:
        return ""

    def changes(self, *paths: str, folders: bool = False) -> list[str] | None:
        return dirt(self.project.path, *paths, folders=folders)

    def prepared(self) -> bool:
        return bool(git(self.project.path, "diff", "--cached", "--name-only"))

    def hooks_path(self) -> str:
        return git(self.project.path, "config", "--local", "--get", "core.hooksPath") or ""

    def hooks_dir(self) -> Path | None:
        d = git(self.project.path, "rev-parse", "--absolute-git-dir")
        return Path(d) / "hooks" if d else None

    def reset_hooks_path(self) -> None:
        git(self.project.path, "config", "--local", "--unset", "core.hooksPath")


class Fs(Repository):
    """A plain folder, no history. When somebody else's repository is around it, that must not hold `.cl9/`."""

    def check(self) -> Findings:
        return self.check_private() if self.status().is_repo else []


class Git(Repository):
    local_ok = True

    def plan(self) -> Plan:
        root = self.project.path
        if git(root, "rev-parse", "--git-dir"):
            return []

        def apply() -> None:
            if capture(["git", "-C", str(root), "init", "-q"]).returncode != 0:
                raise RuntimeError(f"git init failed in {root}")

        return [Action("run", ".git/", "git init", apply)]
