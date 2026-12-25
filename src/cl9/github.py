"""A project's repository on GitHub (ADR 0013), managed with the `gh` CLI."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import env
from .gitstate import git

SLUG = re.compile(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?/?$")


class GhError(RuntimeError):
    pass


@dataclass
class Repo:
    slug: str
    visibility: str  # private | public | internal
    pages: bool


def available() -> bool:
    return shutil.which(env.gh()) is not None


def _gh(*args: str) -> str:
    r = subprocess.run([env.gh(), *args], check=False, capture_output=True, text=True)
    if r.returncode != 0:
        lines = (r.stderr or r.stdout).strip().splitlines()
        raise GhError(f"gh {' '.join(args[:2])}: {lines[-1] if lines else 'failed'}")
    return r.stdout


def origin(root: Path) -> str:
    """The configured URL of `origin`; empty when there is none."""
    return git(root, "config", "--get", "remote.origin.url") or ""


def slug(url: str) -> str:
    """owner/name when the URL is a GitHub one, else empty."""
    m = SLUG.search(url)
    return m.group(1) if m else ""


def read(name: str) -> Repo | None:
    """The repository as GitHub has it; None when it does not exist or is not visible to this login."""
    if not available():
        raise GhError("`gh` not on PATH")
    try:
        d = json.loads(_gh("api", f"repos/{name}"))
    except GhError as e:
        if "HTTP 404" in str(e):
            return None
        raise
    return Repo(d["full_name"], d["visibility"], bool(d["has_pages"]))


def create(root: Path, visibility: str) -> None:
    """Create the repository, named like the folder, as `origin`; push the current branch if it has commits."""
    push = ["--push"] if git(root, "rev-parse", "--verify", "-q", "HEAD") else []
    _gh("repo", "create", root.name, f"--{visibility}", "--source", str(root), "--remote", "origin", *push)


def is_empty(root: Path) -> bool:
    return git(root, "ls-remote", "--heads", "origin") == ""


def push(root: Path) -> None:
    r = subprocess.run(["git", "-C", str(root), "push", "-q", "-u", "origin", "HEAD"], check=False, capture_output=True, text=True)
    if r.returncode != 0:
        raise GhError(f"git push: {r.stderr.strip()}")


def set_visibility(name: str, visibility: str) -> None:
    _gh("repo", "edit", name, "--visibility", visibility, "--accept-visibility-change-consequences")


def set_pages(name: str, on: bool) -> None:
    """Pages are built by the project's own GitHub Actions workflow."""
    _gh("api", "-X", "POST" if on else "DELETE", f"repos/{name}/pages", *(["-f", "build_type=workflow"] if on else []))
