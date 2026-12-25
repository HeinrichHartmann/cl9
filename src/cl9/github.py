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
    branch: str  # the default branch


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
    return Repo(d["full_name"], d["visibility"], bool(d["has_pages"]), d["default_branch"])


def create(root: Path, visibility: str) -> None:
    """Create the repository, named like the folder, as `origin`; push the current branch if it has commits."""
    push = ["--push"] if git(root, "rev-parse", "--verify", "-q", "HEAD") else []
    _gh("repo", "create", root.name, f"--{visibility}", "--source", str(root), "--remote", "origin", *push)


def foreign_top(root: Path) -> str:
    """The enclosing repository when the project is only a folder in it, else empty."""
    top = git(root, "rev-parse", "--show-toplevel")
    return top if top and Path(top).resolve() != root.resolve() else ""


def is_empty(root: Path) -> bool:
    return git(root, "ls-remote", "--heads", "origin") == ""


def push(root: Path) -> None:
    r = subprocess.run(["git", "-C", str(root), "push", "-q", "-u", "origin", "HEAD"], check=False, capture_output=True, text=True)
    if r.returncode != 0:
        raise GhError(f"git push: {r.stderr.strip()}")


def set_visibility(name: str, visibility: str) -> None:
    _gh("repo", "edit", name, "--visibility", visibility, "--accept-visibility-change-consequences")


def pages(name: str) -> tuple[bool, str]:
    """For a repository with Pages: are they deployed by a workflow (else from a branch), and the site's URL."""
    d = json.loads(_gh("api", f"repos/{name}/pages"))
    return d.get("build_type") == "workflow", d.get("html_url") or ""


def last_run(repo: Repo, workflow: str) -> tuple[str, str] | None:
    """Result and URL of the workflow's last run on the default branch: `success`, `failure`, ..., or `running`.
    None when it never ran or is not on GitHub."""
    try:
        runs = json.loads(_gh("api", f"repos/{repo.slug}/actions/workflows/{workflow}/runs?per_page=1&branch={repo.branch}"))
    except GhError as e:
        if "HTTP 404" in str(e):
            return None
        raise
    if not runs["workflow_runs"]:
        return None
    r = runs["workflow_runs"][0]
    return r["conclusion"] or "running", r["html_url"]


def enable_pages(name: str, exists: bool = False) -> None:
    """Pages deployed by a workflow; `exists`: they are on already, but served from a branch."""
    _gh("api", "-X", "PUT" if exists else "POST", f"repos/{name}/pages", "-f", "build_type=workflow")


def disable_pages(name: str) -> None:
    _gh("api", "-X", "DELETE", f"repos/{name}/pages")
