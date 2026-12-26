"""Presentations as Slidev decks: `slides/<deck>/slides.md`."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from ..parts import Difference, Presentation, PresentationRow, Presentations
from .items import changed_at, day, inside, reread, row, split_frontmatter, text_of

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


class SlidesFolder(Presentations):
    def __init__(self, project: Project):
        super().__init__(project)
        self._decks: dict[str, tuple[str, Presentation]] = {}  # with the time of the last change

    def diff(self) -> list[Difference]:
        return []

    def fix(self) -> None:
        """Nothing: a project has presentations or it has none."""

    def help(self) -> str:
        return ""

    def get(self, id: str) -> Presentation:
        """As last listed."""
        if not self._decks:
            self._refresh()
        return self._decks[id][1]

    def _refresh(self) -> None:
        root = self.project.path.resolve()
        folders = [p.parent for p in (root / "slides").glob("*/slides.md") if DECK.match(p.parent.name) and inside(p, root)]
        times = {f.name: changed_at(f / "slides.md") for f in sorted(folders, reverse=True)}
        self._decks = reread(self._decks, times, lambda id: self._read(root / "slides" / id, times[id]))

    def _read(self, folder: Path, updated: str) -> Presentation:
        id, text = folder.name, text_of(folder / "slides.md")
        fm, _ = split_frontmatter(text)
        slides = split_slides(text)
        return Presentation(id, str(fm.get("title") or id), day(fm.get("date")) or id[:10], len(slides), updated, slides, folder)

    def list(self) -> list[PresentationRow]:
        self._refresh()
        return [row(PresentationRow, deck) for _, deck in self._decks.values()]
