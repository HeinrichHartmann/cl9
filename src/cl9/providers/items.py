"""Rows from whole items, and files that are only read again when they change."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from dataclasses import fields
from pathlib import Path
from typing import TypeVar

import yaml

T = TypeVar("T")


def row(kind: type[T], item: T) -> T:
    """The lean part of an item: only the fields of `kind`."""
    return kind(**{f.name: getattr(item, f.name) for f in fields(kind)})  # type: ignore[arg-type]


def reread(known: dict[str, tuple[str, T]], times: dict[str, str], read: Callable[[str], T]) -> dict[str, tuple[str, T]]:
    """`known` (name -> when it changed, content) brought up to `times`: only what has another time is read."""
    return {name: known[name] if name in known and known[name][0] == t else (t, read(name)) for name, t in times.items()}


def changed_at(p: Path) -> str:
    try:
        return dt.datetime.fromtimestamp(p.stat().st_mtime, dt.UTC).isoformat()
    except OSError:
        return ""


def inside(p: Path, project: Path) -> bool:
    """An existing file that is really in the project, not a link out of it."""
    return p.is_file() and p.resolve().is_relative_to(project)


def text_of(p: Path) -> str:
    """The file, or a note in its place: one unreadable file must not take the others down."""
    try:
        return p.read_text(errors="replace")
    except OSError as e:
        return f"Could not read this file: {e.strerror}\n"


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


SIGNATURE = "Left by the agent of the cl9 project {}."
SIGNED = re.compile(rf"^{re.escape(SIGNATURE).replace(re.escape('{}'), '.+')}$", re.MULTILINE)


def signed(text: str, sender: str) -> str:
    """A task's text, with the project that left it."""
    return "\n\n".join(filter(None, (text.strip(), SIGNATURE.format(sender) if sender else "")))


def unsigned(text: str) -> str:
    """Without the name of that project: for where everybody can read it."""
    return SIGNED.sub("Left by the agent of another cl9 project.", text)
