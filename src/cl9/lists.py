"""The `list` commands: all projects, and one project's tasks, wiki pages and presentations.
They ask the project's parts, as the web UI does, so both always show the same."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import click

from . import projects, remotes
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


def _home(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path.startswith(home + "/") else path


def _here(reg: projects.Registered) -> list[dict]:
    """The projects of this machine, as `--local list --json` gives them: other machines read this, so fields are only added."""
    out = []
    for e, m in reg:
        agent = Project(Path(e.path), m).agent if m else None
        rec = agent.status() if agent else None
        out.append({"project": m.name if m else "(manifest missing)", "uuid": e.uuid, "agent": rec.state if rec else None,
                    "outdated": bool(rec and agent and agent.outdated()), "path": e.path})
    return out


def everything(as_json: bool, local: bool) -> None:
    """All projects; with remotes, and not `local`, also theirs, each with the machine it is on."""
    others = {} if local else remotes.load()
    reg = projects.registered()
    out = _here(reg)
    keys = ("project", "uuid", "agent", "path")
    if others:
        out = _everywhere(out, remotes.ask_all(others))
        keys = ("project", "uuid", "machine", "agent", "path")
    if as_json:
        show(out, keys, True, "")
        return
    handles = [(p["uuid"], "" if p["project"] == "(manifest missing)" else p["project"]) for p in out]
    rows = []
    for p in out:
        there = p.get("machine", remotes.LOCAL) != remotes.LOCAL
        rows.append({**p, "uuid": projects.shorten(p["uuid"], handles), "path": p["path"] if there else _home(p["path"]),
                     "agent": f"{p['agent']}, outdated" if p["agent"] and p["outdated"] else p["agent"]})
        if there and not p["reached"]:
            rows[-1]["machine"] += f" (not reached, seen {datetime.fromisoformat(p['seen']).astimezone():%Y-%m-%d %H:%M})"
    show(rows, keys, False, "no projects yet: `cl9 init`")


def _everywhere(out: list[dict], answers: list[remotes.Answer]) -> list[dict]:
    """This machine's rows and the remotes' as one list by name. What is wrong with a remote, and a uuid that is on two
    machines, is told on stderr."""
    out = [{**p, "machine": remotes.LOCAL, "reached": True, "seen": None} for p in out]
    for a in answers:
        if a.problem:
            click.echo(f"{a.remote.name}: {a.problem}: {a.detail}" + ("" if a.seen else "; nothing is known of its projects"), err=True)
        out += [{**p, "machine": a.remote.name, "reached": not a.problem, "seen": a.seen if a.problem else None} for p in a.rows]
    places: dict[str, list[str]] = {}
    for p in out:
        places.setdefault(p["uuid"].casefold(), []).append(p["machine"])
    for uuid, on in places.items():
        if len(on) > 1:
            click.echo(f"conflict: {uuid} is on {' and '.join(on)}", err=True)
    return sorted(out, key=lambda p: (p["project"].casefold(), p["uuid"]))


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
