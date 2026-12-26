"""Steps that bring a project to the standard. Each step inspects and returns planned Actions;
nothing is written until `actions.execute`. `init` runs the additive steps, `doctor --fix`
runs all of them. Apply functions read files at apply time, so steps compose in order.
"""

from __future__ import annotations

import datetime as dt
import os
import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

from . import beads, github, index, pages, projects, section, status, templates, todoist
from .actions import Action
from .gitstate import GitState, git
from .manifest import LOCAL_DIR, MANIFEST, Manifest

CL9_DIR = Path(".cl9")

Step = Callable[[Path, Manifest], list[Action]]
GITIGNORE_LINES = (".cl9/", str(status.SETTINGS))  # all cl9 state, and the machine-local hook registration


def _real(p: Path) -> bool:
    return p.is_file() and not p.is_symlink()


def identity(root: Path, m: Manifest) -> list[Action]:
    """Register an unregistered project, update the path of a moved one, mirror the id into the
    manifest and record `parent_uuid`. A copy is only reported by doctor."""
    state, entry = projects.identity_state(root, m, index.load())
    out: list[Action] = []
    mf = root / MANIFEST
    if state == "unregistered":
        def register() -> None:
            idx = index.load()
            m.uuid = m.uuid or str(uuid.uuid4())
            m.id = idx.register(m.uuid, root).id
            idx.save()
            m.save(root)

        out.append(Action("rewrite", str(MANIFEST), "register in the index (uuid, id)", register, [mf]))
    elif entry is None:
        pass  # identity_state returns an entry for every other state
    elif state == "moved":
        def move() -> None:
            idx = index.load()
            e = idx.by_uuid(m.uuid)
            assert e is not None
            e.path = str(root)
            idx.save()
            m.id = e.id
            m.save(root)

        out.append(Action("rewrite", str(MANIFEST), f"moved: index path {entry.path} -> {root}", move, [mf]))
    elif state == "ok" and m.id != entry.id:
        def mirror() -> None:
            m.id = entry.id
            m.save(root)

        out.append(Action("rewrite", str(MANIFEST), f"id {m.id} -> {entry.id} (as in the index)", mirror, [mf]))
    if state != "copy" and m.parent and not m.parent_uuid:
        pe, n = projects.parent_entry(m, projects.registered())
        if n == 1 and pe is not None:
            def link(pe: index.Entry = pe) -> None:
                m.parent_uuid = pe.uuid
                m.save(root)

            out.append(Action("rewrite", str(MANIFEST), f"parent_uuid of {m.parent}", link, [mf]))
    return out


def local_dir(root: Path, m: Manifest) -> list[Action]:
    d = root / LOCAL_DIR
    if d.is_dir():
        return []
    return [Action("create", f"{LOCAL_DIR}/", apply=lambda: d.mkdir(parents=True, exist_ok=True))]


def gitignore(root: Path, m: Manifest) -> list[Action]:
    gi = root / ".gitignore"
    lines = gi.read_text().splitlines() if gi.exists() else []
    missing = [ln for ln in GITIGNORE_LINES if ln not in lines]
    if not missing:
        return []

    def apply() -> None:
        text = gi.read_text() if gi.exists() else ""
        gi.write_text(text + ("" if not text or text.endswith("\n") else "\n") + "".join(f"{ln}\n" for ln in missing))

    return [Action("append" if gi.exists() else "create", ".gitignore", ", ".join(missing), apply)]


def status_hook(root: Path, m: Manifest) -> list[Action]:
    """Install .cl9/hooks/status.sh and register it in .claude/settings.local.json (ADR 0006).
    Raises SettingsError before anything is written when the settings file cannot be merged into."""
    out: list[Action] = []
    script = root / status.SCRIPT
    if status.script_problem(root):
        def install() -> None:
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_text(status.packaged())

        out.append(Action("rewrite" if script.exists() else "create", str(status.SCRIPT), "packaged status hook",
                          install))
    if status.settings_problem(root):
        settings = root / status.SETTINGS

        def register() -> None:
            settings.parent.mkdir(parents=True, exist_ok=True)
            settings.write_text(status.settings_text(root))

        out.append(Action("rewrite" if settings.exists() else "create", str(status.SETTINGS),
                          "register the status hook", register))
    return out


def drop_sessions(root: Path, m: Manifest) -> list[Action]:
    """Delete the retired per-session status files (`.cl9/sessions/`): only the master is tracked now."""
    d = root / status.SESSIONS
    if not d.exists():
        return []
    return [Action("delete", str(status.SESSIONS), "retired: only .cl9/master.pid is kept", lambda: shutil.rmtree(d))]


