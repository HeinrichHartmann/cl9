"""Tasks in a Todoist project (ADR 0014), through Todoist's own CLI `td` and its login. One cl9 project is one
Todoist project, known by its id; everything else in the account is the owner's and never touched."""

from __future__ import annotations

import datetime as dt
import json
import shutil
from collections.abc import Callable

from .. import env
from ..actions import Action
from ..manifest import MANIFEST
from ..parts import ERROR, OK, WARN, Finding, Findings, Plan, Rows, Tasks, TasksError
from .process import Timeout, capture

LABELS = ("in_progress", "blocked")  # Todoist has only open and done: these labels are the states in between
CLOSED_DAYS = 90  # Todoist searches completed tasks over at most 3 months


def _td(*args: str) -> dict:
    """Run td with --json. It prints errors as JSON or text."""
    try:
        r = capture([env.td(), *args, "--json"], timeout=20)
    except FileNotFoundError:
        raise TasksError("`td` not on PATH: npm install -g @todoist/cli") from None
    except Timeout:
        raise TasksError("Todoist did not answer within 20 s") from None
    try:
        out = json.loads(r.stdout or r.stderr)
    except ValueError:
        out = None
    if r.returncode != 0:
        said = out.get("error") if isinstance(out, dict) else None
        text = said.get("message") if isinstance(said, dict) else (r.stderr or r.stdout).strip().split("\n")[0]
        raise TasksError(f"td {' '.join(args[:2])}: {text or 'failed'}")
    if not isinstance(out, dict):
        raise TasksError(f"td {' '.join(args[:2])} printed something that is not JSON")
    return out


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


class Todoist(Tasks):
    @property
    def id(self) -> str:
        return self.project.spec.tasks_project

    def status(self) -> str:
        """The project's name in Todoist; an error when it does not exist or is not this account's."""
        return str(_td("project", "view", f"id:{self.id}")["name"])

    def check(self) -> Findings:
        if shutil.which(env.td()) is None:
            return [Finding(ERROR, "tasks", "`td` not on PATH", "npm install -g @todoist/cli, then td auth login")]
        if not self.id:
            return [Finding(ERROR, "tasks", "no Todoist project recorded", "cl9 doctor --fix")]
        try:
            return [Finding(OK, "tasks", f"Todoist project {self.status()!r}")]
        except TasksError as e:
            return [Finding(WARN, "tasks", f"could not read the Todoist project: {e}")]

    def plan(self) -> Plan:
        """Create the project's Todoist project and record its id. One that has the name already is the owner's: never taken over."""
        if self.id:
            return []
        p, name = self.project, self.project.spec.name
        try:
            taken = next((x["id"] for x in _td("project", "list", "--all")["results"] if x["name"].casefold() == name.casefold()), "")
        except TasksError as e:
            return [Action("skip", "Todoist", str(e))]
        if taken:
            return [Action("skip", "Todoist", f"there is a project {name!r} already: to use it, set project = \"{taken}\" under [tasks] in {MANIFEST}")]

        def apply() -> None:
            p.spec.tasks_project = str(_td("project", "create", "--name", name)["id"])
            p.save()
            p.write_context()  # names the id

        return [Action("run", "Todoist", f"create project {name!r}", apply, [p.path / MANIFEST])]

    def brief(self) -> str:
        return f"""- Tasks: Todoist project id:{self.id or "(not created yet: `cl9 doctor --fix`)"}, through `td` (`td task --help`). No TODO files.
  Open: `td task list --project id:{self.id} --json`. Add: `td task add "TITLE" --project id:{self.id} --description TEXT`.
  Notes: `td comment add id:TASK --content TEXT`. Done: `td task complete id:TASK`. Label a task `in_progress` when you start it and
  `blocked` when it waits (`td task update id:TASK --labels ...` replaces all its labels). The owner reads and edits these tasks on the
  phone. The login reaches the owner's whole Todoist: stay in this project."""

    def list(self) -> Rows:
        """Open tasks, and those completed lately."""
        if not self.id:
            raise TasksError("No Todoist project yet: run `cl9 doctor --fix`.")
        since = (dt.datetime.now(dt.UTC).date() - dt.timedelta(days=CLOSED_DAYS)).isoformat()
        sel = ("--project", f"id:{self.id}", "--all", "--full")
        found = _td("task", "list", *sel)["results"] + _td("completed", "list", "--since", since, *sel)["results"]
        return [_issue(t) for t in found]

    def comments(self, task: str, listed: Callable[[], Rows]) -> Rows:
        if all(t["id"] != task for t in listed()):  # td would answer for any task of the account
            raise KeyError(task)
        return [{"id": c["id"], "author": "", "created_at": c.get("postedAt"), "text": c.get("content") or ""}
                for c in _td("comment", "list", f"id:{task}", "--all", "--full")["results"]]

    def signature(self) -> None:
        return None
