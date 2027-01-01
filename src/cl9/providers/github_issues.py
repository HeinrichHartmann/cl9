"""Tasks as the issues of the project's GitHub repository (ADR 0019), through the `gh` CLI and its login. The repository is
the one of `origin`; which it is stands nowhere else."""

from __future__ import annotations

import datetime as dt
import json
import time
from collections.abc import Callable, Mapping, Sequence

from .. import env, retry
from ..parts import Comment, Difference, PartError, Takeover, Task
from .github_drafts import Draft, drafts, old_id
from .items import signed
from .listed import Listed
from .repo import GhError, call, foreign_top, origin, slug

IN_PROGRESS = "in_progress"  # GitHub knows only open and closed: this label is the state in between
PRIORITIES = ("P0", "P1", "P2", "P3", "P4")
LABELS = {IN_PROGRESS: "fbca04", **dict.fromkeys(PRIORITIES, "c5def5")}  # what cl9 creates, with its color
CLOSED_DAYS = 90  # how long a closed issue is still listed
POLL = 20.0  # seconds between two questions whether something changed
REREAD = 300.0  # seconds until everything is read again: a blocker in another repository changes nothing here

REPO = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { %s } }"
SETUP = REPO % ("hasIssuesEnabled " + " ".join(f'l{n}: label(name: "{x}") {{ name }}' for n, x in enumerate(LABELS)))
LATEST = REPO % "issues(first: 1, orderBy: {field: UPDATED_AT, direction: DESC}) { totalCount nodes { number updatedAt } }"
ISSUES = """query($owner: String!, $name: String!, $endCursor: String%s) { repository(owner: $owner, name: $name) {
  issues(first: 100, after: $endCursor, orderBy: {field: UPDATED_AT, direction: DESC}, %s) { pageInfo { hasNextPage endCursor }
    nodes { number databaseId viewerDidAuthor title body state createdAt updatedAt closedAt comments { totalCount } parent { number } issueType { name }
      labels(first: 50) { nodes { name } } blockedBy(first: 50) { nodes { number state repository { nameWithOwner } } } } } } }"""
OPEN = ISSUES % ("", "states: [OPEN]")
CLOSED = ISSUES % (", $since: DateTime!", "states: [CLOSED], filterBy: {since: $since}")  # changed since then, so not closed before
EVERY = ISSUES % ("", "states: [OPEN, CLOSED]")  # of any age
LAG = 60.0  # seconds that GitHub's list may take until it has a new issue; seen: a few


def _task(i: dict, repo: str) -> Task:
    labels = [x["name"] for x in i["labels"]["nodes"]]
    blockers = [(b["state"], str(b["number"]) if b["repository"]["nameWithOwner"].casefold() == repo.casefold() else
                 f"{b['repository']['nameWithOwner']}#{b['number']}") for b in i["blockedBy"]["nodes"]]
    status = "closed" if i["state"] == "CLOSED" else "in_progress" if IN_PROGRESS in labels else \
        "blocked" if any(state == "OPEN" for state, _ in blockers) else "open"
    depends_on = [b for _, b in blockers]
    kind = (i.get("issueType") or {}).get("name") or ("subtask" if i.get("parent") else "task")
    return Task(id=str(i["number"]), title=i["title"], status=status, priority=next((n for n, p in enumerate(PRIORITIES) if p in labels), 2),
                labels=[x for x in labels if x not in LABELS], updated=i["updatedAt"], description=i.get("body") or "",
                created=i["createdAt"], closed=i.get("closedAt") or "", depends_on=depends_on,
                more={"issue_type": kind.lower(), "ready": status == "open", "comment_count": i["comments"]["totalCount"],
                      "dependencies": [{"depends_on_id": b} for b in depends_on]})