def brief_files(root: Path, m: Manifest) -> list[Action]:
    """AGENTS.md from the template when there is no brief; CLAUDE.md -> AGENTS.md link."""
    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    out: list[Action] = []
    if not agents.exists() and not claude.exists():
        text = templates.render("AGENTS.md", name=m.name, type=m.type, today=dt.date.today().isoformat())
        out.append(Action("create", "AGENTS.md", "from template", lambda: agents.write_text(text)))
    if (agents.exists() or out) and not claude.exists() and not claude.is_symlink():
        out.append(Action("link", "CLAUDE.md", "-> AGENTS.md", lambda: claude.symlink_to("AGENTS.md")))
    return out


def brief_move(root: Path, m: Manifest) -> list[Action]:
    """Only CLAUDE.md exists: make it AGENTS.md and link CLAUDE.md to it (content unchanged)."""
    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    if agents.exists() or not _real(claude):
        return []

    def apply() -> None:
        claude.rename(agents)
        claude.symlink_to("AGENTS.md")

    return [Action("move", "CLAUDE.md", "-> AGENTS.md, CLAUDE.md becomes a link", apply)]


def _brief_targets(root: Path) -> list[Path]:
    """Every real brief file a harness reads: AGENTS.md, and CLAUDE.md if it is a separate file."""
    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    return [p for p in (agents, claude) if _real(p)] or [agents]


def cl9_brief(root: Path, m: Manifest) -> list[Action]:
    """Generate .cl9/AGENTS.md (cl9-owned, gitignored)."""
    p = root / section.FILE
    new = section.expected(m)
    if p.exists() and section.body_without_header(p.read_text()) == section.body_without_header(new):
        return []

    def apply() -> None:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(section.expected(m))

    return [Action("rewrite" if p.exists() else "create", str(section.FILE), "generated", apply)]


def pointer(root: Path, m: Manifest) -> list[Action]:
    """One line in each committed brief pointing at .cl9/AGENTS.md."""
    out = []
    for p in _brief_targets(root):
        if p.exists() and section.has_pointer(p.read_text()):
            continue

        def apply(p: Path = p) -> None:
            text = p.read_text() if p.exists() else ""
            if not section.has_pointer(text):  # a brief created earlier in this plan may have it
                p.write_text(section.add_pointer(text))

        out.append(Action("append", p.name, "cl9 pointer line", apply))
    return out


def legacy_section(root: Path, m: Manifest) -> list[Action]:
    """Remove the fenced cl9 section earlier pilots wrote into committed briefs."""
    out = []
    for p in _brief_targets(root):
        if not (p.exists() and section.has_legacy(p.read_text())):
            continue

        def apply(p: Path = p) -> None:
            p.write_text(section.strip_legacy(p.read_text()))

        out.append(Action("rewrite", p.name, "remove old cl9 section (now in .cl9/AGENTS.md)", apply))
    return out


def wiki(root: Path, m: Manifest) -> list[Action]:
    out = []
    for rel in ("wiki/index.md", "wiki/schemas/page.schema.json"):
        p = root / rel
        if p.exists():
            continue
        text = templates.render(rel, name=m.name, type=m.type, today=dt.date.today().isoformat())

        def apply(p: Path = p, text: str = text) -> None:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)

        out.append(Action("create", rel, apply=apply))
    return out


# Files `bd init` commits when they have changes, besides anything staged.
BD_TOUCHED = (".gitignore", "AGENTS.md", "CLAUDE.md", ".claude", ".codex", ".cursor", ".agents")


def todoist_project(root: Path, m: Manifest) -> list[Action]:
    """Create the project's Todoist project and record its id. One that has the name already is the owner's: never taken over."""
    if m.tasks_provider != "todoist" or m.tasks_project:
        return []
    try:
        taken = todoist.find(m.name)
    except todoist.TodoistError as e:
        return [Action("skip", "Todoist", str(e))]
    if taken:
        return [Action("skip", "Todoist", f"there is a project {m.name!r} already: to use it, set project = \"{taken}\" under [tasks] in {MANIFEST}")]

    def apply() -> None:
        m.tasks_project = todoist.create(m.name)
        m.save(root)
        (root / section.FILE).write_text(section.expected(m))  # names the id

    return [Action("run", "Todoist", f"create project {m.name!r}", apply, [root / MANIFEST])]


def beads_store(root: Path, m: Manifest) -> list[Action]:
    if m.tasks_provider != "beads" or (root / ".beads").is_dir():
        return []
    if not beads.available():
        return [Action("skip", ".beads/", "`bd` not on PATH: install beads")]
    in_repo = bool(git(root, "rev-parse", "--git-dir"))
    note = " ".join(beads.init_cmd()) + "; bd commits its config"
    if in_repo:
        # bd init commits everything staged, plus changes in its own integration files; never sweep the owner's work into it
        dirty = [ln.split(None, 1)[1] for ln in (git(root, "status", "--porcelain", "--", *BD_TOUCHED) or "").splitlines()]
        if git(root, "diff", "--cached", "--quiet") is None:
            dirty = dirty or ["staged files"]
        if dirty:
            return [Action("skip", ".beads/", f"uncommitted changes ({', '.join(dirty)}): bd init would commit them; commit first")]
    elif m.storage == "none":
        note += "; creates a git repo"
    return [Action("run", ".beads/", note, lambda: beads.init(root))]


