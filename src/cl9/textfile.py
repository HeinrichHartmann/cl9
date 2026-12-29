"""Changing a text file of the owner's without touching what is not changed: its line endings stay (CRLF or LF)."""

from __future__ import annotations

from pathlib import Path


def read(p: Path) -> tuple[str, str]:
    """The text as it is, and the line ending most of its lines have."""
    with p.open(newline="") as f:
        raw = f.read()
    return raw, "\r\n" if raw.count("\r\n") * 2 > raw.count("\n") else "\n"


def append(p: Path, more: str) -> None:
    """Add lines at the end; a last line without an ending gets one first."""
    raw, end = read(p) if p.exists() else ("", "\n")
    write(p, raw + (end if raw and not raw.endswith("\n") else "") + more.replace("\n", end))


def write(p: Path, raw: str) -> None:
    with p.open("w", newline="") as f:
        f.write(raw)
