"""The project wiki: `wiki/` with an index and a page header schema."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import yaml

SKIP_DIRS = {"sources.d", "schemas"}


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


class Wiki:
    def __init__(self, root: Path):
        self.root = root / "wiki"

    @property
    def exists(self) -> bool:
        return self.root.is_dir()

    @property
    def schema_path(self) -> Path:
        return self.root / "schemas" / "page.schema.json"

    def required_fields(self) -> list[str]:
        try:
            return list(json.loads(self.schema_path.read_text()).get("required", []))
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def pages(self) -> list[Page]:
        out = []
        for p in sorted(self.root.rglob("*.md")):
            rel = p.relative_to(self.root)
            if any(part in SKIP_DIRS for part in rel.parts[:-1]):
                continue
            header, err = read_header(p)
            out.append(Page(p, header, err))
        return out