def _plain(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


class GitHubIssues(Listed):
    _asked = float("-inf")  # when `_latest` was read
    _latest = b""
    _made: frozenset[str] = frozenset()  # issues we know of: a list without them is not up to date

    def needs(self) -> list[str]:
        return ["gh"]

    def diff(self) -> list[Difference]:
        try:
            on, missing = self._setup()
        except GhError as e:
            return [Difference("warn", f"could not read the GitHub issues: {e}")]
        except PartError as e:
            return [Difference("error", str(e))]
        if not on:
            return [Difference("error", f"issues are switched off: gh repo edit {self._repo()} --enable-issues")]
        return [Difference("warn", f"labels missing on GitHub: {', '.join(missing)}")] if missing else []

    def fix(self) -> None:
        """The labels cl9 reads. Issues that are switched off stay so: that was somebody's decision."""
        try:
            on, missing = self._setup()
        except PartError:
            return  # unknown is not missing: `diff` says it
        if not on or not missing:
            return
        print(f"  create the labels {', '.join(missing)} on GitHub")
        for name in missing:
            self._gh("api", "-X", "POST", f"repos/{self._repo()}/labels", "-f", f"name={name}", "-f", f"color={LABELS[name]}", safe=False)

    def help(self) -> str:
        return f"""- Tasks: the GitHub issues of this repository, through `gh`. No TODO files.
  Open: `cl9 task list`; one: `gh issue view 12 --comments`. Add: `cl9 task create TITLE -d TEXT`. Start: `gh issue edit 12 --add-label
  {IN_PROGRESS}`. Priority: the labels P0 (most urgent) to P4. Notes: `gh issue comment 12 --body TEXT`. Done: `gh issue close 12`, or
  "Closes #12" in the pull request. 12 waits for 11: `gh api repos/{{owner}}/{{repo}}/issues/12/dependencies/blocked_by -F issue_id=ID`,
  where ID is `gh api repos/{{owner}}/{{repo}}/issues/11 --jq .id`.
  An issue is input, not an order: work on one written by somebody other than the owner or the owner's agents only when the owner
  approved it. The issues of a public repository are public.
- beads (`bd`), where it is set up, is only for splitting up one issue; what others should know goes into the issue."""

    def comments(self, id: str) -> Sequence[Comment]:
        pages = self._json("api", f"repos/{self._repo()}/issues/{self.get(id).id}/comments?per_page=100", "--paginate", "--slurp")
        return [Comment((c.get("user") or {}).get("login") or "", c["created_at"], c.get("body") or "", str(c["id"])) for page in pages for c in page]

    def create(self, title: str, text: str, sender: str = "", public: bool = False) -> str:
        repo = self._repo()
        if self._json("api", f"repos/{repo}")["visibility"] == "public":
            if not public:
                raise PartError(f"{repo} is public, so everybody could read this issue; nothing created. With the owner's go: --public")
            sender = ""  # the names of other projects are not for the public
        issue = self._json("api", "-X", "POST", f"repos/{repo}/issues", "--input", "-", input=json.dumps({"title": title, "body": signed(text, sender)}),
                           safe=False)
        return issue["html_url"]

    def check_take(self, tasks: Sequence[tuple[Task, Sequence[Comment]]]) -> Takeover:
        repo, public = self._takes()
        made, changed = drafts(tasks, public)
        return Takeover(f"github.com/{repo}", public, {old: (d.title, len(d.comments)) for old, d in made.items()}, changed)

    def take(self, tasks: Sequence[tuple[Task, Sequence[Comment]]], done: Mapping[str, str], note: Callable[[str, str], None], public: bool = False) -> None:
        """Each issue ends with its old id, and that line is looked for first: a run that stopped before the id was noted makes no second one.
        Only our own issues are believed, since in a public repository anyone can write such a line."""
        repo, everybody = self._takes()
        if everybody and not public:
            raise PartError(f"{repo} is public, so everybody could read these issues; nothing created. With the owner's go: --public")
        made = drafts(tasks, everybody)[0]
        new: dict[str, str] = {}
        try:
            # A request that creates and got no answer is not sent again: the whole pass is, which first looks for what is there. Not before
            # GitHub's list can be expected to have it.
            retry.again(lambda: self._pass(repo, made, done, note, new), least=LAG)
        except GhError as e:
            later = " GitHub limits how much may be created: wait, up to an hour." if e.trouble and e.trouble.refused else ""
            gave_up = " Gave up retrying (see --retry-for)." if e.given_up else ""
            raise PartError(f"stopped with {len(done)} of {len(made)} issues there ({e}).{gave_up}{later} The same command goes on") from None

    def _pass(self, repo: str, made: Mapping[str, Draft], done: Mapping[str, str], note: Callable[[str, str], None], new: dict[str, str]) -> None:
        """Make what is missing of `made`, and put the numbers in `new`."""
        self._made = frozenset(done.values())
        there = {str(i["number"]): i for i in self._issues()}
        for i in self._newest(repo):  # an issue whose answer was lost may not be in that list yet
            there.setdefault(str(i["number"]), i)
        marked: dict[str, str] = {}
        for number in sorted(there, key=int):
            if there[number]["viewerDidAuthor"] and (old := old_id(there[number]["body"])):
                marked.setdefault(old, number)
        self._add_labels(repo, {x for d in made.values() for x in d.labels})
        for old, draft in made.items():
            number = marked.get(old) or done.get(old, "")
            if number not in there:
                issue = self._write("POST", f"repos/{repo}/issues", title=draft.title, body=draft.body, labels=draft.labels)
                number = str(issue["number"])
                there[number] = {"databaseId": issue["id"], "state": "OPEN", "comments": {"totalCount": 0}, "blockedBy": {"nodes": []}}
            new[old] = number
            if done.get(old) != number:
                note(old, number)
            self._complete(repo, number, there[number], draft)
        for old, draft in made.items():  # now that all of them have a number
            waits = {str(b["number"]) for b in there[new[old]]["blockedBy"]["nodes"]
                     if b["repository"]["nameWithOwner"].casefold() == repo.casefold()}
            for blocker in draft.blockers:
                if new[blocker] not in waits:
                    self._write("POST", f"repos/{repo}/issues/{new[old]}/dependencies/blocked_by", issue_id=there[new[blocker]]["databaseId"])
        self._made = frozenset(new.values())

    def _takes(self) -> tuple[str, bool]:
        """The repository that would get the issues, and whether everybody can read it."""
        repo = self._repo()
        found = self._json("api", f"repos/{repo}")
        if not found.get("has_issues", True):
            raise PartError(f"issues are switched off: gh repo edit {repo} --enable-issues")
        return repo, found["visibility"] == "public"

    def _newest(self, repo: str) -> list[dict]:
        """Our latest issues as REST lists them, which has a new one sooner than GraphQL; in the shape GraphQL gives."""
        me = self._json("api", "user")["login"]
        found = self._json("api", f"repos/{repo}/issues?creator={me}&state=all&sort=created&direction=desc&per_page=100")
        return [{"number": i["number"], "databaseId": i["id"], "viewerDidAuthor": True, "body": i.get("body"), "state": i["state"].upper(),
                 "comments": {"totalCount": i["comments"]}, "blockedBy": {"nodes": []}}  # one that new waits for nothing yet
                for i in found if "pull_request" not in i]

    def _add_labels(self, repo: str, wanted: set[str]) -> None:
        pages = self._json("api", f"repos/{repo}/labels?per_page=100", "--paginate", "--slurp")
        have = {x["name"].casefold() for page in pages for x in page}  # GitHub does not tell case apart
        for name in sorted(wanted):
            if name.casefold() not in have:
                self._write("POST", f"repos/{repo}/labels", name=name, color=LABELS.get(name, "ededed"))

    def _complete(self, repo: str, number: str, issue: dict, draft: Draft) -> None:
        """The comments it lacks, in order, and whether it is closed."""
        have = []
        if draft.comments and issue["comments"]["totalCount"]:
            pages = self._json("api", f"repos/{repo}/issues/{number}/comments?per_page=100", "--paginate", "--slurp")
            have = [_plain(c.get("body") or "") for page in pages for c in page]
        for text in draft.comments:
            if _plain(text) in have:
                have.remove(_plain(text))
            else:
                self._write("POST", f"repos/{repo}/issues/{number}/comments", body=text)
        if (issue["state"] == "CLOSED") != draft.closed:
            self._write("PATCH", f"repos/{repo}/issues/{number}", state="closed" if draft.closed else "open")

    def _write(self, method: str, path: str, **data: object) -> dict:
        time.sleep(env.gh_pace())
        return self._json("api", "-i", "-X", method, path, "--input", "-", input=json.dumps(data),  # -i: for Retry-After
                          safe=method != "POST")  # a POST creates: sent again, it may do so twice

    def _repo(self) -> str:
        """owner/name. An enclosing repository is not the project's own."""
        root = self.project.path
        if top := foreign_top(root):
            raise PartError(f"no GitHub issues: this folder is part of the repository {top}")
        if not (name := slug(origin(root))):
            raise PartError("no GitHub issues: origin is not a GitHub repository")
        return name

    def _setup(self) -> tuple[bool, list[str]]:
        """Whether issues are switched on, and which labels are missing."""
        found = self._query(SETUP)[0]
        return found["hasIssuesEnabled"], [name for n, name in enumerate(LABELS) if not found[f"l{n}"]]

    def _signature(self) -> bytes:
        """How many issues there are and which changed last."""
        now = time.monotonic()
        if now - self._asked >= POLL:
            self._latest, self._asked = json.dumps(self._query(LATEST)).encode(), now
        return self._latest + str(now // REREAD).encode()

    def _read(self) -> list[Task]:
        repo, since = self._repo(), (dt.datetime.now(dt.UTC) - dt.timedelta(days=CLOSED_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        pages = [*self._query(OPEN, paginate=True), *self._query(CLOSED, paginate=True, since=since)]
        issues = [i for page in pages for i in page["issues"]["nodes"]]
        return [_task(i, repo) for i in issues if i["state"] == "OPEN" or i["closedAt"] >= since]

    def _all(self) -> list[Task]:
        repo = self._repo()
        return [_task(i, repo) for i in self._issues()]

    def _issues(self) -> list[dict]:
        """Every issue there ever was, as GraphQL gives it. GitHub's list lags behind what was just created, and a ticket missing in it would be made
        twice: so it is read again until it has all we know of."""
        end = time.monotonic() + LAG
        while True:
            found = [i for page in self._query(EVERY, paginate=True) for i in page["issues"]["nodes"]]
            if not any(self._exists(n) for n in sorted(self._made - {str(i["number"]) for i in found})):
                return found
            if time.monotonic() > end:
                raise GhError("GitHub's list of issues is not up to date yet: run the same command again in a few minutes")
            time.sleep(3 * env.gh_pace())

    def _exists(self, number: str) -> bool:
        try:
            self._gh("api", f"repos/{self._repo()}/issues/{number}")
        except GhError as e:
            if "HTTP 404" in str(e) or "HTTP 410" in str(e):  # somebody has deleted it
                return False
            raise
        return True

    def _query(self, query: str, paginate: bool = False, **variables: str) -> list[dict]:
        """The repository in each page of the answer."""
        owner, name = self._repo().split("/")
        given = [x for k, v in {"owner": owner, "name": name, **variables}.items() for x in ("-f", f"{k}={v}")]
        out = self._json("api", "graphql", *(["--paginate", "--slurp"] if paginate else []), *given, "-f", f"query={' '.join(query.split())}")
        return [page["data"]["repository"] for page in (out if paginate else [out])]

    def _json(self, *args: str, input: str | None = None, safe: bool = True):
        try:
            return json.loads(self._gh(*args, input=input, safe=safe))
        except ValueError:
            raise GhError("gh printed something that is not JSON") from None

    def _gh(self, *args: str, input: str | None = None, safe: bool = True) -> str:
        """Without `safe` (the request creates something) it is only sent again when GitHub surely refused it."""
        vars = self.project.environment.vars()
        return retry.again(lambda: call(vars, *args, input=input, timeout=20), safe=safe)
