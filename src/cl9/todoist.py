"""Tasks in a Todoist project (ADR 0014), through Todoist's own CLI `td` and its login. One cl9 project is one
Todoist project, known by its id; everything else in the account is the owner's and never touched."""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import subprocess

from . import env

ID = re.compile(r"[A-Za-z0-9]+")
LABELS = ("in_progress", "blocked")  # Todoist has only open and done: these labels are the states in between
CLOSED_DAYS = 90  # Todoist searches completed tasks over at most 3 months


class TodoistError(RuntimeError):
    pass


def available() -> bool:
    return shutil.which(env.td()) is not None


def _td(*args: str) -> dict:
    """Run td with --json. It prints errors as JSON or text."""
    try:
        r = subprocess.run([env.td(), *args, "--json"], check=False, capture_output=True, text=True, timeout=20)
    except FileNotFoundError:
        raise TodoistError("`td` not on PATH: npm install -g @todoist/cli") from None
    except subprocess.TimeoutExpired:
        raise TodoistError("Todoist did not answer within 20 s") from None
    try:
        out = json.loads(r.stdout or r.stderr)
    except ValueError:
        out = None
    if r.returncode != 0:
        said = out.get("error") if isinstance(out, dict) else None
        text = said.get("message") if isinstance(said, dict) else (r.stderr or r.stdout).strip().split("\n")[0]
        raise TodoistError(f"td {' '.join(args[:2])}: {text or 'failed'}")
    if not isinstance(out, dict):
        raise TodoistError(f"td {' '.join(args[:2])} printed something that is not JSON")
    return out


def name_of(project: str) -> str:
    """The project's name in Todoist; an error when it does not exist or is not this account's."""
    return str(_td("project", "view", f"id:{project}")["name"])


def find(name: str) -> str:
    """The id of a project with this name (any case), else empty."""
    return next((p["id"] for p in _td("project", "list", "--all")["results"] if p["name"].casefold() == name.casefold()), "")


def create(name: str) -> str:
    return str(_td("project", "create", "--name", name)["id"])


def _issue(t: dict) -> dict:
    """A task in the shape the UI knows from beads."""
    labels = t.get("labels") or []
    done = bool(t.get("completedAt") or t.get("checked"))
    status = "closed" if done else next((x for x in reversed(LABELS) if x in labels), "open")
    due = (t.get("due") or {}).get("date") or ""
    return {"id": t["id"], "title": t["content"], "description": t.get("description") or "", "status": status, "ready": True,
            "priority": 5 - t.get("priority", 1),  # the API counts p1 as 4
            "issue_type": f"due {due[:10]}" if due and not done else "subtask" if t.get("parentId") else "task",
            "labels": [x for x in labels if x not in LABELS],
            "created_at": t.get("addedAt"), "updated_at": t.get("completedAt") or t.get("updatedAt"), "closed_at": t.get("completedAt"),
            "comments_unknown": True}  # td does not say how many there are


def issues(project: str) -> list[dict]:
    """Open tasks, and those completed lately."""
    since = (dt.datetime.now(dt.UTC).date() - dt.timedelta(days=CLOSED_DAYS)).isoformat()
    sel = ("--project", f"id:{project}", "--all", "--full")
    found = _td("task", "list", *sel)["results"] + _td("completed", "list", "--since", since, *sel)["results"]
    return [_issue(t) for t in found]


def comments(task: str) -> list[dict]:
    return [{"id": c["id"], "author": "", "created_at": c.get("postedAt"), "text": c.get("content") or ""}
            for c in _td("comment", "list", f"id:{task}", "--all", "--full")["results"]]