def beads_hooks(root: Path, m: Manifest) -> list[Action]:
    """Undo beads' git-hook take-over (design §4.3). Never deletes .beads/hooks."""
    st = beads.BeadsState.read(root)
    if m.tasks_provider != "beads" or not st.hooks_path:
        return []
    hooks = GitState.hooks_dir(root)
    out = [Action("git-config", "core.hooksPath", f"unset (was {st.hooks_path})",
                  lambda: git(root, "config", "--local", "--unset", "core.hooksPath"))]
    for src in st.displaced:
        if hooks is None:
            break
        dest = hooks / src.stem
        if dest.exists():
            out.append(Action("skip", f".git/hooks/{src.stem}", f"exists; displaced copy left at {src.relative_to(root)}"))
            continue

        def apply(src: Path = src, dest: Path = dest) -> None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            os.chmod(dest, 0o755)

        out.append(Action("create", f".git/hooks/{src.stem}", f"restored from {src.relative_to(root)}", apply))
    return out


def git_repo(root: Path, m: Manifest) -> list[Action]:
    if m.storage not in ("git", "github") or git(root, "rev-parse", "--git-dir"):
        return []

    def apply() -> None:
        if git(root, "init", "-q") is None:
            raise RuntimeError(f"git init failed in {root}")

    return [Action("run", ".git/", "git init", apply)]


def website(root: Path, m: Manifest) -> list[Action]:
    """The files of the managed website. Before `github_repo`: Pages are only switched on with a site to publish."""
    if m.storage != "github" or github.foreign_top(root):
        return []
    if m.pages and (own := pages.other_workflow(root)):
        return [Action("skip", str(pages.WORKFLOW), f"{own} already deploys Pages: {pages.OWN_FIX}")]
    return pages.actions(root, m)


def github_repo(root: Path, m: Manifest) -> list[Action]:
    """Put the project on GitHub and make visibility and Pages what the manifest declares (ADR 0013).
    Nothing undeclared is changed, and a repo with content is never pushed to."""
    if m.storage != "github":
        return []
    skip = lambda why: [Action("skip", "GitHub", why)]
    if top := github.foreign_top(root):
        return skip(f"this folder is part of the repository {top}")
    if not github.available():
        return skip("`gh` not on PATH: install the GitHub CLI")
    url = github.origin(root)
    if not url:
        vis = m.visibility or "private"
        out = [Action("run", "GitHub", f"create {vis} repo {root.name} as origin and push", lambda: github.create(root, vis))]
        if m.pages:
            out.append(Action("run", "GitHub", "enable Pages", lambda: github.enable_pages(github.slug(github.origin(root)))))
        return out
    name = github.slug(url)
    if not name:
        return skip(f"origin is {url}, not GitHub: change it by hand")
    try:
        repo = github.read(name)
        from_branch = bool(repo and repo.pages and m.pages and not github.pages(name)[0])
    except github.GhError as e:
        return skip(str(e))
    if repo is None:
        return skip(f"{name} does not exist or this login cannot see it: check origin")
    out = []
    if m.visibility and repo.visibility != m.visibility:
        out.append(Action("run", "GitHub", f"{repo.slug}: visibility {repo.visibility} -> {m.visibility}",
                          lambda: github.set_visibility(repo.slug, m.visibility)))
    own = pages.other_workflow(root) if m.pages else ""
    if m.pages and not own and (from_branch or not repo.pages):
        what = "Pages from a branch -> from the workflow" if from_branch else "enable Pages"
        out.append(Action("run", "GitHub", f"{repo.slug}: {what}", lambda: github.enable_pages(repo.slug, from_branch)))
    elif m.pages is False and repo.pages:
        out.append(Action("run", "GitHub", f"{repo.slug}: disable Pages", lambda: github.disable_pages(repo.slug)))
    if git(root, "rev-parse", "--verify", "-q", "HEAD") and not git(root, "rev-parse", "--abbrev-ref", "@{u}") and github.is_empty(root):
        out.append(Action("run", "GitHub", f"{repo.slug} is empty: push the current branch", lambda: github.push(root)))
    return out


INIT_STEPS: list[Step] = [git_repo, local_dir, gitignore, status_hook, brief_files, cl9_brief, pointer, wiki, beads_store, todoist_project, website, github_repo]
FIX_STEPS: list[Step] = [identity, git_repo, local_dir, gitignore, status_hook, drop_sessions, brief_move, brief_files, legacy_section, cl9_brief, pointer,
                         wiki, beads_store, beads_hooks, todoist_project, website, github_repo]


def plan(root: Path, m: Manifest, steps: list[Step]) -> list[Action]:
    return [a for step in steps for a in step(root, m)]
