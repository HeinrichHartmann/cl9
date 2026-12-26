"""The project wiki: `wiki/` with an index and a page header schema."""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

import yaml

from .. import templates
from ..actions import Action
from ..parts import ERROR, OK, WARN, Finding, Findings, Plan, Rows, Snapshot, Wiki
from .documents import day, inside, mtime, read, split_frontmatter

if TYPE_CHECKING:
    from ..project import Project

SKIP_DIRS = {"sources.d", "schemas"}
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]")
Pages = list["Page"]


@dataclass
class Page:
    path: Path
    header: dict | None
    error: str | None = None


def read_header(path: Path) -> tuple[dict | None, str | None]:
    text = path.read_text(errors="replace")
    if not text.startswith("---"):
        return None, "no front matter"
    end = text.find("\n---", 3)
    if end < 0:
        return None, "unterminated front matter"
    try:
        data = yaml.safe_load(text[3:end]) or {}
    except yaml.YAMLError as e:
        return None, f"invalid YAML: {e.__class__.__name__}"
    if not isinstance(data, dict):
        return None, "front matter is not a mapping"
    return data, None


def _parse(wdir: Path, rel: str) -> tuple[dict, str, str]:
    """(front matter, body, title)."""
    fm, body = split_frontmatter(read(wdir / rel))
    h1 = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
    title = str(fm.get("title") or (h1.group(1) if h1 else Path(rel).stem))
    return fm, body, title


def _index(files: list[str]) -> dict[str, str]:
    """What a link may call each page: its path or its file name."""
    by: dict[str, str] = {}
    for rel in files:
        by.setdefault(Path(rel).stem.lower(), rel)
        by[rel[:-3].lower()] = rel
    return by


def _resolve(by: dict[str, str], target: str) -> str | None:
    return by.get(target.strip().removesuffix(".md").lower())


def _strs(v: object) -> list[str]:
    if isinstance(v, list):
        return [str(x) for x in v]
    return [str(v)] if v else []


class WikiFolder(Wiki):
    def __init__(self, project: Project):
        super().__init__(project)
        self._known: dict[str, tuple[float, tuple[dict, str, str]]] = {}  # pages as last parsed, with the time of that change

    def folder(self) -> Path:
        return self.project.path.resolve() / "wiki"

    def status(self) -> Pages | None:
        """The pages with their headers; None without a wiki."""
        if not self.folder().is_dir():
            return None
        return [Page(p, *read_header(p)) for p in sorted(self.folder().rglob("*.md"))
                if not SKIP_DIRS.intersection(p.relative_to(self.folder()).parts[:-1])]

    def required_fields(self) -> list[str]:
        try:
            return list(json.loads((self.folder() / "schemas" / "page.schema.json").read_text()).get("required", []))
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def check(self) -> Findings:
        pages = self.status()
        if pages is None:
            return [Finding(ERROR, "wiki", "wiki/ missing", "cl9 init")]
        out = []
        if not (self.folder() / "index.md").exists():
            out.append(Finding(ERROR, "wiki", "wiki/index.md missing", "cl9 init"))
        req = self.required_fields()
        if not req:
            out.append(Finding(ERROR, "wiki", "wiki/schemas/page.schema.json missing or has no `required`", "cl9 init"))
        bad = []
        for p in pages:
            rel = p.path.relative_to(self.folder().parent)
            if p.error:
                bad.append(f"{rel}: {p.error}")
            elif miss := [f for f in req if f not in (p.header or {})]:
                bad.append(f"{rel}: missing {', '.join(miss)}")
        if bad:
            shown = "; ".join(bad[:3]) + (f"; +{len(bad) - 3} more" if len(bad) > 3 else "")
            out.append(Finding(WARN, "wiki", f"{len(bad)}/{len(pages)} pages fail the header schema: {shown}",
                               "add front matter per wiki/schemas/page.schema.json"))
        if loose := self.project.storage.changes("wiki"):
            out.append(Finding(WARN, "wiki", f"{len(loose)} wiki files not committed", "git add wiki && git commit"))
        return out or [Finding(OK, "wiki", f"{len(pages)} pages")]

    def plan(self) -> Plan:
        spec, out = self.project.spec, []
        for rel in ("wiki/index.md", "wiki/schemas/page.schema.json"):
            p = self.project.path / rel
            if p.exists():
                continue
            text = templates.render(rel, name=spec.name, type=spec.type, today=dt.date.today().isoformat())

            def apply(p: Path = p, text: str = text) -> None:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)

            out.append(Action("create", rel, apply=apply))
        return out

    def brief(self) -> str:
        return "- Knowledge: `wiki/` (start at `wiki/index.md`; page headers per `wiki/schemas/page.schema.json`)."

    def snapshot(self) -> Snapshot:
        wdir, out = self.folder(), {}
        for p in sorted(wdir.rglob("*.md")) if wdir.is_dir() else []:
            rel = p.relative_to(wdir)
            if any(part.startswith(".") for part in rel.parts) or SKIP_DIRS.intersection(rel.parts[:-1]) or not inside(p, wdir.parent):
                continue
            out[rel.as_posix()] = mtime(p)
        return out

    def list(self) -> Rows:
        """Only pages that changed since the last call are parsed again; links and backlinks are resolved anew."""
        self._known = {rel: self._known[rel] if rel in self._known and self._known[rel][0] == t else (t, _parse(self.folder(), rel))
                       for rel, t in self.snapshot().items()}
        parsed = {rel: page for rel, (_, page) in self._known.items()}
        by = _index([*parsed])
        back: dict[str, Rows] = {rel: [] for rel in parsed}
        for rel, (_, body, title) in parsed.items():
            for hit in {_resolve(by, m.group(1)) for m in WIKILINK.finditer(body)}:
                if hit and hit != rel:
                    back[hit].append({"slug": rel[:-3], "title": title})

        def link(m: re.Match) -> str:
            hit = _resolve(by, m.group(1))
            text = (m.group(2) or m.group(1)).strip()
            return f"[{text}](#/wiki/{quote(hit[:-3])})" if hit else f"[{text}](#missing)"

        return [{"slug": rel[:-3], "rel": rel, "title": title, "type": str(fm.get("type") or ""),
                 "tags": _strs(fm.get("tags")), "created": day(fm.get("created")), "updated": day(fm.get("updated")),
                 "markdown": WIKILINK.sub(link, body), "backlinks": back[rel]}
                for rel, (fm, body, title) in parsed.items()]
