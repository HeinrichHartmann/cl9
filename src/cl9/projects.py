"""Registered projects and how they relate, and whether a project is registered as it should be. Everything comes from the
index; no folder is scanned."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from . import index
from .actions import Action
from .manifest import MANIFEST, Manifest, ManifestError
from .parts import INFO, OK, WARN, Finding, Findings, Plan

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


def check(project: Project) -> Findings:
    m = project.spec
    state, entry = identity_state(project, index.load())
    out: Findings = []
    if state == "unregistered":
        out.append(Finding(WARN, "index", "not registered in the index", "cl9 doctor --fix"))
    elif entry is None:
        pass  # identity_state returns an entry for every other state
    elif state == "moved":
        out.append(Finding(WARN, "index", f"moved: registered at {entry.path}", "cl9 doctor --fix"))
    elif state == "copy":
        out.append(Finding(WARN, "index", f"duplicate identity: same uuid as the project at {entry.path}",
                           "give the copy a new identity by hand (clear uuid and id in the manifest)"))
    elif m.id != entry.id:
        out.append(Finding(WARN, "index", f"manifest id {m.id} differs from index id {entry.id}", "cl9 doctor --fix"))
    reg = registered()
    same = [e.id for e, pm in reg if pm and pm.name == m.name and e.uuid != m.uuid]
    if same:
        out.append(Finding(WARN, "index", f"name {m.name!r} is also used by project id {', '.join(map(str, same))}",
                           "rename one in its manifest"))
    if m.parent or m.parent_uuid:
        pe, n = parent_entry(m, reg)
        if m.parent_uuid and pe is None:
            out.append(Finding(WARN, "index", "parent_uuid is not in the index"))
        elif n > 1 and pe is not None:
            out.append(Finding(WARN, "index", f"parent name {m.parent!r} is ambiguous ({n} projects); using id {pe.id}",
                               "set parent_uuid in the manifest"))
        elif not m.parent_uuid and n == 1:
            out.append(Finding(WARN, "index", f"parent_uuid of {m.parent!r} not recorded", "cl9 doctor --fix"))
        elif pe is None:
            out.append(Finding(INFO, "index", f"parent {m.parent!r} is not registered"))
    return out or [Finding(OK, "index", f"registered as id {m.id}")]


def plan(project: Project) -> Plan:
    """Register an unregistered project, update the path of a moved one, mirror the id into the
    manifest and record `parent_uuid`. A copy is only reported by doctor."""
    m = project.spec
    state, entry = identity_state(project, index.load())
    rewrite = lambda note, apply: Action("rewrite", str(MANIFEST), note, apply, [project.path / MANIFEST], repair=True)
    out: Plan = []
    if state == "unregistered":
        def register() -> None:
            idx = index.load()
            m.uuid = m.uuid or str(uuid.uuid4())
            m.id = idx.register(m.uuid, project.path).id
            idx.save()
            project.save()

        out.append(rewrite("register in the index (uuid, id)", register))
    elif entry is None:
        pass  # identity_state returns an entry for every other state
    elif state == "moved":
        def move() -> None:
            idx = index.load()
            e = idx.by_uuid(m.uuid)
            assert e is not None
            e.path = str(project.path)
            idx.save()
            m.id = e.id
            project.save()

        out.append(rewrite(f"moved: index path {entry.path} -> {project.path}", move))
    elif state == "ok" and m.id != entry.id:
        def mirror() -> None:
            m.id = entry.id
            project.save()

        out.append(rewrite(f"id {m.id} -> {entry.id} (as in the index)", mirror))
    if state != "copy" and m.parent and not m.parent_uuid:
        pe, n = parent_entry(m, registered())
        if n == 1 and pe is not None:
            def link(pe: index.Entry = pe) -> None:
                m.parent_uuid = pe.uuid
                project.save()

            out.append(rewrite(f"parent_uuid of {m.parent}", link))
    return out
