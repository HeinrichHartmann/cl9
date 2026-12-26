"""Registered projects and how they relate. Everything comes from the index; no folder is scanned."""

from __future__ import annotations

from pathlib import Path

from . import index
from .manifest import Manifest, ManifestError

Registered = list[tuple[index.Entry, Manifest | None]]


def registered(removed: bool = False) -> Registered:
    """Live entries only: tombstoned ones are not projects (`removed`: list them all the same, without a manifest)."""
    out: Registered = []
    for e in sorted(index.load().projects, key=lambda e: e.id):
        if e.removed:
            if removed:
                out.append((e, None))
            continue
        try:
            out.append((e, Manifest.load(Path(e.path))))
        except ManifestError:
            out.append((e, None))
    return out


def identity_state(root: Path, m: Manifest, idx: index.Index) -> tuple[str, index.Entry | None]:
    """How this folder relates to the index, by uuid: unregistered | ok | moved | copy."""
    e = idx.by_uuid(m.uuid)
    if e is None:
        return "unregistered", None
    if e.path == str(root):
        return "ok", e
    try:
        if Manifest.load(Path(e.path)).uuid == m.uuid:
            return "copy", e
    except ManifestError:
        pass
    return "moved", e


def parent_entry(m: Manifest, reg: Registered) -> tuple[index.Entry | None, int]:
    """The parent's entry and how many candidates matched: parent_uuid decides, else the name
    (lowest id wins when ambiguous)."""
    if m.parent_uuid:
        e = next((e for e, _ in reg if e.uuid == m.parent_uuid), None)
        return e, int(e is not None)
    if not m.parent:
        return None, 0
    cands = [e for e, pm in reg if pm and pm.name == m.parent and e.uuid != m.uuid]
    return (cands[0] if cands else None), len(cands)


def children_of(m: Manifest) -> list[Manifest]:
    if not m.uuid:
        return []
    reg = registered()
    return [cm for e, cm in reg if cm and e.uuid != m.uuid
            and (pe := parent_entry(cm, reg)[0]) is not None and pe.uuid == m.uuid]
