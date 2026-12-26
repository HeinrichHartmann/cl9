"""`cl9 doctor`: check a project against the standard. Each check yields findings."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import (
    beads,
    github,
    index,
    pages,
    projects,
    section,
    skills,
    status,
    templates,
    todoist,
)
from .gitstate import GitState
from .manifest import MANIFEST, STANDARD, Manifest, ManifestError
from .wiki import Wiki

ERROR, WARN, INFO, OK = "error", "warn", "info", "ok"
RANK = {ERROR: 0, WARN: 1, INFO: 2, OK: 3}


@dataclass
class Finding:
    severity: str
    check: str
    message: str
    fix: str = ""


def check_manifest(root: Path) -> tuple[Manifest | None, list[Finding]]:
    try:
        m = Manifest.load(root)
    except ManifestError as e:
        return None, [Finding(ERROR, "manifest", str(e), "cl9 init")]
    probs = m.problems()
    if probs:
        return m, [Finding(ERROR, "manifest", p, f"edit {MANIFEST}") for p in probs]
    out = [Finding(OK, "manifest", f"{m.name} ({m.type}), standard {m.standard}")]
    if m.standard < STANDARD:
        out.append(Finding(WARN, "manifest", f"standard {m.standard} < {STANDARD}: migrations pending", "cl9 doctor --fix"))
    elif m.standard > STANDARD:
        out.append(Finding(ERROR, "manifest", f"standard {m.standard} is newer than this cl9 ({STANDARD})", "upgrade cl9"))
    if not m.main.session:
        out.append(Finding(INFO, "manifest", "no master session recorded", f"set [master] session/resume in {MANIFEST}"))
    return m, out


def check_identity(root: Path, m: Manifest | None) -> list[Finding]:
    if m is None:
        return []
    state, entry = projects.identity_state(root, m, index.load())
    out: list[Finding] = []
    if state == "unregistered":
        out.append(Finding(WARN, "index", "not registered in the index", "cl9 doctor --fix"))
    elif entry is None:
        pass  # identity_state returns an entry for every other state
    elif state == "moved":
        out.append(Finding(WARN, "index", f"moved: registered at {entry.path}", "cl9 doctor --fix"))
    elif state == "copy":
        out.append(Finding(WARN, "index", f"duplicate identity: same uuid as the project at {entry.path}",
                           "give the copy a new identity by hand (clear uuid and id in the manifest)"))
    elif m.id != entry.id:
        out.append(Finding(WARN, "index", f"manifest id {m.id} differs from index id {entry.id}", "cl9 doctor --fix"))
    reg = projects.registered()
    same = [e.id for e, pm in reg if pm and pm.name == m.name and e.uuid != m.uuid]
    if same:
        out.append(Finding(WARN, "index", f"name {m.name!r} is also used by project id {', '.join(map(str, same))}",
                           "rename one in its manifest"))
    if m.parent or m.parent_uuid:
        pe, n = projects.parent_entry(m, reg)
        if m.parent_uuid and pe is None:
            out.append(Finding(WARN, "index", "parent_uuid is not in the index"))
        elif n > 1 and pe is not None:
            out.append(Finding(WARN, "index", f"parent name {m.parent!r} is ambiguous ({n} projects); using id {pe.id}",
                               "set parent_uuid in the manifest"))
        elif not m.parent_uuid and n == 1:
            out.append(Finding(WARN, "index", f"parent_uuid of {m.parent!r} not recorded", "cl9 doctor --fix"))
        elif pe is None:
            out.append(Finding(INFO, "index", f"parent {m.parent!r} is not registered"))
    return out or [Finding(OK, "index", f"registered as id {m.id}")]


def check_brief(root: Path) -> list[Finding]:
    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    out: list[Finding] = []
    if not agents.exists():
        if claude.exists():
            return [Finding(ERROR, "brief", "brief is CLAUDE.md, standard is AGENTS.md (+ CLAUDE.md link)",
                            "cl9 doctor --fix")]
        return [Finding(ERROR, "brief", "AGENTS.md missing", "cl9 init")]
    if not claude.exists():
        out.append(Finding(INFO, "brief", "CLAUDE.md missing (Claude falls back to AGENTS.md)",
                           "cl9 doctor --fix"))
    elif not (claude.is_symlink() and os.readlink(claude) == "AGENTS.md"):
        out.append(Finding(WARN, "brief", "CLAUDE.md is a separate file, not a link to AGENTS.md (two briefs drift)",
                           "master agent: merge into AGENTS.md, then ln -sf AGENTS.md CLAUDE.md"))
    text = agents.read_text(errors="replace")
    headings = {ln.lstrip("#").strip().lower() for ln in text.splitlines() if ln.startswith("#")}
    missing = [s for s in templates.BRIEF_SECTIONS if s.lower() not in headings]
    if missing:
        out.append(Finding(WARN, "brief", f"sections missing: {', '.join(missing)}", "see cl9 template AGENTS.md"))
    lines = len(text.splitlines())
    if lines > 300:
        out.append(Finding(WARN, "brief", f"{lines} lines: a day-one brief should be short", "move detail to wiki/"))
    return out or [Finding(OK, "brief", "AGENTS.md")]


def check_section(root: Path, m: Manifest | None) -> list[Finding]:
    if m is None:
        return []
    out = []
    p = root / section.FILE
    if not p.exists():
        out.append(Finding(WARN, "section", f"{section.FILE} missing", "cl9 doctor --fix"))
    elif section.body_without_header(p.read_text()) != section.body_without_header(section.expected(m)):
        out.append(Finding(WARN, "section", f"{section.FILE} outdated", "cl9 doctor --fix"))
    for name in ("AGENTS.md", "CLAUDE.md"):
        b = root / name
        if not b.is_file() or b.is_symlink():
            continue
        text = b.read_text(errors="replace")
        if section.has_legacy(text):
            out.append(Finding(WARN, "section", f"{name}: old cl9 section (portfolio facts in a committed file)",
                               "cl9 doctor --fix"))
        if not section.has_pointer(text):
            out.append(Finding(WARN, "section", f"{name}: no pointer to {section.FILE}", "cl9 doctor --fix"))
    return out or [Finding(OK, "section", f"{section.FILE} current, briefs point to it")]


def check_status_hook(root: Path, m: Manifest | None) -> list[Finding]:
    if m is None:
        return []
    out = []
    if p := status.script_problem(root):
        out.append(Finding(WARN, "status", p, "cl9 doctor --fix"))
    try:
        if p := status.settings_problem(root):
            out.append(Finding(WARN, "status", p, "cl9 doctor --fix"))
    except status.SettingsError as e:
        out.append(Finding(WARN, "status", str(e)))
    gi = root / ".gitignore"
    if str(status.SETTINGS) not in (gi.read_text().splitlines() if gi.exists() else []):
        out.append(Finding(WARN, "status", f"{status.SETTINGS} is not in .gitignore", "cl9 doctor --fix"))
    return out or [Finding(OK, "status", "status hook installed and registered")]


def check_wiki(root: Path, git: GitState) -> list[Finding]:
    w = Wiki(root)
    if not w.exists:
        return [Finding(ERROR, "wiki", "wiki/ missing", "cl9 init")]
    out: list[Finding] = []
    if not (w.root / "index.md").exists():
        out.append(Finding(ERROR, "wiki", "wiki/index.md missing", "cl9 init"))
    req = w.required_fields()
    if not req:
        out.append(Finding(ERROR, "wiki", "wiki/schemas/page.schema.json missing or has no `required`", "cl9 init"))
    pages = w.pages()
    bad = []
    for p in pages:
        if p.error:
            bad.append(f"{p.path.relative_to(root)}: {p.error}")
        elif req:
            miss = [f for f in req if f not in (p.header or {})]
            if miss:
                bad.append(f"{p.path.relative_to(root)}: missing {', '.join(miss)}")
    if bad:
        shown = "; ".join(bad[:3]) + (f"; +{len(bad) - 3} more" if len(bad) > 3 else "")
        out.append(Finding(WARN, "wiki", f"{len(bad)}/{len(pages)} pages fail the header schema: {shown}",
                           "add front matter per wiki/schemas/page.schema.json"))
    if git.is_repo:
        loose = GitState.untracked_or_modified(root, "wiki")
        if loose:
            out.append(Finding(WARN, "wiki", f"{len(loose)} wiki files not committed", "git add wiki && git commit"))
    return out or [Finding(OK, "wiki", f"{len(pages)} pages")]


def check_tasks(root: Path, m: Manifest | None) -> list[Finding]:
    if m is not None and m.tasks_provider == "none":
        return []
    if m is not None and m.tasks_provider == "todoist":
        return _todoist(m)
    out = []
    if not (root / ".beads").is_dir():
        out.append(Finding(ERROR, "tasks", "beads not initialized (.beads/ missing)", "cl9 doctor --fix"))
    if not beads.available():
        out.append(Finding(ERROR, "tasks", "`bd` not on PATH", "install beads"))
    st = beads.BeadsState.read(root)
    if st.hooks_path:
        out.append(Finding(WARN, "tasks", f"beads took over git hooks (core.hooksPath={st.hooks_path}); cl9 uses none",
                           "cl9 doctor --fix"))
    if st.agents_blocks:
        out.append(Finding(INFO, "tasks", f"beads blocks in brief: {'; '.join(st.agents_blocks)}",
                           "bd setup <recipe> --remove (the cl9 section covers tasks)"))
    return out or [Finding(OK, "tasks", "beads")]


def _todoist(m: Manifest) -> list[Finding]:
    if not todoist.available():
        return [Finding(ERROR, "tasks", "`td` not on PATH", "npm install -g @todoist/cli, then td auth login")]
    if not m.tasks_project:
        return [Finding(ERROR, "tasks", "no Todoist project recorded", "cl9 doctor --fix")]
    try:
        return [Finding(OK, "tasks", f"Todoist project {todoist.name_of(m.tasks_project)!r}")]
    except todoist.TodoistError as e:
        return [Finding(WARN, "tasks", f"could not read the Todoist project: {e}")]


def check_tools(m: Manifest | None) -> list[Finding]:
    if not m or not m.tools:
        return [Finding(INFO, "tools", "no CLI tools declared", f"list them under [tools] cli in {MANIFEST}")]
    missing = [t for t in m.tools if not shutil.which(t)]
    if missing:
        return [Finding(ERROR, "tools", f"not on PATH: {', '.join(missing)}", "install or expose via .envrc")]
    return [Finding(OK, "tools", ", ".join(m.tools))]


def check_git(root: Path, m: Manifest | None, git: GitState) -> list[Finding]:
    storage = m.storage if m else ""
    if not git.is_repo:
        return [] if storage == "none" else [
            Finding(WARN, "git", "not a git repository: no durable history, no remote sessions", "cl9 doctor --fix")]
    out = _cl9_private(root)
    if storage == "none":
        return out
    if not git.upstream and storage == "git" and not github.origin(root):
        out.append(Finding(INFO, "git", "local only: no remote"))
    elif not git.upstream:
        out.append(Finding(WARN, "git", "no upstream branch", "git push -u origin <branch>"))
    else:
        if git.ahead and git.behind:
            out.append(Finding(WARN, "git", f"diverged from {git.upstream}: {git.ahead} ahead, {git.behind} behind",
                               "git pull --rebase, then push"))
        elif git.ahead:
            out.append(Finding(INFO, "git", f"{git.ahead} commits not pushed", "git push"))
        elif git.behind:
            out.append(Finding(INFO, "git", f"{git.behind} commits behind {git.upstream}", "git pull"))
    if git.dirty:
        out.append(Finding(INFO, "git", f"{git.dirty} uncommitted changes"))
    return out or [Finding(OK, "git", f"in sync with {git.upstream}")]


def _cl9_private(root: Path) -> list[Finding]:
    """`.cl9/` never gets into a repository."""
    out = []
    if (root / ".cl9").is_dir() and not GitState.ignored(root, MANIFEST.as_posix()):
        out.append(Finding(ERROR, "git", ".cl9/ is not gitignored: portfolio facts would be committed",
                           "cl9 doctor --fix"))
    tracked = GitState.tracked(root, ".cl9")
    if tracked:
        out.append(Finding(ERROR, "git", f"{len(tracked)} files under .cl9/ are tracked in git",
                           "git rm -r --cached .cl9"))
    return out


def check_github(root: Path, m: Manifest | None) -> list[Finding]:
    if m is None or m.storage != "github":
        return []
    url = github.origin(root)
    name = github.slug(url)
    if not url:
        return [Finding(WARN, "github", "not on GitHub", "cl9 doctor --fix")]
    if not name:
        return [Finding(WARN, "github", f"origin is {url}, not GitHub", "git remote set-url origin <url>, or change [storage] provider")]
    try:
        repo = github.read(name)
    except github.GhError as e:
        return [Finding(WARN, "github", f"could not check: {e}")]
    if repo is None:
        return [Finding(WARN, "github", f"{name} does not exist or this login cannot see it", "check origin")]
    out = []
    if m.visibility and repo.visibility != m.visibility:
        out.append(Finding(WARN, "github", f"{repo.slug} is {repo.visibility}, the manifest says {m.visibility}", "cl9 doctor --fix"))
    if m.pages is not None and repo.pages != m.pages:
        out.append(Finding(WARN, "github", f"Pages are {'on' if repo.pages else 'off'}, the manifest says {'on' if m.pages else 'off'}",
                           "cl9 doctor --fix"))
    out = out or [Finding(OK, "github", f"{repo.slug} ({repo.visibility}{', Pages' if repo.pages else ''})")]
    return out + (_live(root, repo) if m.pages and repo.pages else [])


def _live(root: Path, repo: github.Repo) -> list[Finding]:
    """Is the site GitHub serves the pushed one? Nothing to say when the last deploy succeeded."""
    if pages.other_workflow(root) or pages.problems(root, Manifest(name="", type="", pages=True)):
        return []  # reported by check_website
    try:
        by_workflow, url = github.pages(repo.slug)
        last = github.last_run(repo, pages.WORKFLOW.name)
    except github.GhError as e:
        return [Finding(WARN, "website", f"could not check: {e}")]
    if not by_workflow:
        return [Finding(WARN, "website", "Pages are served from a branch, not by the workflow", "cl9 doctor --fix")]
    if last is None:
        return [Finding(WARN, "website", "never deployed", f"commit and push {pages.SITE}/ and {pages.WORKFLOW}")]
    state, run_url = last
    if state == "running":
        return [Finding(INFO, "website", f"deploy is running: {run_url}")]
    if state != "success":
        return [Finding(WARN, "website", f"last deploy: {state}: {run_url}", f"gh run view --log-failed; then gh workflow run {pages.WORKFLOW.name}")]
    return [Finding(OK, "website", f"live at {url}")]


def check_website(root: Path, m: Manifest | None) -> list[Finding]:
    if m is None or m.storage != "github" or github.foreign_top(root):
        return []
    if m.pages and (own := pages.other_workflow(root)):
        return [Finding(WARN, "website", f"{own} deploys Pages, so cl9 does not manage the site", pages.OWN_FIX)]
    out = [Finding(WARN, "website", p, "cl9 doctor --fix") for p in pages.problems(root, m)]
    loose = [f for p in (pages.SITE, pages.WORKFLOW) for f in GitState.untracked_or_modified(root, str(p))] if m.pages else []
    if loose:
        out.append(Finding(WARN, "website", f"{len(loose)} files not committed, so not published", "git add site .github && git commit, then push"))
    return out


def run(root: Path) -> list[Finding]:
    root = root.resolve()
    git = GitState.read(root)
    m, findings = check_manifest(root)
    findings += check_identity(root, m)
    findings += check_brief(root)
    findings += check_section(root, m)
    findings += check_status_hook(root, m)
    findings += check_wiki(root, git)
    findings += check_tasks(root, m)
    findings += check_tools(m)
    findings += check_git(root, m, git)
    findings += check_website(root, m)
    findings += check_github(root, m)
    return findings


def check_skill() -> list[Finding]:
    sev, msg = skills.status()
    return [Finding(sev, "skill", msg, "cl9 skill install" if sev != OK else "")]


def worst(findings: list[Finding]) -> str:
    return min((f.severity for f in findings), key=RANK.__getitem__, default=OK)
