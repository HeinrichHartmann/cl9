"""Registered projects and how they relate, and whether a project is registered as it should be. Everything comes from the
index; no folder is scanned."""

from __future__ import annotations

import glob
import os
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
SHORT = 4  # characters of a uuid that are shown, and the fewest that select


def registered() -> Registered:
    """All projects in the index, by name (the order in the index means nothing)."""
    out: Registered = []
    for e in index.load().projects:
        try:
            out.append((e, Manifest.load(Path(e.path))))
        except ManifestError:
            out.append((e, None))
    return sorted(out, key=lambda r: (r[1].name.casefold() if r[1] else "", r[0].uuid))


def resolve(which: str, reg: Registered) -> index.Entry:
    """The one project that `which` means (ADR 0026 §1): a whole uuid, else a name or the beginning of a uuid, at least
    SHORT characters; upper and lower case do not matter. LookupError says why there is none: it never picks one."""
    found = [reg[n] for n in fitting(which, _handles(reg))]
    if len(found) == 1 or found and found[0][0].uuid.casefold() == which.casefold():
        return found[0][0]
    if found:
        fits = "".join(f"\n  {short(e.uuid, reg)}  {m.name if m else '(manifest missing)'}  {e.path}" for e, m in found)
        raise LookupError(f"{which!r} fits several projects, say which by its uuid:{fits}")
    raise LookupError(unfit(which))


def fitting(which: str, handles: list[tuple[str, str]]) -> list[int]:
    """Which of these projects, each by its uuid and name, `which` says: those with this whole uuid, else those with this
    name or a uuid that begins so. LookupError for an empty text."""
    want = which.casefold()
    if not want.strip():  # else it would fit a project without a name
        raise LookupError("an empty text says no project: give its name or the beginning of its uuid (`cl9 list`)")
    if whole := [n for n, (u, _) in enumerate(handles) if u.casefold() == want]:
        return whole
    return [n for n, (u, name) in enumerate(handles) if (name and name.casefold() == want)
            or (len(want) >= SHORT and u.casefold().startswith(want))]


def unfit(which: str) -> str:
    hint = f"; of a uuid at least {SHORT} characters" if 0 < len(which) < SHORT else ""
    return f"no project {which!r}: give its name or the beginning of its uuid (`cl9 list`){hint}"


def _handles(reg: Registered) -> list[tuple[str, str]]:
    return [(e.uuid, m.name if m else "") for e, m in reg]


def short(uuid: str, reg: Registered) -> str:
    """The beginning of a uuid as lists show it: SHORT characters, more where those do not say which project is meant."""
    return shorten(uuid, _handles(reg))


def shorten(uuid: str, handles: list[tuple[str, str]]) -> str:
    """`short` among projects given by their uuids and names, which may be on several machines."""
    others = [(u.casefold(), name.casefold()) for u, name in handles if u != uuid]
    n = SHORT
    while n < len(uuid) and any(u.startswith(uuid[:n].casefold()) or name == uuid[:n].casefold() for u, name in others):
        n += 1
    return uuid[:n]


def identity_state(project: Project, idx: index.Index) -> tuple[str, index.Entry | None]:
    """How this folder relates to the index, by uuid: unregistered | ok | moved | copy."""
    e = idx.by_uuid(project.spec.uuid)
    if e is None:
        return "unregistered", None
    if e.path == str(project.path):
        return "ok", e
    return ("copy" if holds(e.path, project.spec.uuid) else "moved"), e


def found(patterns: list[str]) -> tuple[list[dict], int]:
    """The projects at these paths and patterns, without any the registry's own, and how many places were passed over as they
    are none (ADR 0025 §2). Each with its uuid, name and path, and whether this machine has it registered there. Other machines
    read this (`cl9 _find`): fields are only added."""
    idx, passed, out = index.load(), 0, {}
    folders = [e.path for e in idx.projects] if not patterns else []
    for pattern in patterns:
        text = os.path.expanduser(pattern)
        if any(c in text for c in "*?[") and not os.path.exists(text):
            fits = [f for f in sorted(glob.glob(text)) if os.path.isdir(f)]
        else:
            fits = [] if os.path.isfile(text) else [text]  # the shell gives files too
        folders += fits
    for folder in folders:
        path = Path(folder).resolve()
        try:
            m = Manifest.load(path)
        except ManifestError:
            m = None
        if m is None or not m.uuid:
            passed += 1
            continue
        e = idx.by_uuid(m.uuid)
        out[str(path)] = {"uuid": m.uuid, "project": m.name, "path": str(path), "registered": e is not None and e.path == str(path)}
    return list(out.values()), passed


