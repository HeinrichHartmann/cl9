"""Reading Markdown files with front matter, as the wiki and the presentations have them."""

from __future__ import annotations

from pathlib import Path

import yaml


def split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    try:
        data = yaml.safe_load(text[3:end]) or {}
    except (yaml.YAMLError, ValueError):  # ValueError: an impossible date
        data = {}
    rest = text[end + 4:]
    return (data if isinstance(data, dict) else {}), rest.split("\n", 1)[1] if "\n" in rest else ""


def day(v: object) -> str:
    return str(v)[:10] if v else ""


def read(p: Path) -> str:
    """The file, or a note in its place: one unreadable file must not take the others down."""
    try:
        return p.read_text(errors="replace")
    except OSError as e:
        return f"Could not read this file: {e.strerror}\n"


def inside(p: Path, project: Path) -> bool:
    """An existing file that is really in the project, not a link out of it."""
    return p.is_file() and p.resolve().is_relative_to(project)


def mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0
