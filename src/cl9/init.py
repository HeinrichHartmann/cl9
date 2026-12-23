"""`cl9 init`: scaffold a project to the standard. Never overwrites without force."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

from . import templates
from .manifest import LOCAL_DIR, MANIFEST, Main, Manifest


@dataclass
class Action:
    verb: str  # create | overwrite | skip | append | link
    path: str
    note: str = ""


def plan_and_apply(
    root: Path,
    *,
    name: str,
    type: str,
    parent: str = "",
    harness: str = "claude",
    force: bool = False,
    dry_run: bool = False,
) -> list[Action]:
    root = root.resolve()
    acts: list[Action] = []
    values = {"name": name, "type": type, "today": dt.date.today().isoformat()}

    def write(rel: str, content: str) -> None:
        p = root / rel
        if p.exists() or p.is_symlink():
            if not force:
                acts.append(Action("skip", rel, "exists"))
                return
            acts.append(Action("overwrite", rel))
        else:
            acts.append(Action("create", rel))
        if not dry_run:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)

    write(str(MANIFEST), Manifest(name=name, type=type, parent=parent, main=Main(harness=harness)).to_toml())

    if not dry_run:
        (root / LOCAL_DIR).mkdir(parents=True, exist_ok=True)
    gi = root / ".gitignore"
    line = f"{LOCAL_DIR.as_posix()}/"
    existing = gi.read_text().splitlines() if gi.exists() else []
    if line not in existing:
        acts.append(Action("append", ".gitignore", line))
        if not dry_run:
            with gi.open("a") as f:
                if existing and existing[-1] != "":
                    f.write("\n")
                f.write(line + "\n")

    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    if not agents.exists() and claude.exists() and not claude.is_symlink() and not force:
        acts.append(Action("skip", "AGENTS.md", "CLAUDE.md exists: move it to AGENTS.md and link (see doctor)"))
    else:
        write("AGENTS.md", templates.render("AGENTS.md", **values))
        if not claude.exists() and not claude.is_symlink():
            acts.append(Action("link", "CLAUDE.md", "-> AGENTS.md"))
            if not dry_run:
                claude.symlink_to("AGENTS.md")

    for rel in ("wiki/index.md", "wiki/schemas/page.schema.json"):
        write(rel, templates.render(rel, **values))
    return acts
