"""`cl9 doctor`: check a project against the standard. Each check yields findings."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import templates
from .gitstate import GitState
from .manifest import LOCAL_DIR, MANIFEST, Manifest, ManifestError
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
    out = [Finding(OK, "manifest", f"{m.name} ({m.type})")]
    if not m.main.session:
        out.append(Finding(INFO, "manifest", "no main session recorded", f"set [main] session/resume in {MANIFEST}"))
    return m, out


def check_brief(root: Path) -> list[Finding]:
    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    out: list[Finding] = []
    if not agents.exists():
        if claude.exists():
            return [Finding(ERROR, "brief", "brief is CLAUDE.md, standard is AGENTS.md",
                            "git mv CLAUDE.md AGENTS.md && ln -s AGENTS.md CLAUDE.md")]
        return [Finding(ERROR, "brief", "AGENTS.md missing", "cl9 init")]
    if not claude.exists():
        out.append(Finding(WARN, "brief", "CLAUDE.md missing: Claude Code will not read AGENTS.md",
                           "ln -s AGENTS.md CLAUDE.md"))
    elif not (claude.is_symlink() and os.readlink(claude) == "AGENTS.md"):
        out.append(Finding(WARN, "brief", "CLAUDE.md is not a symlink to AGENTS.md (two briefs can drift)",
                           "merge into AGENTS.md, then ln -sf AGENTS.md CLAUDE.md"))
    text = agents.read_text(errors="replace")
    headings = {ln.lstrip("#").strip().lower() for ln in text.splitlines() if ln.startswith("#")}
    missing = [s for s in templates.BRIEF_SECTIONS if s.lower() not in headings]
    if missing:
        out.append(Finding(WARN, "brief", f"sections missing: {', '.join(missing)}", "see cl9 template AGENTS.md"))
    lines = len(text.splitlines())
    if lines > 300:
        out.append(Finding(WARN, "brief", f"{lines} lines: a day-one brief should be short", "move detail to wiki/"))
    return out or [Finding(OK, "brief", "AGENTS.md")]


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
            miss = [f for f in req if f not in p.header]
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
    out = []
    if not (root / ".beads").is_dir():
        out.append(Finding(ERROR, "tasks", "beads not initialized (.beads/ missing)", "bd init --non-interactive"))
    if not shutil.which("bd"):
        out.append(Finding(ERROR, "tasks", "`bd` not on PATH", "install beads"))
    return out or [Finding(OK, "tasks", "beads")]


def check_tools(m: Manifest | None) -> list[Finding]:
    if not m or not m.tools:
        return [Finding(INFO, "tools", "no CLI tools declared", f"list them under [tools] cli in {MANIFEST}")]
    missing = [t for t in m.tools if not shutil.which(t)]
    if missing:
        return [Finding(ERROR, "tools", f"not on PATH: {', '.join(missing)}", "install or expose via .envrc")]
    return [Finding(OK, "tools", ", ".join(m.tools))]


def check_git(root: Path, git: GitState) -> list[Finding]:
    if not git.is_repo:
        return [Finding(WARN, "git", "not a git repository: no durable history, no remote sessions", "git init")]
    out = []
    if not git.upstream:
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
    if (root / ".cl9").is_dir() and not GitState.ignored(root, f"{LOCAL_DIR.as_posix()}/x"):
        out.append(Finding(WARN, "git", ".cl9/local/ is not gitignored", f"echo '{LOCAL_DIR.as_posix()}/' >> .gitignore"))
    return out or [Finding(OK, "git", f"in sync with {git.upstream}")]


def run(root: Path) -> list[Finding]:
    root = root.resolve()
    git = GitState.read(root)
    m, findings = check_manifest(root)
    findings += check_brief(root)
    findings += check_wiki(root, git)
    findings += check_tasks(root, m)
    findings += check_tools(m)
    findings += check_git(root, git)
    return findings


def worst(findings: list[Finding]) -> str:
    return min((f.severity for f in findings), key=RANK.__getitem__, default=OK)
