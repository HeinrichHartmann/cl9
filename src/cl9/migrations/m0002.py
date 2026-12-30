"""Standard 1 -> 2: give the project a uuid and record `parent_uuid`. Registering it is done by the repairs that follow the
migrations (there was a number to note here, gone with standard 5)."""

from __future__ import annotations

import re
import tomllib
import uuid as uuidlib
from pathlib import Path

from .. import index

MANIFEST = Path(".cl9") / "project.toml"
WHAT = "standard 1 -> 2: uuid"


def _name(entry: index.Entry) -> str | None:
    try:
        return tomllib.loads((Path(entry.path) / MANIFEST).read_text()).get("name")
    except (OSError, tomllib.TOMLDecodeError):
        return None


def run(root: Path) -> None:
    path = root / MANIFEST
    text = path.read_text()
    data = tomllib.loads(text)
    uuid = data.get("uuid") or str(uuidlib.uuid4())
    new = "" if "uuid" in data else f'\nuuid = "{uuid}"'
    text = re.sub(r"^standard\s*=.*$", lambda _: "standard = 2" + new, text, count=1, flags=re.MULTILINE)
    parent = data.get("parent", "")
    if parent and not data.get("parent_uuid"):
        cands = [e for e in index.load().projects if e.uuid != uuid and _name(e) == parent]
        if len(cands) == 1:
            text = re.sub(r"^(parent\s*=.*)$", lambda m: f'{m.group(1)}\nparent_uuid = "{cands[0].uuid}"',
                          text, count=1, flags=re.MULTILINE)
    path.write_text(text)
