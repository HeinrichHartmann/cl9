"""Tasks in a Linear project (ADR 0017), through the `linear` CLI (schpet/linear-cli) and its login. One cl9 project is one
Linear project, known by the id at the end of its URL; everything else in the workspace is not cl9's and never touched.

cl9 asks through `linear api`, which sends a GraphQL query: that is Linear's own interface, so cl9 does not depend on what the
CLI's other commands print. It runs in the project's folder, where a `.linear.toml` may name the workspace and the team."""

from __future__ import annotations

import datetime as dt
import json
import time
from collections.abc import Sequence
from typing import Any

from .. import env, retry
from ..manifest import STANDARD
from ..parts import Comment, Difference, PartError, Task
from ..state import STATE
from .listed import Listed
from .process import Timeout, capture, found

INSTALL = "`linear` not on PATH: brew install schpet/tap/linear, then linear auth login"
CLOSED = ("completed", "canceled", "duplicate")  # the types of a team's statuses; their names are the team's own
CLOSED_DAYS = 90  # how long a closed task is still listed
POLL = 20.0  # seconds between two questions whether something changed
REREAD = 300.0  # seconds until everything is read again: a new blocker may not change the task's own time

PROJECT = "query($id: String!) { project(id: $id) { slugId trashed } }"
NAMED = "query($name: String!) { projects(first: 1, filter: {name: {eqIgnoreCase: $name}}) { nodes { slugId } } }"
TEAMS = "query { teams(first: 250) { nodes { id key } } }"
CREATE = "mutation($name: String!, $team: String!) { projectCreate(input: {name: $name, teamIds: [$team]}) { project { slugId } } }"
COMMENTS = """query($id: String!, $after: String) { issue(id: $id) { comments(first: 100, after: $after) {
  pageInfo { hasNextPage endCursor } nodes { id body createdAt user { name } botActor { name } externalUser { name } } } } }"""
# Linear refuses a query above 10,000 points: each field costs a little, times the size of every list around it.
ISSUES = """query($project: String!, $closed: [String!], $since: DateTimeOrDuration, $after: String) {
  issues(first: %d, after: $after, orderBy: updatedAt, filter: {project: {slugId: {eq: $project}}, or: [
    {state: {type: {nin: $closed}}}, {completedAt: {gte: $since}}, {canceledAt: {gte: $since}}]}) {
    pageInfo { hasNextPage endCursor } nodes { %s } } }"""
TIMES = ISSUES % (250, "id updatedAt")
WHOLE = ISSUES % (50, """identifier title description priority createdAt updatedAt completedAt canceledAt dueDate
      state { type } parent { id } labels(first: 20) { nodes { name } }
      inverseRelations(first: 20) { nodes { type issue { identifier state { type } } } }""")


def _task(i: dict) -> Task:
    kind = i["state"]["type"]
    waits_for = [r["issue"] for r in i["inverseRelations"]["nodes"] if r["type"] == "blocks"]
    waits = any(b["state"]["type"] not in CLOSED for b in waits_for)
    status = "closed" if kind in CLOSED else "in_progress" if kind == "started" else "blocked" if waits else "open"
    due = i.get("dueDate") if status != "closed" else None
    blockers = [b["identifier"] for b in waits_for]
    return Task(id=i["identifier"], title=i["title"], status=status,
                priority=int(i["priority"] or 5) - 1,  # Linear: 1 urgent to 4 low, 0 none; cl9: 0 is the most urgent
                labels=[x["name"] for x in i["labels"]["nodes"]], updated=i["updatedAt"], description=i.get("description") or "",
                created=i["createdAt"], closed=i.get("completedAt") or i.get("canceledAt") or "", depends_on=blockers,
                more={"issue_type": f"due {due}" if due else "subtask" if i.get("parent") else "task", "ready": status == "open",
                      "dependencies": [{"depends_on_id": b} for b in blockers], "comments_unknown": True})


def _said(text: str) -> str:
    """The reason in what `linear` printed when it failed: Linear's JSON, or a line of text."""
    try:
        first = json.loads(text)["errors"][0]
        return (first.get("extensions") or {}).get("userPresentableMessage") or first["message"]
    except (ValueError, LookupError, TypeError, AttributeError):
        return text.strip().split("\n")[0]


