"""The project's repository, as `git` and `gh` answer for it: for the storage and for tasks that are its issues."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlencode

from .. import env
from ..parts import PartError, Secret
from .process import Timeout, capture

SLUG = re.compile(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?/?$")


class GhError(PartError):
    pass


def in_repo(root: Path) -> bool:
    """Is there a repository in the folder or around it? Asked on the file system: in a plain folder git is never started."""
    return any((d / ".git").exists() for d in (root, *root.parents))


def git(root: Path, *args: str) -> str | None:
    """What git prints; None when it fails or there is no repository."""
    if not in_repo(root):
        return None
    r = capture(["git", "-C", str(root), *args], cwd=root)
    return r.stdout.strip() if r.returncode == 0 else None


def git_global(key: str) -> str:
    """The operator's own setting."""
    return capture(["git", "config", "--global", "--get", key]).stdout.strip()


def origin(root: Path) -> str:
    """The configured URL of `origin`; empty when there is none."""
    return git(root, "config", "--get", "remote.origin.url") or ""


def slug(url: str) -> str:
    """owner/name when the URL is a GitHub one, else empty."""
    m = SLUG.search(url)
    return m.group(1) if m else ""


def foreign_top(root: Path) -> str:
    """The enclosing repository when the project is only a folder in it, else empty."""
    top = git(root, "rev-parse", "--show-toplevel")
    return top if top and Path(top).resolve() != root.resolve() else ""


def call(vars: Mapping[str, str], *args: str, input: str | None = None, timeout: float | None = None) -> str:
    """Run `gh` and return what it printed. GhError when it fails."""
    try:
        r = capture([env.gh(), *args], env=vars, input=input, timeout=timeout)
    except FileNotFoundError:
        raise GhError("`gh` not on PATH: install the GitHub CLI") from None
    except Timeout:
        raise GhError(f"GitHub did not answer within {timeout:.0f} s") from None
    if r.returncode != 0:
        lines = (r.stderr or r.stdout).strip().splitlines()
        raise GhError(f"gh {' '.join(args[:2])}: {lines[-1] if lines else 'failed'}")
    return r.stdout


def github_secret(slug: str) -> Secret:
    """A token for one repository. The link fills in everything but the repository, which GitHub lets nobody preset."""
    owner, _, name = slug.partition("/")
    link = ("https://github.com/settings/personal-access-tokens/new?" + urlencode({
        "name": f"cl9 {name}"[:40], "description": f"cl9 agent of {slug}", "target_name": owner, "expires_in": 365,
        "contents": "write", "issues": "write", "pull_requests": "write", "actions": "read"}))
    return Secret("GH_TOKEN", "github/token", f"A fine-grained GitHub token for only {slug}: {link}.")
