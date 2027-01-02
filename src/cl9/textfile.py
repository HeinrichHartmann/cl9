"""Changing a text file of the owner's without touching what is not changed: its line endings stay (CRLF or LF)."""

from __future__ import annotations

import re
import tomllib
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


def set_toml(text: str, table: str, key: str, line: str | None) -> str:
    """`text` with `key` of `table` (dotted; "" for the top) assigned as `line` says, or removed with None. Comments and order
    stay. The caller reads the result back: a layout this does not follow is not promised."""
    lines = text.split("\n")
    headers = [i for i, ln in enumerate(lines) if re.match(r"\s*\[", ln)]
    if table:
        head = re.compile(rf"\s*\[\s*{re.escape(table)}\s*\]\s*(#.*)?$")
        start = next((i + 1 for i in headers if head.match(lines[i])), None)
        if start is None:  # a table that is not there, or only as a comment: at the end
            if line is None:
                return text
            return text.rstrip("\n") + f"\n\n[{table}]\n{line}\n"
    else:
        start = 0
    end = next((i for i in headers if i >= start), len(lines))
    name = rf"(?:{re.escape(key)}|\"{re.escape(key)}\"|'{re.escape(key)}')\s*="
    at = next((i for i in range(start, end) if re.match(rf"\s*{name}", lines[i])), None)
    if at is not None:
        stop = next((j for j in range(at + 1, len(lines) + 1) if _parses("\n".join(lines[at:j]))), at + 1)
        lines[at:stop] = [] if line is None else [_with_comment(line, lines[stop - 1])]
    elif line is not None:
        example = next((i for i in range(start, end) if re.match(rf"\s*#\s*{name}", lines[i])), None)
        if example is not None and "\"\"\"" not in lines[example]:  # the commented example makes way
            lines[example] = _with_comment(line, lines[example].lstrip().removeprefix("#"))
        else:
            last = next((i for i in range(end - 1, start - 1, -1) if lines[i].strip() and not lines[i].lstrip().startswith("#")), start - 1)
            lines.insert(last + 1, line)
    return "\n".join(lines)


def _parses(text: str) -> bool:
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return False
    return True


def _with_comment(line: str, old: str) -> str:
    """`line` with the comment `old`, a line of one assignment, ends with, as far from it as it was there."""
    at = next((i for i, c in enumerate(old) if c == "#" and _parses(old[:i])), None)
    if at is None or "\n" in line:
        return line
    return line + old[len(old[:at].rstrip()):]
