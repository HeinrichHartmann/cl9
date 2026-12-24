"""Standard 1 -> 2: give the project a uuid, register it (id) and record `parent_uuid`."""

from __future__ import annotations

import re
import tomllib
import uuid as uuidlib
from pathlib import Path

from .. import index
from ..actions import Action

MANIFEST = Path(".cl9") / "project.toml"


def _name(entry: index.Entry) -> str | None:
    try:
        return tomllib.loads((Path(entry.path) / MANIFEST).read_text()).get("name")
    except (OSError, tomllib.TOMLDecodeError):
        return None


def plan(root: Path) -> list[Action]:
    path = root / MANIFEST

    def apply() -> None:
        text = path.read_text()
        data = tomllib.loads(text)
        uuid = data.get("uuid") or str(uuidlib.uuid4())
        idx = index.load()
        entry = idx.by_uuid(uuid) or idx.register(uuid, root)
        idx.save()
        if "id" in data:
            text = re.sub(r"^id\s*=.*$", f"id = {entry.id}", text, count=1, flags=re.MULTILINE)
        new = "".join(f"\n{k}" for k, have in ((f'uuid = "{uuid}"', "uuid" in data), (f"id = {entry.id}", "id" in data)) if not have)
        text = re.sub(r"^standard\s*=.*$", lambda _: "standard = 2" + new, text, count=1, flags=re.MULTILINE)
        parent = data.get("parent", "")
        if parent and not data.get("parent_uuid"):
            cands = [e for e in idx.projects if e.uuid != uuid and not e.removed and _name(e) == parent]
            if len(cands) == 1:
                text = re.sub(r"^(parent\s*=.*)$", lambda m: f'{m.group(1)}\nparent_uuid = "{cands[0].uuid}"',
                              text, count=1, flags=re.MULTILINE)
        path.write_text(text)

    return [Action("rewrite", str(MANIFEST), "standard 1 -> 2: uuid, id, registered in the index", apply, [path])]
