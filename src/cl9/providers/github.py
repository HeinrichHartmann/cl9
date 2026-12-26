"""Storage on GitHub (ADR 0013), managed with the `gh` CLI: git, the repository's visibility, and its website on Pages."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .. import env
from ..parts import Difference, PartError
from . import website
from .git import Git, git, origin
from .process import capture, found

SLUG = re.compile(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?/?$")


class GhError(PartError):
    pass


@dataclass
class Repo:
    slug: str
    visibility: str  # private | public | internal
    pages: bool
    branch: str  # the default branch
    by_workflow: bool = True  # Pages are deployed by a workflow, not from a branch


def slug(url: str) -> str:
    """owner/name when the URL is a GitHub one, else empty."""
    m = SLUG.search(url)
    return m.group(1) if m else ""


def foreign_top(root: Path) -> str:
    """The enclosing repository when the project is only a folder in it, else empty."""
    top = git(root, "rev-parse", "--show-toplevel")
    return top if top and Path(top).resolve() != root.resolve() else ""


class GitHub(Git):
    _local_ok = False

    def diff(self) -> list[Difference]:
        out = super().diff()
        try:
            repo = self._look()
        except GhError as e:
            return [*out, Difference("warn", str(e))]
        if repo is None:
            return [*out, Difference("warn", "not on GitHub"), *self._diff_files()]
        spec = self.project.spec
        if spec.visibility and repo.visibility != spec.visibility:
            out.append(Difference("warn", f"{repo.slug} is {repo.visibility}, the manifest says {spec.visibility}"))
        if spec.pages is not None and repo.pages != spec.pages:
            out.append(Difference("warn", f"Pages are {'on' if repo.pages else 'off'}, the manifest says {'on' if spec.pages else 'off'}"))
        out += self._diff_files()
        root = self.project.path
        if spec.pages and repo.pages and not website.other_workflow(root) and not website.problems(root, True):
            out += self._diff_live(repo)
        return out

    def _diff_files(self) -> list[Difference]:
        root, declared = self.project.path, self.project.spec.pages
        if declared and (own := website.other_workflow(root)):
            return [Difference("warn", f"{own} deploys Pages, so cl9 does not manage the site: put the built site in site/ and delete that "
                                       "workflow, or remove `pages` from the manifest")]
        out = [Difference("warn", text) for text in website.problems(root, declared).values()]
        if declared and (loose := self.changes(str(website.SITE), str(website.WORKFLOW))):
            out.append(Difference("warn", f"{len(loose)} files not committed, so not published: git add site .github && git commit, then push"))
        return out

    def _diff_live(self, repo: Repo) -> list[Difference]:
        """Is the site GitHub serves the pushed one? Nothing to say when the last deploy succeeded."""
        if not repo.by_workflow:
            return [Difference("warn", "Pages are served from a branch, not by the workflow")]
        try:
            state, url = self._last_run(repo)
        except GhError as e:
            return [Difference("warn", str(e))]
        if state == "success":
            return []
        if not state:
            return [Difference("warn", f"the website was never deployed: commit and push {website.SITE}/ and {website.WORKFLOW}")]
        if state == "running":
            return [Difference("info", f"the website's deploy is running: {url}")]
        return [Difference("warn", f"the website's last deploy: {state}: {url}: gh run view --log-failed; then gh workflow run {website.WORKFLOW.name}")]

    def fix(self) -> None:
        """Put the project on GitHub and make visibility and Pages what the spec declares. Nothing undeclared is changed,
        and a repository with content is never pushed to."""
        super().fix()
        root, spec = self.project.path, self.project.spec
        try:
            repo = self._look()
        except GhError:
            return  # unknown is not missing: `diff` says it
        if repo is None:
            vis = spec.visibility or "private"
            print(f"  create {vis} repo {root.name} on GitHub as origin")
            self._gh("repo", "create", root.name, f"--{vis}", "--source", str(root), "--remote", "origin", *(["--push"] if self._commits() else []))
            repo = self._look()
            assert repo is not None  # it has an origin now
        if spec.visibility and repo.visibility != spec.visibility:
            print(f"  change {repo.slug} from {repo.visibility} to {spec.visibility}")
            self._gh("repo", "edit", repo.slug, "--visibility", spec.visibility, "--accept-visibility-change-consequences")
        if not (spec.pages and website.other_workflow(root)):  # the project deploys its site itself
            website.mend(root, spec.pages, spec.name)  # first: Pages are only switched on with a site to publish
            if spec.pages and not (repo.pages and repo.by_workflow):
                print(f"  {repo.slug}: " + ("Pages from a branch -> from the workflow" if repo.pages else "enable Pages"))
                self._gh("api", "-X", "PUT" if repo.pages else "POST", f"repos/{repo.slug}/pages", "-f", "build_type=workflow")
            elif spec.pages is False and repo.pages:
                print(f"  {repo.slug}: disable Pages")
                self._gh("api", "-X", "DELETE", f"repos/{repo.slug}/pages")
        if self._commits() and not git(root, "rev-parse", "--abbrev-ref", "@{u}") and git(root, "ls-remote", "--heads", "origin") == "":
            print(f"  push the current branch: {repo.slug} is empty")
            r = capture(["git", "-C", str(root), "push", "-q", "-u", "origin", "HEAD"])
            if r.returncode != 0:
                raise PartError(f"git push: {r.stderr.strip()}")

    def _commits(self) -> bool:
        return bool(git(self.project.path, "rev-parse", "--verify", "-q", "HEAD"))

    def help(self) -> str:
        text = """- Repository: on GitHub, managed with `gh` (repo settings, issues, pull requests). Visibility and Pages are set under
  `[storage]` in `.cl9/project.toml` and applied by `cl9 doctor --fix`; making anything public is the owner's decision."""
        if self.project.spec.pages:
            text += """
- Website: `site/` is public on GitHub Pages; each push to the default branch publishes it as committed (build locally,
  commit the result). `.github/workflows/cl9-pages.yml` belongs to cl9."""
        return text

    def _look(self) -> Repo | None:
        """The repository as GitHub has it; None when the project has no origin yet. GhError when that cannot be told, or
        what is there is not cl9's to change."""
        root = self.project.path
        if top := foreign_top(root):
            raise GhError(f"not on GitHub by itself: this folder is part of the repository {top}")
        if not found(env.gh(), self.project.environment.vars()):
            raise GhError("could not check GitHub: `gh` not on PATH: install the GitHub CLI")
        url = origin(root)
        if not url:
            return None
        name = slug(url)
        if not name:
            raise GhError(f"origin is {url}, not GitHub: git remote set-url origin <url>, or change [storage] provider")
        d = self._api(f"repos/{name}")
        if d is None:
            raise GhError(f"{name} does not exist or this login cannot see it: check origin")
        repo = Repo(d["full_name"], d["visibility"], bool(d["has_pages"]), d["default_branch"])
        if repo.pages:
            repo.by_workflow = (self._api(f"repos/{name}/pages") or {}).get("build_type") == "workflow"
        return repo

    def _last_run(self, repo: Repo) -> tuple[str, str]:
        """Result and URL of the workflow's last run on the default branch: `success`, `failure`, ..., or `running`.
        Empty when it never ran or is not on GitHub."""
        d = self._api(f"repos/{repo.slug}/actions/workflows/{website.WORKFLOW.name}/runs?per_page=1&branch={repo.branch}")
        if not d or not d["workflow_runs"]:
            return "", ""
        r = d["workflow_runs"][0]
        return r["conclusion"] or "running", r["html_url"]

    def _api(self, path: str) -> dict | None:
        """Read; None when it does not exist."""
        try:
            return json.loads(self._gh("api", path))
        except GhError as e:
            if "HTTP 404" in str(e):
                return None
            raise GhError(f"could not check GitHub: {e}") from None

    def _gh(self, *args: str) -> str:
        r = capture([env.gh(), *args], env=self.project.environment.vars())
        if r.returncode != 0:
            lines = (r.stderr or r.stdout).strip().splitlines()
            raise GhError(f"gh {' '.join(args[:2])}: {lines[-1] if lines else 'failed'}")
        return r.stdout
