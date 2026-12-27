"""`cl9 global doctor`: index health, and tombstones for stale entries (ADR 0005 §7)."""

from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path

from . import env, index, profiles, projects


def check() -> tuple[list[tuple[index.Entry, str]], list[str]]:
    """(errors: entry and message, warnings) for the live entries; reads manifests, runs nothing."""
    errors: list[tuple[index.Entry, str]] = []
    names: dict[str, list[int]] = {}
    for e, m in projects.registered():
        if not Path(e.path).is_dir():
            errors.append((e, f"folder missing: {e.path}"))
        elif m is None:
            errors.append((e, f"manifest missing or unreadable: {e.path}"))
        elif m.uuid != e.uuid:
            errors.append((e, f"manifest uuid differs from the entry (folder holds another project): {e.path}"))
        else:
            names.setdefault(m.name, []).append(e.id)
    warns = [f"name {n!r} is shared by projects {', '.join(map(str, ids))}" for n, ids in names.items() if len(ids) > 1]
    return errors, warns + profiles.host_problems()


def tombstone(idx: index.Index, ids: list[int]) -> Path:
    """Back up the index, then mark these entries removed in idx. Returns the backup folder."""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    root = env.home() / "backups"
    root.mkdir(parents=True, exist_ok=True)
    bdir, n = root / stamp, 1
    while True:
        try:
            bdir.mkdir(exist_ok=False)
            break
        except FileExistsError:
            n += 1
            bdir = root / f"{stamp}-{n}"
    if index.file().exists():
        shutil.copy2(index.file(), bdir / "index.toml")
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    for e in idx.projects:
        if e.id in ids:
            e.removed = now
    idx.save()
    return bdir
