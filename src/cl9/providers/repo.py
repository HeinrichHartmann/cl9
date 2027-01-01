"""The project's repository, as `git` and `gh` answer for it: for the storage and for tasks that are its issues."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path

from .. import env, retry
from .process import Timeout, capture

SLUG = re.compile(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?/?$")


class GhError(retry.Passing):
    pass


def in_repo(root: Path) -> bool:
    """Is there a repository in the folder or around it? Asked on the file system: in a plain folder git is never started."""
    return any((d / ".git").exists() for d in (root, *root.parents))


def own_repo(root: Path) -> bool:
    """Is the folder a repository itself? `.git` is a file in a worktree or submodule. One around it is not the project's."""
    return (root / ".git").exists()


def git(root: Path, *args: str) -> str | None:
    """What git prints about the project's own repository; None when it fails or there is none."""
    return _git(root, *args) if own_repo(root) else None


def around(root: Path, *args: str) -> str | None:
    """The same, of whichever repository holds the folder. Only to look: nothing of it is the project's."""
    return _git(root, *args) if in_repo(root) else None


def _git(root: Path, *args: str) -> str | None:
    r = capture(["git", "-C", str(root), *args], cwd=root)
    return r.stdout.strip() if r.returncode == 0 else None


def unlisted(root: Path) -> set[str]:
    """The folders in `root` that are not its own files: what git ignores, and other checkouts of its repository."""
    if not root.is_dir():
        return set()
    at = os.path.realpath(root)
    ignored = around(root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory") or ""
    trees = around(root, "worktree", "list", "--porcelain") or ""
    return {os.path.join(at, x.rstrip("/")) for x in ignored.split("\0") if x.endswith("/") and x != "./"} \
        | {ln.removeprefix("worktree ") for ln in trees.splitlines() if ln.startswith("worktree ")}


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
    top = around(root, "rev-parse", "--show-toplevel")
    return top if top and Path(top).resolve() != root.resolve() else ""


def call(vars: Mapping[str, str], *args: str, input: str | None = None, timeout: float | None = None) -> str:
    """Run `gh` and return what it printed. GhError when it fails. With `-i` among `args` the headers of the answer are read and taken off."""
    try:
        r = capture([env.gh(), *args], env=vars, input=input, timeout=timeout)
    except FileNotFoundError:
        raise GhError("`gh` not on PATH: install the GitHub CLI") from None
    except Timeout:
        said = f"GitHub did not answer within {timeout:.0f} s"
        raise GhError(said, retry.trouble("GitHub", said)) from None
    headers, body = _headers(r.stdout) if "-i" in args else ({}, r.stdout)
    if r.returncode != 0:
        said = (r.stderr or body).strip()
        lines = said.splitlines()
        asked = " ".join(x for x in args if x != "-i").split()[:2]
        raise GhError(f"gh {' '.join(asked)}: {lines[-1] if lines else 'failed'}", retry.trouble("GitHub", said, headers))
    return body


def _headers(out: str) -> tuple[dict[str, str], str]:
    """What `gh api -i` printed: the status line and the headers, an empty line, and the body."""
    if not out.startswith("HTTP/"):
        return {}, out
    head, _, body = out.replace("\r\n", "\n").partition("\n\n")
    return {k.strip().lower(): v.strip() for k, _, v in (x.partition(":") for x in head.splitlines()[1:])}, body