def holds(folder: str, uuid: str) -> bool:
    """Whether this folder is that project."""
    try:
        return Manifest.load(Path(folder)).uuid == uuid
    except ManifestError:
        return False


def parent_entry(m: Manifest, reg: Registered) -> tuple[index.Entry | None, int]:
    """The parent's entry and how many candidates matched: parent_uuid decides, else the name, if only one project has it."""
    if m.parent_uuid:
        e = next((e for e, _ in reg if e.uuid == m.parent_uuid), None)
        return e, int(e is not None)
    if not m.parent:
        return None, 0
    cands = [e for e, pm in reg if pm and pm.name == m.parent and e.uuid != m.uuid]
    return (cands[0] if len(cands) == 1 else None), len(cands)


def children_of(m: Manifest) -> list[Manifest]:
    if not m.uuid:
        return []
    reg = registered()
    return [cm for e, cm in reg if cm and e.uuid != m.uuid
            and (pe := parent_entry(cm, reg)[0]) is not None and pe.uuid == m.uuid]


def diff(project: Project) -> list[Difference]:
    if project.isolation.inside():
        return []  # the index is the operator's
    m, idx = project.spec, index.load()
    state, entry = identity_state(project, idx)
    out = []
    if idx.old:
        out.append(Difference("warn", "the index still has numbers: `cl9 global doctor --fix`"))
    if state == "unregistered":
        out.append(Difference("warn", "not registered in the index"))
    elif entry is None:
        pass  # identity_state returns an entry for every other state
    elif state == "moved":
        out.append(Difference("warn", f"moved: registered at {entry.path}"))
    elif state == "copy":
        out.append(Difference("warn", f"duplicate identity: same uuid as the project at {entry.path}: give the copy a new identity "
                                      "by hand (clear uuid in the manifest)"))
    reg = registered()
    same = [short(e.uuid, reg) for e, pm in reg if pm and pm.name == m.name and e.uuid != m.uuid]
    if same:
        out.append(Difference("warn", f"name {m.name!r} is also used by project {', '.join(same)}: rename one in its manifest"))
    if m.parent or m.parent_uuid:
        pe, n = parent_entry(m, reg)
        if m.parent_uuid and pe is None:
            out.append(Difference("warn", "parent_uuid is not in the index"))
        elif n > 1:
            out.append(Difference("warn", f"parent name {m.parent!r} is ambiguous ({n} projects): set parent_uuid in the manifest"))
        elif not m.parent_uuid and n == 1:
            out.append(Difference("warn", f"parent_uuid of {m.parent!r} not recorded"))
        elif pe is None:
            out.append(Difference("info", f"parent {m.parent!r} is not registered"))
    return out


def fix(project: Project) -> None:
    """Register the project, or record its new place; give it a uuid and record `parent_uuid`. A copy is only reported. An
    index that still has numbers is left as it is."""
    if project.isolation.inside():
        return
    m, idx = project.spec, index.load()
    state, entry = identity_state(project, idx)
    if state == "copy":
        return
    before = replace(m)
    m.uuid = m.uuid or str(uuid.uuid4())
    pe, n = parent_entry(m, registered())
    if n == 1 and pe is not None:
        m.parent_uuid = pe.uuid
    if m != before or not (project.path / MANIFEST).exists():
        print(f"  write {MANIFEST}")
        project.save()  # manifest first: a failure leaves no dangling index entry
    if entry is None or state == "moved":
        if idx.old:
            print("  not registered: the index still has numbers, `cl9 global doctor --fix` first")
            return
        print(f"  register {project.path}")
        if entry:
            entry.path = str(project.path)
        else:
            idx.register(m.uuid, project.path)
        idx.save()
