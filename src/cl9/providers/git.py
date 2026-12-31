"""Storage in a plain folder, and in git. A repository can be around the plain one too; what it says is only observed."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..manifest import MANIFEST
from ..parts import Credential, Difference, Home, Missing, PartError, Storage
from .process import capture
from .repo import around, git, git_global, in_repo, origin, own_repo, slug


class Fs(Storage):
    """A plain folder, no history. When somebody else's repository is around it, that one is asked, and must not get `.cl9/`."""

    def diff(self) -> list[Difference]:
        return self._private()

    def fix(self) -> None: ...

    def help(self) -> str:
        return ""

    def changes(self, *paths: str, prepared: bool = False) -> list[str] | None:
        """An untracked folder with its own .git (nested repository, worktree, submodule) is not part of this project."""
        root = self.project.path
        if not own_repo(root):
            return None
        if prepared:
            out = git(root, "diff", "--cached", "--name-only", "--", *paths)
            return None if out is None else out.splitlines()
        r = capture(["git", "-C", str(root), "status", "--porcelain", "-z", "--untracked-files=all", "--", *paths], cwd=root)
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
            if not (f.startswith("?? ") and (root / f[3:].rstrip("/") / ".git").exists()):
                out.append(f[3:])
        return out

    def _private(self) -> list[Difference]:
        """`.cl9/` never gets into a repository."""
        root, out = self.project.path, []
        if not in_repo(root):
            return []
        if (root / ".cl9").is_dir() and around(root, "check-ignore", "-q", MANIFEST.as_posix()) is None:
            out.append(Difference("error", ".cl9/ is not gitignored: portfolio facts would be committed"))
        if tracked := around(root, "ls-files", "--", ".cl9"):
            out.append(Difference("error", f"{len(tracked.splitlines())} files under .cl9/ are tracked in git: git rm -r --cached .cl9"))
        return out


class Git(Fs):
    _local_ok = True  # a repository without a remote is as it should be

    def diff(self) -> list[Difference]:
        root = self.project.path
        if not own_repo(root):
            return [Difference("warn", "not a git repository: no durable history, no remote sessions")]
        out = self._private()
        upstream = git(root, "rev-parse", "--abbrev-ref", "@{u}")
        counts = git(root, "rev-list", "--left-right", "--count", "HEAD...@{u}") if upstream else ""
        ahead, behind = (int(x) for x in counts.split()) if counts else (0, 0)
        if not upstream and self._local_ok and not origin(root):
            out.append(Difference("info", "local only: no remote"))
        elif not upstream:
            out.append(Difference("warn", "no upstream branch: git push -u origin <branch>"))
        elif ahead and behind:
            out.append(Difference("warn", f"diverged from {upstream}: {ahead} ahead, {behind} behind: git pull --rebase, then push"))
        elif ahead:
            out.append(Difference("info", f"{ahead} commits not pushed"))
        elif behind:
            out.append(Difference("info", f"{behind} commits behind {upstream}: git pull"))
        if dirty := self.changes():
            out.append(Difference("info", f"{len(dirty)} uncommitted changes"))
        return out

    def needs(self) -> list[str]:
        return ["git"]

    def credentials(self) -> list[Credential]:
        where = slug(origin(self.project.path))
        return [Credential("github", where)] if where else []

    def home(self, home: Home) -> list[Missing]:
        """The name for commits, and the key the repository names for its remote: only that one."""
        out = []
        if not home.read(".gitconfig"):
            known = {k: git_global(k) for k in ("user.name", "user.email", "init.defaultBranch")}
            text = "".join(f"[{k.split('.')[0]}]\n\t{k.split('.')[1]} = {json.dumps(v)}\n" for k, v in known.items() if v)
            if text:
                out.append(home.write(".gitconfig", text, f"commits as {known['user.name'] or '?'}"))
        key = re.search(r"-i\s+~/(\S+)", git(self.project.path, "config", "--get", "core.sshCommand") or "")
        for name in (key[1], f"{key[1]}.pub", ".ssh/known_hosts") if key else ():
            mine = Path.home() / name
            if mine.is_file() and not home.read(name):
                out.append(home.write(name, mine.read_text(), "for the git remote (core.sshCommand)"))
        return out

    def fix(self) -> None:
        root = self.project.path
        if own_repo(root):
            return
        print("  run git init")
        r = capture(["git", "-C", str(root), "init", "-q"], cwd=root)
        if r.returncode != 0:
            raise PartError(f"git init failed in {root}: {r.stderr.strip()}")
