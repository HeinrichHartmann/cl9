"""The files of the managed website (ADR 0013): `site/` is published to GitHub Pages by a workflow cl9 owns.
`site/` belongs to the project; cl9 only creates a first page when there is none."""

from __future__ import annotations

import html
from pathlib import Path

from .. import templates

SITE = Path("site")
INDEX = SITE / "index.html"
WORKFLOW = Path(".github") / "workflows" / "cl9-pages.yml"


def packaged() -> str:
    return templates.render("cl9-pages.yml")


def other_workflow(root: Path) -> str:
    """A workflow of the project's own that deploys Pages: it and cl9's would overwrite each other's site."""
    for p in sorted((root / WORKFLOW).parent.glob("*.y*ml")):
        if p.name != WORKFLOW.name and "actions/deploy-pages" in p.read_text(errors="replace"):
            return str(p.relative_to(root))
    return ""


def problems(root: Path, declared: bool | None) -> dict[Path, str]:
    """The files that are not as declared, and how; `mend` repairs all of them."""
    wf, out = root / WORKFLOW, {}
    if declared is False and wf.exists():
        out[WORKFLOW] = f"{WORKFLOW} is there, the manifest says no Pages"
    if declared and not (root / INDEX).exists():
        out[INDEX] = f"{INDEX} missing"
    if declared and not wf.exists():
        out[WORKFLOW] = f"{WORKFLOW} missing"
    elif declared and wf.read_text() != packaged():
        out[WORKFLOW] = f"{WORKFLOW} outdated"
    return out


def mend(root: Path, declared: bool | None, name: str) -> None:
    for rel in problems(root, declared):
        p = root / rel
        if not declared:
            print(f"  delete {rel}: Pages are off; {SITE}/ stays")
            p.unlink()
            continue
        print(f"  write {rel}: commit and push it")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(packaged() if rel == WORKFLOW else templates.render(str(INDEX), name=html.escape(name)))
