"""Standard 5 -> 6: the manifest is `cl9.toml` at the root (ADR 0030 §2), `[backup]` is `[snapshot]` with its secrets
(ADR 0031 §6) whose `exclude` is
now `.resticignore`, and the ids cl9 got back, `tasks.project` and `parent_uuid`, are state.

The manifest moves last, in one step: until then the project is of standard 5 and this runs again."""

from __future__ import annotations

import copy
import json
import os
import posixpath
import re
import shutil
import sys
import tomllib
from pathlib import Path

from .. import resticignore

OLD = Path(".cl9") / "project.toml"
NEW = Path("cl9.toml")
STATE = Path(".cl9") / "state.json"
FROM = 5
SHOWN = 20  # deeper paths named for one line
SECRETS = ("RESTIC_PASSWORD", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
WHAT = "standard 5 -> 6: the manifest is cl9.toml at the root, [backup] is [snapshot], its exclude is .resticignore, ids move to .cl9/state.json"


def unmigrated(root: Path) -> Path | None:
    """The manifest of a project this migration has yet to reach."""
    return root / OLD if (root / OLD).is_file() else None


def both(root: Path) -> str:
    return f"{root} has both {NEW} and {OLD}: remove the one that does not count"


def _no_isolation(data: dict) -> bool:
    """`init` used to write `provider = "none"` unasked: without the section the node's default applies (ADR 0031 §1)."""
    there = data.get("isolation")
    return isinstance(there, dict) and there.get("provider") == "none"


def _rewrite(text: str) -> str:
    """The text with comments and order kept."""
    first = re.search(r"^\[", text, re.MULTILINE)
    end = first.start() if first else len(text)
    top = re.sub(r"^parent_uuid[ \t]*=.*\n?", "", text[:end], flags=re.MULTILINE)
    top, found = re.subn(r"^standard[ \t]*=[ \t]*\d+", "standard = 6", top, count=1, flags=re.MULTILINE)
    if _no_isolation(tomllib.loads(text)):
        text_rest = re.sub(r"^\[[ \t]*isolation[ \t]*\][^\n]*\n?(?:[ \t]*(?:(?:provider|preset)[ \t]*=[^\n]*)?(?:\n|\Z))*", "",
                           text[end:], flags=re.MULTILINE)
    else:
        text_rest = text[end:]
    rest = re.sub(r"^\[[ \t]*backup[ \t]*\]", "[snapshot]", text_rest, flags=re.MULTILINE)
    rest = re.sub(r"^\[[ \t]*tasks[ \t]*\][^\n]*\n(?:(?!\[).*\n?)*",
                  lambda m: re.sub(r"^[ \t]*project[ \t]*=.*\n?", "", m[0], flags=re.MULTILINE), rest, flags=re.MULTILINE)
    rest = re.sub(r"^\[snapshot\][^\n]*\n(?:(?!\[).*\n?)*",  # the array may take several lines
                  lambda m: re.sub(r"^[ \t]*exclude[ \t]*=[ \t]*\[(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|#[^\n]*|[^\]\"'#])*\][^\n]*\n?", "", m[0],
                                   flags=re.MULTILINE), rest, flags=re.MULTILINE)
    return ("" if found else "standard = 6\n") + top + rest


def _expected(data: dict) -> dict:
    out = copy.deepcopy(data)
    out["standard"] = 6
    out.pop("parent_uuid", None)
    if "backup" in out:
        out["snapshot"] = out.pop("backup")
    if isinstance(out.get("snapshot"), dict):
        out["snapshot"].pop("exclude", None)
    if _no_isolation(out):
        del out["isolation"]
    if isinstance(out.get("tasks"), dict):
        out["tasks"].pop("project", None)
    return out


def _excluded(data: dict) -> list[str]:
    """What the manifest left out, each a path from the project's folder."""
    table = data.get("backup") or data.get("snapshot") or {}
    there = table.get("exclude", [])
    if not isinstance(there, list) or not all(isinstance(x, str) for x in there):
        raise RuntimeError("`exclude` under [backup] is not a list of names: correct it, then again")
    return list(dict.fromkeys(posixpath.normpath(x.strip("/")) for x in there if x.strip("./")))


def _move(root: Path, excluded: list[str]) -> None:
    """Into `.resticignore`, as plain patterns: one from `/` would break when the project moves. So a line may now leave out
    more than it did, which is said."""
    lines = {x: f"**/{x}" if x.startswith(("#", "!")) else x for x in excluded}
    resticignore.add(root, list(lines.values()))
    for line in lines.values():
        print(f"  moved from `exclude` to {resticignore.FILE}: {line}")
    for name, paths in resticignore.deeper(root, excluded).items():
        more = f" and {len(paths) - SHOWN} more" if len(paths) > SHOWN else ""
        print(f"warning: {resticignore.FILE}: `{lines[name]}` now leaves out more than {name} in the project's folder, also: "
              f"{', '.join(paths[:SHOWN])}{more}; to keep one, add a line `!PATH` at the end, such as `!{paths[0]}`", file=sys.stderr)


def _secrets(root: Path, data: dict) -> list[tuple[Path, Path]]:
    if data.get("secrets", {}).get("provider") != "envdir":
        return []
    folder = root / "secrets"
    moves = [(folder / f"BACKUP_{n}", folder / f"SNAPSHOT_{n}") for n in SECRETS]
    moves = [(a, b) for a, b in moves if os.path.lexists(a)]
    if moves and folder.is_symlink():
        raise RuntimeError(f"{folder} is a link: nothing is renamed through it")
    if taken := [b.name for _, b in moves if os.path.lexists(b)]:
        raise RuntimeError(f"{folder} has both the old and the new name of: {', '.join(taken)}: remove the one that does not count")
    return moves


def _state(root: Path, data: dict) -> dict | None:
    """What `.cl9/state.json` has to say afterwards; None when nothing is to be added."""
    project = str(data.get("tasks", {}).get("project", ""))
    parent = str(data.get("parent_uuid", ""))
    if not project and not parent:
        return None
    path = root / STATE
    try:
        state = json.loads(path.read_text()) if path.exists() else {}
        if project:
            state["tasks"] = {**state.get("tasks", {}), "project": project}
        if parent:
            state["parent_uuid"] = parent
    except (ValueError, TypeError, AttributeError):
        raise RuntimeError(f"{path} is not what cl9 writes: move it aside, then again") from None
    return state


def _write(path: Path, text: str, like: Path | None = None) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    if like:
        shutil.copymode(like, tmp)
    os.replace(tmp, path)


def run(root: Path) -> None:
    old, new = root / OLD, root / NEW
    if old.exists() and new.exists():
        raise RuntimeError(both(root))
    path = old if old.exists() else new
    text = path.read_text()
    data = tomllib.loads(text)
    rewritten = _rewrite(text)
    if tomllib.loads(rewritten) != _expected(data):
        raise RuntimeError(f"cannot rewrite {path}: rename [backup] to [snapshot] there, and write its tables as cl9 does, then again")
    moves, state, excluded = _secrets(root, data), _state(root, data), _excluded(data)  # all that can refuse, before anything is changed
    if excluded:
        _move(root, excluded)
    for a, b in moves:
        os.rename(a, b)  # contents, owner and mode go with it
    if state is not None:
        _write(root / STATE, json.dumps(state, indent=2) + "\n")
    _write(path, rewritten, like=path)
    os.replace(path, new)
    if _no_isolation(data):
        print(f"  {data.get('name', root.name)}: removed [isolation] provider = \"none\" from the manifest: this node's default applies")