class Linear(Listed):
    _asked = float("-inf")  # when `_times` was read
    _times = b""

    def diff(self) -> list[Difference]:
        id = self.project.state.tasks_project
        if not found(env.linear(), self.project.environment.vars()):
            return [Difference("error", INSTALL)]
        if not id and self.project.spec.standard < STANDARD:
            return []  # the id is still where the migration will take it from
        try:
            if id:
                trashed = self._api(PROJECT, id=id)["data"]["project"]["trashed"]
                return [Difference("error", f"the Linear project {id} is in Linear's trash: restore it there")] if trashed else []
            _, why = self._team()
        except PartError as e:
            return [Difference("warn", f"could not read Linear: {e}")]
        return [Difference("error", f"no Linear project recorded{why}")]

    def fix(self) -> None:
        """Create the project's Linear project and record its id. One that has the name already is somebody's: never taken over."""
        p = self.project
        if p.state.tasks_project or not found(env.linear(), p.environment.vars()):
            return
        try:
            team, why = self._team()
        except PartError:
            return  # unknown is not missing: `diff` says it
        if why:
            return
        print(f"  create the Linear project {p.spec.name!r}")
        p.state.tasks_project = self._api(CREATE, name=p.spec.name, team=team)["data"]["projectCreate"]["project"]["slugId"]
        p.state.save(p.path)

    def help(self) -> str:
        id = self.project.state.tasks_project
        return f"""- Tasks: Linear project {id or "(not created yet: `cl9 doctor --fix`)"}, through `linear` (`linear issue --help`). No TODO files.
  Open: `linear issue query --all-teams --project {id or "ID"} --json --limit all`. Add: `linear issue create --project {id or "ID"} --team KEY
  --title TITLE --description TEXT` (`linear team list` has the keys). Start: `linear issue start ENG-123`. Notes: `linear issue comment add
  ENG-123 --body TEXT`. Waits for another: `linear issue relation add ENG-123 blocked-by ENG-124`. Done: `linear issue complete ENG-123`.
  Others may read and edit these tasks, and the login reaches the whole Linear workspace: stay in this project."""

    def comments(self, id: str) -> Sequence[Comment]:
        """Only for a task that was listed: Linear would answer for any task of the workspace."""
        nodes = self._api(COMMENTS, paginate=True, id=self.get(id).id)
        by = lambda c: next((c[k]["name"] for k in ("user", "botActor", "externalUser") if c.get(k)), None) or ""
        return sorted((Comment(by(c), c["createdAt"], c["body"], c["id"]) for c in nodes), key=lambda c: c.created)

    def create(self, title: str, text: str, sender: str = "", public: bool = False) -> str:
        raise PartError("cl9 cannot create tasks in Linear yet: use `linear issue create`")

    def _team(self) -> tuple[str, str]:
        """The team a new project goes to, or why none can be created: every Linear project belongs to a team."""
        name = self.project.spec.name
        if taken := self._api(NAMED, name=name)["data"]["projects"]["nodes"]:
            return "", f": there is a project {name!r} already: to use it, put \"tasks\": {{\"project\": \"{taken[0]['slugId']}\"}} in {STATE}"
        teams = self._api(TEAMS)["data"]["teams"]["nodes"]
        if len(teams) > 1:
            r = self._linear("team", "id")  # the one the CLI is configured for; fails when there is none
            key = r.stdout.strip() if r.returncode == 0 else ""
            teams = [t for t in teams if t["key"].casefold() == key.casefold()]
        if not teams:
            return "", ": Linear has several teams or none: set team_id = \"KEY\" in .linear.toml (`linear team list` has the keys)"
        return teams[0]["id"], ""

    def _signature(self) -> bytes:
        """When each task was changed: few points at Linear, and it also sees tasks that are gone."""
        now = time.monotonic()
        if now - self._asked >= POLL:
            self._times, self._asked = json.dumps(self._issues(TIMES)).encode(), now
        return self._times + str(now // REREAD).encode()

    def _read(self) -> list[Task]:
        """Open tasks, and those closed lately."""
        return [_task(i) for i in self._issues(WHOLE)]

    def _issues(self, query: str) -> list[dict]:
        id = self.project.state.tasks_project
        if not id:
            raise PartError("No Linear project yet: run `cl9 doctor --fix`.")
        since = (dt.datetime.now(dt.UTC).date() - dt.timedelta(days=CLOSED_DAYS)).isoformat()
        return self._api(query, paginate=True, project=id, closed=CLOSED, since=since)

    def _api(self, query: str, paginate: bool = False, **variables: object) -> Any:
        """Send a query. The whole answer, or with `paginate` the nodes of its one list, from all pages. Again while the failure can pass."""
        return retry.again(lambda: self._api_once(query, paginate, **variables), safe=not query.startswith("mutation"))

    def _api_once(self, query: str, paginate: bool, **variables: object) -> Any:
        r = self._linear("api", query, "--variables-json", json.dumps(variables), *(["--paginate"] if paginate else []))
        if r.returncode != 0:
            raise retry.Passing(f"linear api: {_said(r.stdout or r.stderr) or 'failed'}", retry.trouble("Linear", f"{r.stdout}\n{r.stderr}"))
        try:
            out = json.loads(r.stdout)
        except ValueError:
            out = None
        if not isinstance(out, list if paginate else dict):
            raise PartError("linear api printed something unexpected")
        return out

    def _linear(self, *args: str):
        try:
            return capture([env.linear(), *args], cwd=self.project.path, timeout=20, env={**self.project.environment.vars(), "NO_COLOR": "1"})
        except FileNotFoundError:
            raise PartError(INSTALL) from None
        except Timeout:
            said = "Linear did not answer within 20 s"
            raise retry.Passing(said, retry.trouble("Linear", said)) from None
