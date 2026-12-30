"""The `list` commands: all projects, and one project's tasks, wiki pages and presentations.
They ask the project's parts, as the web UI does, so both always show the same."""

from __future__ import annotations

import json
from pathlib import Path

import click

from . import projects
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


def everything(as_json: bool) -> None:
    out, reg = [], projects.registered()
    for e, m in reg:
        agent = Project(Path(e.path), m).agent if m else None
        rec = agent.status() if agent else None
        outdated = bool(rec and agent and agent.outdated())
        out.append({"project": m.name if m else "(manifest missing)",
                    "uuid": e.uuid if as_json else projects.short(e.uuid, reg),
                    "agent": (rec.state if as_json or not outdated else f"{rec.state}, outdated") if rec else None,
                    **({"outdated": outdated} if as_json else {}), "path": e.path if as_json else _home(e.path)})
    show(out, ("project", "uuid", "agent", "path"), as_json, "no projects yet: `cl9 init`")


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
