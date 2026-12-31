"""`.resticignore` at the project's root: the one list of what snapshots leave out, in restic's exclude-file syntax. cl9 knows the
usual names of folders that hold what can be built again, and each such folder has to be considered there: excluded, or kept
with a `!NAME` line. Nothing here depends on git, and cl9 writes no CACHEDIR.TAG (those that tools write are honoured).

A pattern matches as restic matches it (the smoke test compares the two): one without "/" that name at any depth, one with
"/" inside that run of names wherever it ends a path, one that begins with "/" a path on the disk, so nothing can be anchored
at the project's folder. A `!` pattern takes back what it matches, and the last line that matches counts."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from . import textfile

FILE = ".resticignore"
NAMES = (".venv", "node_modules", "__pycache__", ".terraform", ".cache", "build", "dist")
# A pattern: is it a negation, and its components; a first component "" anchors it at `/`
Pattern = tuple[bool, list]
HEADER = """# What snapshots leave out, in restic's exclude-file syntax. A `!NAME` line keeps a folder; such lines stay last.
"""


@dataclass
class Caches:
    """The folders found, as paths relative to the project's folder. One that a `!` line keeps is in neither."""
    unconsidered: list[str] = field(default_factory=list)
    excluded: list[str] = field(default_factory=list)


def excluder(root: Path) -> Callable[[Sequence[str]], bool]:
    """Does `.resticignore` leave out this path, given as the names below the project's folder? Restic goes into no folder
    that is excluded."""
    patterns, above = _patterns(root), _above(root)
    return lambda parts: any(_last(patterns, above, tuple(parts[:end])) is False for end in range(1, len(parts) + 1))


def scan(root: Path) -> Caches:
    """Links are not followed, and nothing is looked for inside of a folder that is found, unless it is kept."""
    patterns, above, excluded = _patterns(root), _above(root), excluder(root)
    found = Caches()
    for at, names, _ in os.walk(root):
        rel = Path(at).relative_to(root).parts
        names[:] = sorted(n for n in names if n != ".git" and not (not rel and n in (".cl9", "secrets")))
        for name in list(names):
            if name not in NAMES or os.path.islink(os.path.join(at, name)):
                continue
            parts = (*rel, name)
            # `FOLDER/*` excludes all that is in one, which is as good as the folder
            if excluded(parts) or _last(patterns, above, (*parts, "\0")) is False:
                found.excluded.append("/".join(parts))
            elif any(_last(patterns, above, parts[:end]) for end in range(1, len(parts) + 1)):
                continue
            else:
                found.unconsidered.append("/".join(parts))
            names.remove(name)
    return Caches(sorted(found.unconsidered), sorted(found.excluded))


def lines_for(folders: Sequence[str]) -> list[str]:
    """What excludes these folders, and every other one of their names."""
    return sorted({f.rsplit("/", 1)[-1] for f in folders})


def add(root: Path, lines: Sequence[str]) -> list[str]:
    """Put in those of these lines that are not there, before the first `!` line so that what is kept stays kept; the file is
    made when there is none. Returns what was added."""
    file = root / FILE
    raw, end = textfile.read(file) if file.exists() else (HEADER, "\n")
    there = raw.splitlines(keepends=True)
    have = {ln.strip() for ln in there}
    new = [ln for ln in dict.fromkeys(lines) if ln not in have]
    if not new:
        return []
    at = next((i for i, ln in enumerate(there) if ln.strip().startswith("!")), len(there))
    while at < len(there) and at and there[at - 1].strip().startswith("#") and there[at - 1] != HEADER:  # its comment stays with it
        at -= 1
    before = "".join(there[:at])
    if before and not before.endswith("\n"):
        before += end
    textfile.write(file, before + "".join(f"{ln}{end}" for ln in new) + "".join(there[at:]))
    return new


def _patterns(root: Path) -> list[Pattern]:
    return [_pattern(ln) for ln in _lines(root) if not ln.startswith("#")]


def _above(root: Path) -> tuple[str, ...]:
    return Path(os.path.realpath(root)).parts[1:]


def _lines(root: Path) -> list[str]:
    try:
        text = (root / FILE).read_text(errors="surrogateescape")
    except FileNotFoundError:
        return []
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def _pattern(line: str) -> Pattern:
    negated, line = line.startswith("!"), line.removeprefix("!").replace("$$", "$")
    return negated, line.rstrip("/").split("/")


def _last(patterns: list[Pattern], above: tuple[str, ...], parts: tuple[str, ...]) -> bool | None:
    """What the last pattern that matches says: True keeps (a `!` line), False leaves out, None: none matches."""
    said = None
    for negated, pattern in patterns:
        if pattern[:1] == [""]:
            names = (*above, *parts)
            hit = any(_match(pattern[1:], names[:end]) for end in range(len(names) + 1))
        else:
            hit = any(_match(pattern, parts[start:end]) for end in range(1, len(parts) + 1) for start in range(end))
        if hit:
            said = negated
    return said


def _match(pattern: list, names: Sequence[str]) -> bool:
    if not pattern:
        return not names
    if pattern[0] == "**":
        return any(_match(pattern[1:], names[i:]) for i in range(len(names) + 1))
    return bool(names) and re.fullmatch(_regex(pattern[0]), names[0], re.DOTALL) is not None and _match(pattern[1:], names[1:])


def _regex(glob: str) -> str:
    """One component: `*`, `?`, `[...]` and `\\x`, as Go's filepath.Match reads them."""
    out = []
    for escaped, group, char in re.findall(r"\\(.)|(\[\^?(?:\\.|[^\]\\])+\])|(.)", glob, re.DOTALL):
        out.append(re.escape(escaped) if escaped else group if group else {"*": ".*", "?": "."}.get(char, re.escape(char)))
    return "".join(out)
