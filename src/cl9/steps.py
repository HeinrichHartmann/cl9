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

from . import beads, index, projects, section, templates
from .actions import Action
from .gitstate import GitState, git
from .manifest import LOCAL_DIR, MANIFEST, Manifest

CL9_DIR = Path(".cl9")

Step = Callable[[Path, Manifest], list[Action]]
GITIGNORE_LINE = ".cl9/"  # all cl9 state is local to this machine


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
    if GITIGNORE_LINE in lines:
        return []

    def apply() -> None:
        text = gi.read_text() if gi.exists() else ""
        gi.write_text(text + ("" if not text or text.endswith("\n") else "\n") + GITIGNORE_LINE + "\n")

    return [Action("append" if gi.exists() else "create", ".gitignore", GITIGNORE_LINE, apply, [gi])]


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

    return [Action("move", "CLAUDE.md", "-> AGENTS.md, CLAUDE.md becomes a link", apply, [claude])]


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

        out.append(Action("append", p.name, "cl9 pointer line", apply, [p]))
    return out


def legacy_section(root: Path, m: Manifest) -> list[Action]:
    """Remove the fenced cl9 section earlier pilots wrote into committed briefs."""
    out = []
    for p in _brief_targets(root):
        if not (p.exists() and section.has_legacy(p.read_text())):
            continue

        def apply(p: Path = p) -> None:
            p.write_text(section.strip_legacy(p.read_text()))

        out.append(Action("rewrite", p.name, "remove old cl9 section (now in .cl9/AGENTS.md)", apply, [p]))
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


def beads_store(root: Path, m: Manifest) -> list[Action]:
    if m.tasks_provider == "none" or (root / ".beads").is_dir():
        return []
    if not beads.available():
        return [Action("skip", ".beads/", "`bd` not on PATH: install beads")]
    if git(root, "diff", "--cached", "--quiet") is None and git(root, "rev-parse", "--git-dir"):
        # bd init commits everything staged; never sweep the owner's staged work into it
        return [Action("skip", ".beads/", "staged changes in git: bd init would commit them; commit or unstage first")]
    return [Action("run", ".beads/", " ".join(beads.init_cmd()) + "; bd commits its config", lambda: beads.init(root))]


def beads_hooks(root: Path, m: Manifest) -> list[Action]:
    """Undo beads' git-hook take-over (design §4.3). Never deletes .beads/hooks."""
    st = beads.BeadsState.read(root)
    if m.tasks_provider == "none" or not st.hooks_path:
        return []
    hooks = GitState.hooks_dir(root)
    out = [Action("git-config", "core.hooksPath", f"unset (was {st.hooks_path})",
                  lambda: git(root, "config", "--local", "--unset", "core.hooksPath"), saved=st.hooks_path)]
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


INIT_STEPS: list[Step] = [local_dir, gitignore, brief_files, cl9_brief, pointer, wiki, beads_store]
FIX_STEPS: list[Step] = [identity, local_dir, gitignore, brief_move, brief_files, legacy_section, cl9_brief, pointer,
                         wiki, beads_store, beads_hooks]


def plan(root: Path, m: Manifest, steps: list[Step]) -> list[Action]:
    return [a for step in steps for a in step(root, m)]
