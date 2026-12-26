"""Storage on GitHub (ADR 0013), managed with the `gh` CLI: git, the repository's visibility, and its website on Pages."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from .. import env
from ..actions import Action
from ..parts import INFO, OK, WARN, Finding, Findings, PartError, Plan
from . import website
from .git import Git, git, origin
from .process import capture

SLUG = re.compile(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?/?$")


class GhError(PartError):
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
    r = capture([env.gh(), *args])
    if r.returncode != 0:
        lines = (r.stderr or r.stdout).strip().splitlines()
        raise GhError(f"gh {' '.join(args[:2])}: {lines[-1] if lines else 'failed'}")
    return r.stdout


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
    r = capture(["git", "-C", str(root), "push", "-q", "-u", "origin", "HEAD"])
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


class GitHub(Git):
    local_ok = False

    def declare(self) -> None:
        self.project.spec.visibility, self.project.spec.pages = "private", False

    def check(self) -> Findings:
        return super().check() + self.check_website() + self.check_repo()

    def check_website(self) -> Findings:
        root, declared = self.project.path, self.project.spec.pages
        if foreign_top(root):
            return []
        if declared and (own := website.other_workflow(root)):
            return [Finding(WARN, "website", f"{own} deploys Pages, so cl9 does not manage the site", website.OWN_FIX)]
        out = [Finding(WARN, "website", p, "cl9 doctor --fix") for p in website.problems(root, declared)]
        if declared and (loose := self.changes(str(website.SITE), str(website.WORKFLOW))):
            out.append(Finding(WARN, "website", f"{len(loose)} files not committed, so not published",
                               "git add site .github && git commit, then push"))
        return out

    def check_repo(self) -> Findings:
        spec = self.project.spec
        url = origin(self.project.path)
        name = slug(url)
        if not url:
            return [Finding(WARN, "github", "not on GitHub", "cl9 doctor --fix")]
        if not name:
            return [Finding(WARN, "github", f"origin is {url}, not GitHub", "git remote set-url origin <url>, or change [storage] provider")]
        try:
            repo = read(name)
        except GhError as e:
            return [Finding(WARN, "github", f"could not check: {e}")]
        if repo is None:
            return [Finding(WARN, "github", f"{name} does not exist or this login cannot see it", "check origin")]
        out = []
        if spec.visibility and repo.visibility != spec.visibility:
            out.append(Finding(WARN, "github", f"{repo.slug} is {repo.visibility}, the manifest says {spec.visibility}", "cl9 doctor --fix"))
        if spec.pages is not None and repo.pages != spec.pages:
            out.append(Finding(WARN, "github", f"Pages are {'on' if repo.pages else 'off'}, the manifest says {'on' if spec.pages else 'off'}",
                               "cl9 doctor --fix"))
        out = out or [Finding(OK, "github", f"{repo.slug} ({repo.visibility}{', Pages' if repo.pages else ''})")]
        return out + (self.check_live(repo) if spec.pages and repo.pages else [])

    def check_live(self, repo: Repo) -> Findings:
        """Is the site GitHub serves the pushed one? Nothing to say when the last deploy succeeded."""
        root = self.project.path
        if website.other_workflow(root) or website.problems(root, True):
            return []  # reported by check_website
        try:
            by_workflow, url = pages(repo.slug)
            last = last_run(repo, website.WORKFLOW.name)
        except GhError as e:
            return [Finding(WARN, "website", f"could not check: {e}")]
        if not by_workflow:
            return [Finding(WARN, "website", "Pages are served from a branch, not by the workflow", "cl9 doctor --fix")]
        if last is None:
            return [Finding(WARN, "website", "never deployed", f"commit and push {website.SITE}/ and {website.WORKFLOW}")]
        state, run_url = last
        if state == "running":
            return [Finding(INFO, "website", f"deploy is running: {run_url}")]
        if state != "success":
            return [Finding(WARN, "website", f"last deploy: {state}: {run_url}", f"gh run view --log-failed; then gh workflow run {website.WORKFLOW.name}")]
        return [Finding(OK, "website", f"live at {url}")]

    def publish(self) -> Plan:
        """The website's files first: Pages are only switched on with a site to publish."""
        return self.plan_website() + self.plan_repo()

    def plan_website(self) -> Plan:
        root, spec = self.project.path, self.project.spec
        if foreign_top(root):
            return []
        if spec.pages and (own := website.other_workflow(root)):
            return [Action("skip", str(website.WORKFLOW), f"{own} already deploys Pages: {website.OWN_FIX}")]
        return website.actions(root, spec.pages, spec.name)

    def plan_repo(self) -> Plan:
        """Put the project on GitHub and make visibility and Pages what the spec declares.
        Nothing undeclared is changed, and a repo with content is never pushed to."""
        root, spec = self.project.path, self.project.spec
        skip = lambda why: [Action("skip", "GitHub", why)]
        if top := foreign_top(root):
            return skip(f"this folder is part of the repository {top}")
        if not available():
            return skip("`gh` not on PATH: install the GitHub CLI")
        url = origin(root)
        if not url:
            vis = spec.visibility or "private"
            out = [Action("run", "GitHub", f"create {vis} repo {root.name} as origin and push", lambda: create(root, vis))]
            if spec.pages:
                out.append(Action("run", "GitHub", "enable Pages", lambda: enable_pages(slug(origin(root)))))
            return out
        name = slug(url)
        if not name:
            return skip(f"origin is {url}, not GitHub: change it by hand")
        try:
            repo = read(name)
            from_branch = bool(repo and repo.pages and spec.pages and not pages(name)[0])
        except GhError as e:
            return skip(str(e))
        if repo is None:
            return skip(f"{name} does not exist or this login cannot see it: check origin")
        out = []
        if spec.visibility and repo.visibility != spec.visibility:
            out.append(Action("run", "GitHub", f"{repo.slug}: visibility {repo.visibility} -> {spec.visibility}",
                              lambda: set_visibility(repo.slug, spec.visibility)))
        own = website.other_workflow(root) if spec.pages else ""
        if spec.pages and not own and (from_branch or not repo.pages):
            what = "Pages from a branch -> from the workflow" if from_branch else "enable Pages"
            out.append(Action("run", "GitHub", f"{repo.slug}: {what}", lambda: enable_pages(repo.slug, from_branch)))
        elif spec.pages is False and repo.pages:
            out.append(Action("run", "GitHub", f"{repo.slug}: disable Pages", lambda: disable_pages(repo.slug)))
        if git(root, "rev-parse", "--verify", "-q", "HEAD") and not git(root, "rev-parse", "--abbrev-ref", "@{u}") and is_empty(root):
            out.append(Action("run", "GitHub", f"{repo.slug} is empty: push the current branch", lambda: push(root)))
        return out

    def brief(self) -> str:
        text = """- Repository: on GitHub, managed with `gh` (repo settings, issues, pull requests). Visibility and Pages are set under
  `[storage]` in `.cl9/project.toml` and applied by `cl9 doctor --fix`; making anything public is the owner's decision."""
        if self.project.spec.pages:
            text += """
- Website: `site/` is public on GitHub Pages; each push to the default branch publishes it as committed (build locally,
  commit the result). `.github/workflows/cl9-pages.yml` belongs to cl9."""
        return text
