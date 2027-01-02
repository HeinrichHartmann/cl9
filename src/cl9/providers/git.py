"""Storage in a plain folder, and in git. A repository can be around the plain one too; what it says is only observed."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

from ..manifest import MANIFEST
from ..parts import Credential, Difference, Home, Missing, PartError, Storage
from ..state import STATE
from .process import capture
from .repo import around, git, git_global, in_repo, origin, own_repo, slug


class Fs(Storage):
    """A plain folder, no history. When somebody else's repository is around it, that one is asked, and must not get `.cl9/`."""

    def diff(self) -> list[Difference]:
        return self._private()

    def fix(self) -> None: ...

    def check(self) -> None: ...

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
        if (root / ".cl9").is_dir() and around(root, "check-ignore", "-q", STATE.as_posix()) is None:
            out.append(Difference("error", ".cl9/ is not gitignored: portfolio facts would be committed"))
        if tracked := around(root, "ls-files", "--", ".cl9"):
            out.append(Difference("error", f"{len(tracked.splitlines())} files under .cl9/ are tracked in git: git rm -r --cached .cl9"))
        return out


class Git(Fs):
    _local_ok = True  # a repository without a remote is as it should be

    def diff(self) -> list[Difference]:
        root, shared = self.project.path, self._shared()
        if not own_repo(root):
            return [Difference("error", shared) if shared else Difference("warn", "not a git repository: no durable history, no remote sessions")]
        out = self._private() + ([Difference("error", shared)] if shared else []) + self._uncommitted()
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

    def _uncommitted(self) -> list[Difference]:
        """The manifest belongs in the history (ADR 0030). cl9 does not commit for the agent."""
        root, name = self.project.path, MANIFEST.as_posix()
        if not (root / MANIFEST).is_file():
            return []
        if around(root, "check-ignore", "-q", name) is not None:
            return [Difference("warn", f"{name} is ignored by git, so it gets no history: take it out of the ignore rules and commit it")]
        return [Difference("warn", f"{name} is not committed: commit it")] if self.changes(name) else []

    def _shared(self) -> str:
        """Why the folder cannot be a repository of its own: the one around it tracks files in it. A submodule, listed as
        the folder itself, is not that."""
        root = self.project.path.resolve()
        listed = around(root.parent, "ls-files", "-z", "--", f":(literal){root.name}") or ""
        if not any(f not in ("", root.name) for f in listed.split("\0")):
            return ""
        top = around(root.parent, "rev-parse", "--show-toplevel") or str(root.parent)
        folder = shlex.quote(root.relative_to(Path(top).resolve()).as_posix())
        return (f"the repository {top} tracks files in this folder, which has to be a repository of its own: use `--storage none` "
                f'(`cl9 init`) or [spec.storage] provider = "none", or run `git rm -r --cached {folder}` in {top} and commit there')

    def check(self) -> None:
        if shared := self._shared():
            raise PartError(shared)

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
        self.check()
        if own_repo(root):
            return
        print("  run git init")
        r = capture(["git", "-C", str(root), "init", "-q"], cwd=root)
        if r.returncode != 0:
            raise PartError(f"git init failed in {root}: {r.stderr.strip()}")
