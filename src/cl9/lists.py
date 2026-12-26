"""The `list` commands: all projects, and one project's tasks, wiki pages and presentations.
They read through `ui.live`, so the terminal and the web UI always show the same."""

from __future__ import annotations

import json
from pathlib import Path

import click

from . import projects, status
from .manifest import Manifest
from .ui.live import Live

ORDER = ("in_progress", "blocked", "open", "closed")


def table(rows: list[tuple], head: tuple[str, ...]) -> None:
    """Aligned columns; the last one is as long as it is."""
    cells = [head, *[tuple(str(c) for c in r) for r in rows]]
    width = [max(len(r[i]) for r in cells) for i in range(len(head) - 1)]
    for n, r in enumerate(cells):
        line = "  ".join([*(c.ljust(w) for c, w in zip(r, width, strict=False)), r[-1]])
        click.echo(click.style(line, dim=True) if n == 0 else line)


def _show(data: list[dict], keys: tuple[str, ...], as_json: bool, empty: str) -> None:
    if as_json:
        click.echo(json.dumps(data))
    elif data:
        table([tuple(d[k] or "-" for k in keys) for d in data], tuple(k.upper() for k in keys))
    else:
        click.echo(empty)


def _home(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path.startswith(home + "/") else path


def all_projects(removed: bool) -> list[dict]:
    out = []
    for e, m in projects.registered(removed):
        root = Path(e.path)
        rec = status.master_pid(root, m) if m else None
        agent = "removed" if e.removed else rec.state if rec else None
        out.append({"id": e.id, "project": m.name if m else "-" if e.removed else "(manifest missing)", "agent": agent, "path": e.path})
    return out


def _task_status(i: dict) -> str:
    """As the board's columns: an open task that waits for another one is blocked."""
    waits = i["status"] == "open" and i.get("ready") is False and i.get("dependency_count")
    return "blocked" if waits else i["status"]


def tasks(root: Path, m: Manifest, closed: bool) -> list[dict]:
    t = Live(root, m.tasks_provider, m.tasks_project).tasks()
    if t["state"] != "ok":
        raise click.ClickException(t["hint"])
    out = [{"id": i["id"], "status": _task_status(i), "priority": i.get("priority"), "title": i["title"]} for i in t["issues"]]
    rank = {s: n for n, s in enumerate(ORDER)}
    return sorted((i for i in out if closed or i["status"] != "closed"),
                  key=lambda i: (rank.get(i["status"], 2), 9 if i["priority"] is None else i["priority"]))


def _json(f):
    return click.option("--json", "as_json", is_flag=True, help="Print a JSON array")(f)


def commands(main: click.Group, require_root) -> None:
    @main.command("list")
    @click.option("--all", "removed", is_flag=True, help="Also entries removed from the index")
    @_json
    def list_(removed: bool, as_json: bool) -> None:
        """List all projects: what each agent is doing, and the folder."""
        data = all_projects(removed)
        if not as_json:
            data = [{**d, "path": _home(d["path"])} for d in data]
        _show(data, ("id", "project", "agent", "path"), as_json, "no projects yet: `cl9 init`")

    @main.group()
    def task() -> None:
        """This project's tasks, in beads or Todoist."""

    @task.command("list")
    @click.option("--all", "closed", is_flag=True, help="Also closed tasks")
    @_json
    def task_list(closed: bool, as_json: bool) -> None:
        """List open tasks: what is in progress first, then blocked, then the rest by priority."""
        root, m = require_root()
        _show([{**t, "priority": t["priority"] if as_json else f"P{t['priority']}"} for t in tasks(root, m, closed)],
              ("id", "status", "priority", "title"), as_json, "no open tasks")

    @main.group()
    def wiki() -> None:
        """This project's knowledge, in wiki/."""

    @wiki.command("list")
    @_json
    def wiki_list(as_json: bool) -> None:
        """List the wiki pages."""
        root, _ = require_root()
        _show([{"page": f"wiki/{p['rel']}", "updated": p["updated"], "title": p["title"]} for p in Live(root, "none").wiki],
              ("page", "updated", "title"), as_json, "no pages")

    @main.group()
    def presentation() -> None:
        """This project's presentations, in slides/."""

    @presentation.command("list")
    @_json
    def presentation_list(as_json: bool) -> None:
        """List the presentations, newest first."""
        root, _ = require_root()
        lv = Live(root, "none")
        _show([{"presentation": f"slides/{d['deck']}", "date": d["date"], "slides": len(lv.decks[d["deck"]]["slides"]), "title": d["title"]}
               for d in lv.slides], ("presentation", "date", "slides", "title"), as_json, "no presentations")
