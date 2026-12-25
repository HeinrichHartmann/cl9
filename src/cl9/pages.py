"""The managed website (ADR 0013): `site/` is published to GitHub Pages by a workflow cl9 owns.
`site/` belongs to the project; cl9 only creates a first page when there is none."""

from __future__ import annotations

import html
from pathlib import Path

from . import templates
from .actions import Action
from .manifest import Manifest

SITE = Path("site")
WORKFLOW = Path(".github") / "workflows" / "cl9-pages.yml"
OWN_FIX = "put the built site in site/ and delete that workflow, or remove `pages` from the manifest"


def packaged() -> str:
    return templates.render("cl9-pages.yml")


def other_workflow(root: Path) -> str:
    """A workflow of the project's own that deploys Pages: it and cl9's would overwrite each other's site."""
    for p in sorted((root / WORKFLOW).parent.glob("*.y*ml")):
        if p.name != WORKFLOW.name and "actions/deploy-pages" in p.read_text(errors="replace"):
            return str(p.relative_to(root))
    return ""


def problems(root: Path, m: Manifest) -> list[str]:
    """What differs from the declared state in the project's files; `actions` repairs all of it."""
    wf = root / WORKFLOW
    if m.pages is False:
        return [f"{WORKFLOW} is there, the manifest says no Pages"] if wf.exists() else []
    if not m.pages:
        return []
    out = [] if (root / SITE / "index.html").exists() else [f"{SITE}/index.html missing"]
    if not wf.exists():
        out.append(f"{WORKFLOW} missing")
    elif wf.read_text() != packaged():
        out.append(f"{WORKFLOW} outdated")
    return out


def actions(root: Path, m: Manifest) -> list[Action]:
    if not problems(root, m):
        return []
    wf, index = root / WORKFLOW, root / SITE / "index.html"
    if m.pages is False:
        return [Action("delete", str(WORKFLOW), "Pages are off; site/ stays", wf.unlink)]

    def write(p: Path, text: str) -> None:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    out = []
    if not index.exists():
        out.append(Action("create", f"{SITE}/index.html", "first page of the public site",
                          lambda: write(index, templates.render("site/index.html", name=html.escape(m.name)))))
    if not wf.exists() or wf.read_text() != packaged():
        out.append(Action("rewrite" if wf.exists() else "create", str(WORKFLOW), "publishes site/; commit and push it",
                          lambda: write(wf, packaged())))
    return out
