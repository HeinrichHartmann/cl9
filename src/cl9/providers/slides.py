"""Presentations as Slidev decks: `slides/<deck>/slides.md`."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from ..parts import Findings, Plan, Presentations, Rows, Snapshot
from .documents import day, inside, mtime, read, split_frontmatter

if TYPE_CHECKING:
    from ..project import Project

DECK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def split_slides(text: str) -> list[str]:
    """Slidev: headmatter first, then slides separated by a line `---` (per-slide frontmatter dropped)."""
    _, body = split_frontmatter(text)
    parts, cur, fence = [], [], False
    for line in body.split("\n"):
        if line.startswith("```"):
            fence = not fence
        if line.strip() == "---" and not fence:
            parts.append("\n".join(cur))
            cur = []
        else:
            cur.append(line)
    parts.append("\n".join(cur))
    out = []
    for i, p in enumerate(parts):
        # A `---` pair with only `key: value` lines between is a per-slide frontmatter block.
        if i > 0 and p.strip() and all(re.match(r"^\s*[\w-]+\s*:", ln) for ln in p.strip().split("\n")):
            continue
        if p.strip():
            out.append(p.strip())
    return out


def _deck(folder: Path) -> dict:
    text = read(folder / "slides.md")
    fm, _ = split_frontmatter(text)
    return {"deck": folder.name, "title": str(fm.get("title") or folder.name), "date": day(fm.get("date")) or folder.name[:10],
            "slides": split_slides(text)}


class SlidesFolder(Presentations):
    def __init__(self, project: Project):
        super().__init__(project)
        self._known: dict[str, tuple[float, dict]] = {}  # as last read, with the time of that change

    def status(self) -> Snapshot:
        return self.snapshot()

    def check(self) -> Findings:
        return []

    def plan(self) -> Plan:
        return []

    def brief(self) -> str:
        return ""

    def list(self) -> Rows:
        """Only decks that changed since the last call are read again."""
        self._known = {d: self._known[d] if d in self._known and self._known[d][0] == t else (t, _deck(self.folder(d)))
                       for d, t in self.snapshot().items()}
        return [deck for _, (_, deck) in sorted(self._known.items(), reverse=True)]

    def snapshot(self) -> Snapshot:
        project = self.project.path.resolve()
        sdir = project / "slides"
        if not sdir.is_dir():
            return {}
        return {d.name: mtime(d / "slides.md") for d in sdir.iterdir() if DECK.match(d.name) and inside(d / "slides.md", project)}

    def folder(self, deck: str) -> Path:
        if not DECK.match(deck):
            raise KeyError(deck)
        return self.project.path.resolve() / "slides" / deck
