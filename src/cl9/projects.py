"""Registered projects and how they relate, and whether a project is registered as it should be. Everything comes from the
index; no folder is scanned."""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Collection
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from . import index, tree
from .manifest import MANIFEST, MARKER, Manifest, ManifestError
from .migration import hindrance
from .parts import Difference
from .state import State

if TYPE_CHECKING:
    from .project import Project

Registered = list[tuple[index.Entry, Manifest | None]]
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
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


def nested(path: Path) -> str:
    """Why this folder can be no project: one around it is one. Empty when none is. `os.path`: a parent may be closed to us."""
    for parent in path.resolve().parents:
        if os.path.exists(parent / MARKER):
            return _nested(parent)
    return ""


def inner(path: Path, skip: Collection[str] = (), registry: bool = True) -> str:
    """Why this folder can be no project: one in it is one. The registry knows some; the others are looked for, but not in
    what can be built again, in git's and cl9's own folders, or in `skip`."""
    root = path.resolve()
    for e in index.load().projects if registry else ():
        there = Path(e.path)
        if there != root and there.is_relative_to(root) and os.path.exists(there / MARKER):
            return _nested(there)
    for at, dirs, files in os.walk(root):  # follows no link, and passes over what is closed to us
        dirs[:] = sorted(d for d in dirs if d not in (*tree.REBUILT, ".git", ".cl9") and os.path.join(at, d) not in skip)
        if at != str(root) and MARKER in files:
            return _nested(Path(at))
    return ""


def _nested(project: Path) -> str:
    return f"nested cl9 projects are not supported: {project} is a cl9 project"


def identity_state(project: Project, idx: index.Index) -> tuple[str, index.Entry | None]:
    """How this folder relates to the index, by uuid: unregistered | ok | moved | copy."""
    e = idx.by_uuid(project.spec.uuid)
    if e is None:
        return "unregistered", None
    if e.path == str(project.path):
        return "ok", e
    return ("copy" if holds(e.path, project.spec.uuid) else "moved"), e


def holds(folder: str, uuid: str) -> bool:
    """Whether this folder is that project."""
    try:
        return Manifest.load(Path(folder)).uuid == uuid
    except ManifestError:
        return False


def parent_entry(m: Manifest, parent_uuid: str, reg: Registered) -> tuple[index.Entry | None, int]:
    """The parent's entry and how many candidates matched: the recorded `parent_uuid` decides, else the name, if only one
    project has it."""
    if parent_uuid:
        e = next((e for e, _ in reg if e.uuid == parent_uuid), None)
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
            and (pe := parent_entry(cm, State.load(Path(e.path)).parent_uuid, reg)[0]) is not None and pe.uuid == m.uuid]


def diff(project: Project) -> list[Difference]:
    if project.isolation.inside():
        return []  # the index is the operator's
    m, idx = project.spec, index.load()
    state, entry = identity_state(project, idx)
    if why := hindrance(project.path):
        return [Difference("error", why)]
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
    recorded = project.state.parent_uuid
    if m.parent or recorded:
        pe, n = parent_entry(m, recorded, reg)
        if recorded and pe is None:
            out.append(Difference("warn", "parent_uuid is not in the index"))
        elif n > 1:
            out.append(Difference("warn", f"parent name {m.parent!r} is ambiguous ({n} projects): set parent_uuid in .cl9/state.json"))
        elif not recorded and n == 1:
            out.append(Difference("warn", f"parent_uuid of {m.parent!r} not recorded"))
        elif pe is None:
            out.append(Difference("info", f"parent {m.parent!r} is not registered"))
    return out


def fix(project: Project) -> None:
    """Register the project, or record its new place; give it a uuid and record `parent_uuid` in its state. A copy is only reported. An
    index that still has numbers is left as it is."""
    if project.isolation.inside():
        return
    m, idx = project.spec, index.load()
    state, entry = identity_state(project, idx)
    if state == "copy" or hindrance(project.path):
        return
    before = replace(m)
    m.uuid = m.uuid or str(uuid.uuid4())
    pe, n = parent_entry(m, project.state.parent_uuid, registered())
    found = pe.uuid if n == 1 and pe is not None and pe.uuid != project.state.parent_uuid else ""
    project.state.parent_uuid = found or project.state.parent_uuid
    if m != before or not (project.path / MANIFEST).exists():
        print(f"  write {MANIFEST}")
        project.save()  # manifest first: a failure leaves no dangling index entry
    elif found:
        project.state.save(project.path)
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
