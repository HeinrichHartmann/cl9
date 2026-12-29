"""Registered projects and how they relate, and whether a project is registered as it should be. Everything comes from the
index; no folder is scanned."""

from __future__ import annotations

import uuid
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from . import index
from .manifest import MANIFEST, Manifest, ManifestError
from .parts import Difference

if TYPE_CHECKING:
    from .project import Project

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


def named(which: str) -> index.Entry:
    """The indexed project with this id or name; LookupError says why there is none."""
    found = [e for e, m in registered() if (str(e.id) == which if which.isdecimal() else m is not None and m.name == which)]
    if len(found) > 1:
        raise LookupError(f"several projects are named {which!r}: use an id, {' or '.join(str(e.id) for e in found)}")
    if not found:
        raise LookupError(f"no project {which!r} in the index (`cl9 list`)")
    return found[0]


def identity_state(project: Project, idx: index.Index) -> tuple[str, index.Entry | None]:
    """How this folder relates to the index, by uuid: unregistered | ok | moved | copy."""
    e = idx.by_uuid(project.spec.uuid)
    if e is None:
        return "unregistered", None
    if e.path == str(project.path):
        return "ok", e
    try:
        if Manifest.load(Path(e.path)).uuid == project.spec.uuid:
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


def diff(project: Project) -> list[Difference]:
    if project.isolation.inside():
        return []  # the index is the operator's
    m = project.spec
    state, entry = identity_state(project, index.load())
    out = []
    if state == "unregistered":
        out.append(Difference("warn", "not registered in the index"))
    elif entry is None:
        pass  # identity_state returns an entry for every other state
    elif state == "moved":
        out.append(Difference("warn", f"moved: registered at {entry.path}"))
    elif state == "copy":
        out.append(Difference("warn", f"duplicate identity: same uuid as the project at {entry.path}: give the copy a new identity "
                                      "by hand (clear uuid and id in the manifest)"))
    elif m.id != entry.id:
        out.append(Difference("warn", f"manifest id {m.id} differs from index id {entry.id}"))
    reg = registered()
    same = [e.id for e, pm in reg if pm and pm.name == m.name and e.uuid != m.uuid]
    if same:
        out.append(Difference("warn", f"name {m.name!r} is also used by project id {', '.join(map(str, same))}: rename one in its manifest"))
    if m.parent or m.parent_uuid:
        pe, n = parent_entry(m, reg)
        if m.parent_uuid and pe is None:
            out.append(Difference("warn", "parent_uuid is not in the index"))
        elif n > 1 and pe is not None:
            out.append(Difference("warn", f"parent name {m.parent!r} is ambiguous ({n} projects); using id {pe.id}: set parent_uuid in the manifest"))
        elif not m.parent_uuid and n == 1:
            out.append(Difference("warn", f"parent_uuid of {m.parent!r} not recorded"))
        elif pe is None:
            out.append(Difference("info", f"parent {m.parent!r} is not registered"))
    return out


def fix(project: Project) -> None:
    """Register the project, or record its new place; mirror the id into the manifest and record `parent_uuid`. A copy is
    only reported."""
    if project.isolation.inside():
        return
    m, idx = project.spec, index.load()
    state, entry = identity_state(project, idx)
    if state == "copy":
        return
    before = replace(m)
    m.uuid, m.id = m.uuid or str(uuid.uuid4()), entry.id if entry else idx.next_id
    pe, n = parent_entry(m, registered())
    if n == 1 and pe is not None:
        m.parent_uuid = pe.uuid
    if m != before or not (project.path / MANIFEST).exists():
        print(f"  write {MANIFEST}: id {m.id}")
        project.save()  # manifest first: a failure leaves no dangling index entry
    if entry is None or state == "moved":
        print(f"  register {project.path} as id {m.id}")
        if entry:
            entry.path = str(project.path)
        else:
            idx.register(m.uuid, project.path)
        idx.save()
