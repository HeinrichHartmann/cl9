"""Tasks in a Todoist project (ADR 0014), through Todoist's own CLI `td` and its login. One cl9 project is one
Todoist project, known by its id; everything else in the account is the owner's and never touched."""

from __future__ import annotations

import datetime as dt
import json
import time
from collections.abc import Sequence

from .. import env, retry
from ..manifest import STANDARD
from ..parts import Comment, Difference, PartError, Task
from ..state import STATE
from .listed import Listed
from .process import Timeout, capture, found

LABELS = ("in_progress", "blocked")  # Todoist has only open and done: these labels are the states in between
CLOSED_DAYS = 90  # Todoist searches completed tasks over at most 3 months


POLL = 20.0  # seconds between two readings: Todoist cannot tell cheaply whether something changed


def _task(t: dict) -> Task:
    labels = t.get("labels") or []
    closed = t.get("completedAt") or ""
    done = bool(closed or t.get("checked"))
    due = (t.get("due") or {}).get("date") or ""
    kind = f"due {due[:10]}" if due and not done else "subtask" if t.get("parentId") else "task"
    return Task(id=t["id"], title=t["content"], status="closed" if done else next((x for x in reversed(LABELS) if x in labels), "open"),
                priority=5 - t.get("priority", 1),  # the API counts p1 as 4
                labels=[x for x in labels if x not in LABELS], updated=closed or t.get("updatedAt") or "",
                description=t.get("description") or "", created=t.get("addedAt") or "", closed=closed,
                more={"issue_type": kind, "ready": True, "comments_unknown": True})  # td does not say how many there are


class Todoist(Listed):
    def diff(self) -> list[Difference]:
        id = self.project.state.tasks_project
        if not found(env.td(), self.project.environment.vars()):
            return [Difference("error", "`td` not on PATH: npm install -g @todoist/cli, then td auth login")]
        if not id and self.project.spec.standard < STANDARD:
            return []  # the id is still where the migration will take it from
        try:
            if id:
                self._td("project", "view", f"id:{id}")  # an error when it does not exist or is not this account's
                return []
            taken = self._taken()
        except PartError as e:
            return [Difference("warn", f"could not read Todoist: {e}")]
        return [Difference("error", f"no Todoist project recorded: there is a project {self.project.spec.name!r} already: to use it, "
                                    f"put \"tasks\": {{\"project\": \"{taken}\"}} in {STATE}" if taken else "no Todoist project recorded")]

    def fix(self) -> None:
        """Create the project's Todoist project and record its id. One that has the name already is the owner's: never taken over."""
        p = self.project
        if p.state.tasks_project:
            return
        try:
            if self._taken():
                return
        except PartError:
            return  # unknown is not missing: `diff` says it
        print(f"  create the Todoist project {p.spec.name!r}")
        p.state.tasks_project = str(self._td("project", "create", "--name", p.spec.name)["id"])
        p.state.save(p.path)

    def help(self) -> str:
        id = self.project.state.tasks_project
        return f"""- Tasks: Todoist project id:{id or "(not created yet: `cl9 doctor --fix`)"}, through `td` (`td task --help`). No TODO files.
  Open: `td task list --project id:{id} --json`. Add: `td task add "TITLE" --project id:{id} --description TEXT`.
  Notes: `td comment add id:TASK --content TEXT`. Done: `td task complete id:TASK`. Label a task `in_progress` when you start it and
  `blocked` when it waits (`td task update id:TASK --labels ...` replaces all its labels). The owner reads and edits these tasks on the
  phone. The login reaches the owner's whole Todoist: stay in this project."""

    def comments(self, id: str) -> Sequence[Comment]:
        """Only for a task that was listed: td would answer for any task of the account."""
        listed = self._td("comment", "list", f"id:{self.get(id).id}", "--all", "--full")["results"]
        return [Comment("", c.get("postedAt") or "", c.get("content") or "", c["id"]) for c in listed]

    def create(self, title: str, text: str, sender: str = "", public: bool = False) -> str:
        raise PartError("cl9 cannot create tasks in Todoist yet: use `td task add`")

    def _taken(self) -> str:
        """The id of a Todoist project that has this project's name (any case), else empty."""
        name = self.project.spec.name.casefold()
        return next((x["id"] for x in self._td("project", "list", "--all")["results"] if x["name"].casefold() == name), "")

    def _signature(self) -> bytes:
        return str(time.monotonic() // POLL).encode()

    def _read(self) -> list[Task]:
        """Open tasks, and those completed lately."""
        id = self.project.state.tasks_project
        if not id:
            raise PartError("No Todoist project yet: run `cl9 doctor --fix`.")
        since = (dt.datetime.now(dt.UTC).date() - dt.timedelta(days=CLOSED_DAYS)).isoformat()
        sel = ("--project", f"id:{id}", "--all", "--full")
        return [_task(t) for t in self._td("task", "list", *sel)["results"] + self._td("completed", "list", "--since", since, *sel)["results"]]

    def _td(self, *args: str) -> dict:
        """Ask td, again while the failure can pass. What is not `view` or `list` may create something."""
        return retry.again(lambda: self._td_once(*args), safe=args[1] in ("view", "list"))

    def _td_once(self, *args: str) -> dict:
        """Run td with --json. It prints errors as JSON or text."""
        try:
            r = capture([env.td(), *args, "--json"], timeout=20, env=self.project.environment.vars())
        except FileNotFoundError:
            raise PartError("`td` not on PATH: npm install -g @todoist/cli") from None
        except Timeout:
            said = "Todoist did not answer within 20 s"
            raise retry.Passing(said, retry.trouble("Todoist", said)) from None
        try:
            out = json.loads(r.stdout or r.stderr)
        except ValueError:
            out = None
        if r.returncode != 0:
            said = out.get("error") if isinstance(out, dict) else None
            text = said.get("message") if isinstance(said, dict) else (r.stderr or r.stdout).strip().split("\n")[0]
            raise retry.Passing(f"td {' '.join(args[:2])}: {text or 'failed'}", retry.trouble("Todoist", r.stderr or r.stdout))
        if not isinstance(out, dict):
            raise PartError(f"td {' '.join(args[:2])} printed something that is not JSON")
        return out
