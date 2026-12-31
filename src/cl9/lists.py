"""The `list` commands: all projects, and one project's tasks, wiki pages and presentations.
They ask the project's parts, as the web UI does, so both always show the same."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import click

from . import index, projects, registry
from .manifest import Manifest, ManifestError, find_root
from .migration import in_migration, moves, moving_lines
from .parts import PartError
from .project import Project

ORDER = ("in_progress", "blocked", "open", "closed")


def table(rows: list[tuple], head: tuple[str, ...]) -> None:
    """Aligned columns; the last one is as long as it is."""
    cells = [head, *[tuple(str(c) for c in r) for r in rows]]
    width = [max(len(r[i]) for r in cells) for i in range(len(head) - 1)]
    for n, r in enumerate(cells):
        line = "  ".join([*(c.ljust(w) for c, w in zip(r, width, strict=False)), r[-1]])
        click.echo(click.style(line, dim=True) if n == 0 else line)


def show(data: list[dict], keys: tuple[str, ...], as_json: bool, empty: str) -> None:
    if as_json:
        click.echo(json.dumps(data))
    elif data:
        table([tuple(d[k] or "-" for k in keys) for d in data], tuple(k.upper() for k in keys))
    else:
        click.echo(empty)


def home(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path.startswith(home + "/") else path


def _here(reg: projects.Registered) -> list[dict]:
    """The projects of this machine, as `--local list --json` gives them: other machines read this, so fields are only added."""
    out = []
    for e, m in reg:
        agent = Project(Path(e.path), m).agent if m else None
        rec = agent.status() if agent else None
        line = in_migration(Path(e.path))
        out.append({"project": m.name if m else registry.MISSING, "uuid": e.uuid, "agent": rec.state if rec else None,
                    "outdated": bool(rec and agent and agent.outdated()), "path": e.path, **({"migration": line} if line else {})})
    return out


def everything(as_json: bool, local: bool, stopped: bool = False) -> None:
    """The active and unknown projects; with some elsewhere, and not `local`, those too, each with the node it is on. With
    `stopped` also the stopped ones, and the state of each."""
    reg = projects.registered()
    out, keys, errors = _here(reg), ("project", "uuid", "agent", "path"), []
    registry.saw(p["uuid"] for p in out if p["project"] != registry.MISSING)
    idx = index.load()
    over = [e for e in (idx.projects if local else idx.entries()) if idx.stopped(e)] if stopped else []
    elsewhere = not local and any(not idx.stopped(r) for r in idx.remote)
    if stopped:
        out = [{**p, "state": "active"} for p in out]
    if elsewhere or any(isinstance(e, index.RemoteEntry) for e in over):
        rows, errors = registry.view() if elsewhere else ([], [])
        seen = registry.seen()
        out = [{**p, "machine": registry.LOCAL, "reached": True, "problem": "", "seen": seen.get(p["uuid"]) or None} for p in out]
        if stopped:
            rows = [{**p, "state": "active" if p["reached"] else "unknown"} for p in rows]
        out = out + rows
        keys = ("project", "uuid", "node", "agent", "path")
    out += [_stopped(e, "machine" in keys or "node" in keys) for e in over]
    out = sorted(out, key=lambda p: (p["project"].casefold(), p["uuid"])) if "node" in keys or over else out
    places: dict[str, list[str]] = {}
    for p in out:
        if not p.get("problem") and p.get("state") != "stopped":
            machine = p.get("machine", registry.LOCAL)
            places.setdefault(p["uuid"], []).append(p["path"] if machine == registry.LOCAL else f"ssh://{machine}{p['path']}")
    if stopped:
        keys = (*keys[:-1], "state", keys[-1])
    _add_moving(out)
    if as_json:
        show(out, keys, True, "")
    else:
        handles = [(p["uuid"], "" if p["project"] == registry.MISSING else p["project"]) for p in out]
        show([{"state": None, **_shown(p, handles)} for p in out], keys, False, "no projects yet: `cl9 init`")
    for error in errors:
        click.echo(error, err=True)
    for p in out:
        if p.get("migration") and not as_json:
            click.echo(f"{p['project']}: {p['migration']}", err=True)
    begun = moves()
    for uuid, on in places.items():
        if len(on) > 1:
            newer = f"; the newer one is at {begun[uuid]['target']}, where a move that has not finished goes" if uuid in begun else ""
            click.echo(f"error: {uuid} is active at two locations: {', '.join(on)}; cl9 does not choose{newer}", err=True)


def _stopped(e: index.Entry | index.RemoteEntry, nodes: bool) -> dict:
    """The row of a stopped entry: what the registry has, nobody is asked."""
    at = registry.located(e) if isinstance(e, index.RemoteEntry) else None
    row = {"project": e.name or registry.MISSING, "uuid": e.uuid, "agent": None, "outdated": False,
           "path": at.path if at else e.place, "state": "stopped"}
    if nodes:
        row |= {"machine": at.label if at else registry.LOCAL, "reached": False, "problem": "", "seen": registry.seen().get(e.uuid)}
    return row


def _add_moving(rows: list[dict]) -> None:
    """The moves begun on this machine, and the project of this folder when it is in migration: also when the registry has no
    entry for them just now."""
    lines, begun = moving_lines(), moves()
    for p in rows:
        if p["uuid"] in lines:
            p["migration"] = lines[p["uuid"]]
    known = {p["uuid"] for p in rows}
    missing = [{"project": begun[u]["name"], "uuid": u, "path": begun[u]["source"], "migration": lines[u]} for u in lines if u not in known]
    if (root := find_root(Path.cwd())) and (line := in_migration(root)):
        try:
            m = Manifest.load(root)
        except ManifestError:
            m = None
        if m and m.uuid not in known | set(lines):
            missing.append({"project": m.name, "uuid": m.uuid, "path": str(root), "migration": line})
    rows += [{"agent": None, "outdated": False, **p} for p in missing]


def _shown(p: dict, handles: list[tuple[str, str]]) -> dict:
    """A row of the table."""
    machine = p.get("machine", registry.LOCAL)
    note = p.get("problem", "")
    if note and p["seen"]:
        note += f" since {local_time(p['seen'])}" if note == "not reached" else f", seen {local_time(p['seen'])}"
    agent = f"{p['agent']}, outdated" if p["agent"] and p["outdated"] else p["agent"]
    return {**p, "uuid": projects.shorten(p["uuid"], handles), "node": (registry.node(None) if machine == registry.LOCAL else machine) + (f" ({note})" if note else ""),
            "path": home(p["path"]) if machine == registry.LOCAL else p["path"], "agent": "in migration" if p.get("migration") else agent}


def local_time(text: str) -> str:
    try:
        return f"{datetime.fromisoformat(text).astimezone():%Y-%m-%d %H:%M}"
    except ValueError:
        return text


def tasks(project: Project, closed: bool, as_json: bool) -> None:
    """List open tasks: what is in progress first, then blocked, then the rest by priority."""
    try:
        found = project.tasks.list()
    except PartError as e:
        raise click.ClickException(str(e)) from None
    rank = {s: n for n, s in enumerate(ORDER)}
    rows = sorted((t for t in found if closed or t.status != "closed"), key=lambda t: (rank.get(t.status, 2), t.priority))
    show([{"id": t.id, "status": t.status, "priority": t.priority if as_json else f"P{t.priority}", "title": t.title} for t in rows],
         ("id", "status", "priority", "title"), as_json, "no open tasks")


def pages(project: Project, as_json: bool) -> None:
    """List the wiki pages."""
    show([{"page": f"wiki/{p.id}.md", "updated": project.wiki.get(p.id).dated, "title": p.title} for p in project.wiki.list()],
         ("page", "updated", "title"), as_json, "no pages")


def presentations(project: Project, as_json: bool) -> None:
    """List the presentations, newest first."""
    show([{"presentation": f"slides/{d.id}", "date": d.date, "slides": d.count, "title": d.title} for d in project.presentations.list()],
         ("presentation", "date", "slides", "title"), as_json, "no presentations")
