"""`.resticignore` at the project's root: what snapshots leave out, in restic's exclude-file syntax. cl9 knows the usual names of
folders that hold what can be built again. Each such folder has to be considered there: excluded, or named in a comment, which
says that it is kept knowingly. Nothing here depends on git, and cl9 writes no CACHEDIR.TAG (those that tools write are honoured)."""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from . import textfile

FILE = ".resticignore"
NAMES = (".venv", "node_modules", "__pycache__", ".terraform", ".cache", "build", "dist")
HEADER = """# Left out of snapshots, in restic's exclude-file syntax. A comment that names a folder keeps it in knowingly.
"""


@dataclass
class Caches:
    """The folders found, as paths relative to the project's folder."""
    unconsidered: list[str] = field(default_factory=list)
    excluded: list[str] = field(default_factory=list)


def scan(root: Path, also: Sequence[str] = ()) -> Caches:
    """`also`: patterns relative to the project's folder that exclude too (`[snapshot] exclude`). Links are not followed, and
    nothing is looked for inside of a folder that is found, unless a comment keeps it."""
    lines = _lines(root)
    comments = [ln for ln in lines if ln.startswith("#")]
    patterns = [_pattern(ln) for ln in lines if not ln.startswith("#")]
    patterns += [(False, [None, *x.strip("/").split("/")]) for x in also]  # None: from the project's folder on
    above = Path(os.path.realpath(root)).parts[1:]
    found = Caches()
    for at, names, _ in os.walk(root):
        rel = Path(at).relative_to(root).parts
        names[:] = sorted(n for n in names if n != ".git" and not (not rel and n in (".cl9", "secrets")))
        for name in list(names):
            if name not in NAMES or os.path.islink(os.path.join(at, name)):
                continue
            parts = (*rel, name)
            path = "/".join(parts)
            if _excluded(patterns, above, parts):
                found.excluded.append(path)
            elif _mentioned(comments, path, name):
                continue
            else:
                found.unconsidered.append(path)
            names.remove(name)
    return Caches(sorted(found.unconsidered), sorted(found.excluded))


def exclude(root: Path, folders: Sequence[str]) -> None:
    """Add a line for each of these folders; the file is made when there is none."""
    file = root / FILE
    head = "" if file.exists() else HEADER
    textfile.append(file, head + "".join(f"{_line(f)}\n" for f in folders))


def _lines(root: Path) -> list[str]:
    try:
        text = (root / FILE).read_text(errors="surrogateescape")
    except FileNotFoundError:
        return []
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def _line(folder: str) -> str:
    """The folder as a pattern: nothing in its name is taken for a wildcard, a variable, a comment or a negation."""
    line = re.sub(r"([*?\[\\])", r"\\\1", folder).replace("$", "$$")
    return f"**/{line}" if line.startswith(("#", "!")) else line


# A pattern: is it a negation, and its components. A first component None anchors it at the project's folder, "" at `/`
Pattern = tuple[bool, list]


def _pattern(line: str) -> Pattern:
    negated, line = line.startswith("!"), line.removeprefix("!").replace("$$", "$")
    parts = line.rstrip("/").split("/")
    while len(parts) > 1 and parts[-1] in ("*", "**"):  # all that is in the folder is as good as the folder
        parts.pop()
    return negated, parts


def _excluded(patterns: list[Pattern], above: tuple[str, ...], parts: tuple[str, ...]) -> bool:
    """As restic decides it, closely enough: the folder is out when it or one above it is matched last by a pattern that is
    no negation. A relative pattern matches any run of names that ends there."""
    for end in range(1, len(parts) + 1):
        out = False
        for negated, pattern in patterns:
            if pattern[:1] == [None]:
                hit = _match(pattern[1:], parts[:end])
            elif pattern[:1] == [""]:
                hit = _match(pattern[1:], (*above, *parts[:end]))
            else:
                hit = any(_match(pattern, parts[start:end]) for start in range(end))
            if hit:
                out = not negated
        if out:
            return True
    return False


def _match(pattern: list, names: Sequence[str]) -> bool:
    if not pattern:
        return not names
    if pattern[0] == "**":
        return any(_match(pattern[1:], names[i:]) for i in range(len(names) + 1))
    return bool(names) and re.fullmatch(_regex(pattern[0]), names[0]) is not None and _match(pattern[1:], names[1:])


def _regex(glob: str) -> str:
    """One component: `*`, `?`, `[...]` and `\\x`, as Go's filepath.Match reads them."""
    out = []
    for escaped, group, char in re.findall(r"\\(.)|(\[\^?(?:\\.|[^\]\\])+\])|(.)", glob, re.DOTALL):
        out.append(re.escape(escaped) if escaped else group if group else {"*": ".*", "?": "."}.get(char, re.escape(char)))
    return "".join(out)


def _mentioned(comments: list[str], path: str, name: str) -> bool:
    """Is the folder's path, or its name by itself, a word in a comment?"""
    after = r"(?!/?[\w-]|\.[\w-])"
    wanted = re.compile(rf"(?<![\w./-])(?:\./)?{re.escape(path)}{after}|(?<![\w./-]){re.escape(name)}{after}")
    return any(wanted.search(ln) for ln in comments)
