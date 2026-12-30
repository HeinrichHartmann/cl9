"""Standard 4 -> 5: the manifest has no `id` any more (ADR 0026). The number is not needed here: cl9d's records are
translated with the ids in the index, by `cl9 global doctor --fix`."""

from __future__ import annotations

import re
from pathlib import Path

MANIFEST = Path(".cl9") / "project.toml"
WHAT = "standard 4 -> 5: a project has no number, only its uuid and name"


def run(root: Path) -> None:
    path = root / MANIFEST
    text = path.read_text()
    first_table = re.search(r"^\[", text, re.MULTILINE)
    end = first_table.start() if first_table else len(text)
    top = re.sub(r"^id[ \t]*=.*\n?", "", text[:end], flags=re.MULTILINE)
    top = re.sub(r"^standard[ \t]*=[ \t]*\d+", "standard = 5", top, count=1, flags=re.MULTILINE)
    path.write_text(top + text[end:])
