"""`cl9 migrate tasks github`, from the fake beads to the fake GitHub."""

import json
import re

import pytest
from click.testing import CliRunner

from cl9 import privileges
from cl9.cli import main
from cl9.migration import RECORD
from cl9.providers import github_drafts

pytestmark = pytest.mark.slow

SIGNED = "Left by the agent of the cl9 project neighbour."


def task(n, status="open", **more):
    return {"id": f"t-{n}", "title": f"ticket {n}", "status": status, "priority": 2, "created_at": f"2026-01-0{n}T10:00:00Z",
            "updated_at": "2026-02-01T00:00:00Z", **({"closed_at": "2026-03-01T00:00:00Z"} if status == "closed" else {}), **more}


def waits(n, *on, kind="blocks"):
    return [{"issue_id": f"t-{n}", "depends_on_id": f"t-{x}", "type": kind} for x in on]


TICKETS = [
    task(1, "closed", close_reason="done long ago"),
    task(2, "in_progress", priority=0, labels=["home", "P1"], description=f"Ask @someone, run `npm i @types/node`.\n\n{SIGNED}",
         design="Small.", issue_type="bug", owner="a@b.invalid"),
    task(3, dependencies=waits(3, 2) + waits(3, 1, kind="parent-child"), dependency_count=1),
    task(4, "deferred", title="long " * 80, description="x" * 70000),
    task(5, "closed", dependencies=waits(5, 4)),
]
COMMENTS = {"t-1": [{"author": "ann", "created_at": "2026-01-02T08:30:00Z", "text": "first"}, {"author": "bo", "created_at": "2026-01-03T08:30:00Z", "text": "second"}],
            "t-3": [{"author": "ann", "created_at": "2026-01-04T08:30:00Z", "text": "third"}]}


@pytest.fixture
def project(sandbox, monkeypatch):
    """With tickets in beads and a repository on the fake GitHub; `cl9` runs in this process, so that the owner can agree."""
    p = sandbox.projects / "garden"
    p.mkdir()
    sandbox.cl9("init", p, "-t", "project", "--storage", "github", "--tasks", "beads", check=False)
    (p / ".beads/list.json").write_text(json.dumps(TICKETS))
    (p / ".beads/ready.json").write_text(json.dumps([{"id": "t-4"}]))
    for id, comments in COMMENTS.items():
        (p / f".beads/comments-{id}.json").write_text(json.dumps(comments))
    for k, v in sandbox.env.items():
        if k.startswith(("CL9_", "FAKE_")):
            monkeypatch.setenv(k, str(v))
    monkeypatch.setattr(privileges, "is_root", lambda: True)
    monkeypatch.chdir(p)
    return p


def migrate(*args):
    return CliRunner().invoke(main, ["migrate", "tasks", "github", *args])


def github(sandbox, **put):
    f = sandbox.github / "garden.json"
    d = {**json.loads(f.read_text()), **put}
    if put:
        f.write_text(json.dumps(d))
    return d


def manifest(p):
    return (p / "cl9.toml").read_text()


def check_all_there(sandbox, p):
    d = github(sandbox)
    issues = d["issues"]
    assert [i["body"].splitlines()[-1] for i in issues] == [f"Old task id: t-{n}" for n in range(1, 6)]
    assert [i["state"] for i in issues] == ["CLOSED", "OPEN", "OPEN", "OPEN", "CLOSED"]
    assert [[b["number"] for b in i["blockedBy"]["nodes"]] for i in issues] == [[], [], [2], [], [4]]
    said = {n: [c["body"] for c in v] for n, v in d["comments"].items()}
    assert said["1"] == ["**ann**, 2026-01-02 08:30\n\nfirst", "**bo**, 2026-01-03 08:30\n\nsecond"] and len(said["3"]) == 1
    assert len(said["4"]) == 1 and said["4"][0].startswith("*The text, continued (2).*")
    assert 'provider = "github"' in manifest(p) and not (p / RECORD).exists() and (p / ".beads/list.json").exists()


def test_everything_is_carried(sandbox, project):
    before = manifest(project)
    r = migrate()
    assert r.exit_code == 0, r.output
    for line in ("3 open and 2 closed tickets, with 3 comments, to github.com/me/garden", "1 dependencies of other kinds",
                 "1 tasks have a state", "1 titles are too long", "1 texts are too long", "1 tasks name somebody with @",
                 "1 labels look like a priority", "not carried over: owner (of 1 tasks)", "old tickets are untouched, with the provider beads"):
        assert line in r.output
    assert "public" not in r.output
    check_all_there(sandbox, project)
    one, two, three, four, _ = github(sandbox)["issues"]
    assert "## Close reason\n\ndone long ago" in one["body"] and "Created 2026-01-01, closed 2026-03-01" in one["body"]
    assert [x["name"] for x in two["labels"]["nodes"]] == ["P0", "in_progress", "home"]
    assert "Ask @\u200bsomeone, run `npm i @types/node`." in two["body"] and SIGNED in two["body"]  # private: the name stays
    assert "## Design\n\nSmall." in two["body"] and "Type: bug" in two["body"] and "Label: P1" in two["body"]
    assert "a@b.invalid" not in json.dumps(github(sandbox))
    assert "Depends on t-1 (parent-child), not linked" in three["body"]
    end = github(sandbox)["comments"]["4"][0]["body"]  # after the long text
    assert len(four["title"]) == 256 and "Whole title: long long" in end and "State before: deferred" in end
    assert "home" in github(sandbox)["labels"]
    assert manifest(project) == before.replace('provider = "beads"', 'provider = "github"')

    calls = (sandbox.github / "calls").read_text()
    r = migrate()
    assert r.exit_code == 0 and "nothing to do" in r.output
    assert "-X" not in (sandbox.github / "calls").read_text().removeprefix(calls)


def test_nothing_without_a_yes(sandbox, project, monkeypatch):
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    r = migrate()
    assert r.exit_code == 1 and "3 open and 2 closed" in r.output and "issues" not in github(sandbox) and 'provider = "beads"' in manifest(project)


@pytest.mark.parametrize("allow", [0, 6, 14])  # before anything, between two tickets, between the dependencies
def test_it_goes_on_after_github_refused(sandbox, project, allow):
    github(sandbox, allow=allow)
    r = migrate()
    assert r.exit_code == 1 and "wait, up to an hour" in r.output and 'provider = "beads"' in manifest(project) and (project / RECORD).exists()
    d = github(sandbox)
    del d["allow"]
    (sandbox.github / "garden.json").write_text(json.dumps(d))
    r = migrate()
    assert r.exit_code == 0, r.output
    check_all_there(sandbox, project)


def test_an_issue_that_was_not_noted_is_not_made_again(sandbox, project):
    github(sandbox, lose=3)
    r = migrate("--retry-for", "0")
    assert r.exit_code == 1 and "stopped with 2 of 5" in r.output
    assert len(github(sandbox)["issues"]) == 3 and "t-3" not in json.loads((project / RECORD).read_text())["done"]
    r = migrate()
    assert r.exit_code == 0, r.output
    check_all_there(sandbox, project)


def fail(sandbox, times, say, when="-X POST", **headers):
    (sandbox.github / "fail.json").write_text(json.dumps({"times": times, "say": say, "when": when, "headers": headers}))


LIMIT = "You have exceeded a secondary rate limit. Please wait a few minutes before you try again. (HTTP 403)"


def test_a_rate_limit_is_waited_out(sandbox, project):
    fail(sandbox, 3, LIMIT, **{"Retry-After": "64"})
    r = migrate()
    assert r.exit_code == 0, r.output
    waits = [int(s) for s in re.findall(r"rate-limited by GitHub, retrying in (\d+) s \(0/5\)", r.stderr)]
    assert len(waits) == 3 and all(64 <= s <= 77 for s in waits), r.stderr
    check_all_there(sandbox, project)


@pytest.mark.parametrize("say,when", [("Server Error (HTTP 502)", "-X POST"), ("connection reset by peer", "comments"),
                                      ("Something went wrong while executing your query.", "graphql")])
def test_an_unstable_github_is_asked_again(sandbox, project, say, when):
    fail(sandbox, 2, say, when)
    r = migrate()
    assert r.exit_code == 0 and "retrying in" in r.stderr, r.output
    check_all_there(sandbox, project)


def test_a_lost_answer_makes_no_duplicate(sandbox, project):
    github(sandbox, lose=3)
    r = migrate()
    assert r.exit_code == 0 and "GitHub cannot be reached, retrying in" in r.stderr, r.output
    check_all_there(sandbox, project)


def test_a_lost_answer_makes_no_duplicate_while_the_list_lags(sandbox, project):
    github(sandbox, lose=3, lag=2)  # the look at the empty repository, and the one after the answer was lost
    r = migrate()
    assert r.exit_code == 0 and github(sandbox)["lag"] == 0, r.output
    check_all_there(sandbox, project)


def test_it_gives_up_after_the_time_and_goes_on_later(sandbox, project):
    github(sandbox, allow=6)
    r = migrate("--retry-for", "10m")
    assert r.exit_code == 1 and "Gave up retrying" in r.output and re.search(r"stopped with \d of 5 issues", r.output), r.output
    assert 1 <= r.stderr.count("retrying in") <= 4 and 'provider = "beads"' in manifest(project)
    d = github(sandbox)
    del d["allow"]
    (sandbox.github / "garden.json").write_text(json.dumps(d))
    assert migrate().exit_code == 0
    check_all_there(sandbox, project)


def test_a_real_error_is_not_asked_again(sandbox, project):
    fail(sandbox, 1, "Resource not accessible by integration (HTTP 403)")
    r = migrate()
    assert r.exit_code == 1 and "retrying" not in r.output + r.stderr and "not accessible" in r.output


def test_a_duration_that_is_none(sandbox, project):
    r = migrate("--retry-for", "soon")
    assert r.exit_code == 2 and "not a duration" in r.output + r.stderr


def test_a_list_that_lags_behind_makes_no_duplicate(sandbox, project):
    """Seen on GitHub: the list lacks what was created seconds ago, both when a run goes on and when the result is read back."""
    github(sandbox, allow=14)
    assert migrate().exit_code == 1
    d = github(sandbox)
    del d["allow"]
    (sandbox.github / "garden.json").write_text(json.dumps({**d, "lag": 2}))
    r = migrate()
    assert r.exit_code == 0 and github(sandbox)["lag"] == 0, r.output
    check_all_there(sandbox, project)


def test_reading_back_waits_for_the_list(sandbox, project):
    github(sandbox, lag=2)  # the first look at the empty repository, and the one after the last ticket
    r = migrate()
    assert r.exit_code == 0 and github(sandbox)["lag"] == 0, r.output
    check_all_there(sandbox, project)


def test_an_issue_somebody_deleted_is_made_again(sandbox, project):
    github(sandbox, allow=14)
    assert migrate().exit_code == 1
    d = github(sandbox)
    del d["allow"]
    d["issues"] = [i for i in d["issues"] if i["number"] != 5]
    (sandbox.github / "garden.json").write_text(json.dumps(d))
    r = migrate()
    assert r.exit_code == 0, r.output
    check_all_there(sandbox, project)


def test_somebody_elses_line_is_not_believed(sandbox, project):
    other = {"number": 1, "title": "mine", "body": "Old task id: t-1", "state": "OPEN", "viewerDidAuthor": False, "updatedAt": "2020-01-01T00:00:00Z",
             "createdAt": "2020-01-01T00:00:00Z", "closedAt": None, "comments": {"totalCount": 0}, "parent": None, "issueType": None,
             "labels": {"nodes": []}, "blockedBy": {"nodes": []}}
    github(sandbox, issues=[other])
    assert migrate().exit_code == 0
    assert github(sandbox)["issues"][0] == other and len(github(sandbox)["issues"]) == 6


def test_a_public_repository_needs_its_own_yes(sandbox, project):
    github(sandbox, visibility="public")
    r = migrate()
    assert r.exit_code == 1 and "all 5 tickets (2 of them closed)" in r.output and "--public" in r.output
    assert "issues" not in github(sandbox) and not (project / RECORD).exists()
    r = migrate("--public")
    assert r.exit_code == 0, r.output
    assert "5 tickets become public" in r.output and "neighbour" not in json.dumps(github(sandbox))
    check_all_there(sandbox, project)


def test_what_does_not_verify_is_not_switched(sandbox, project):
    github(sandbox, drop_comments=True)
    r = migrate()
    assert r.exit_code == 1 and "t-1 -> 1: 0 of 2 comments" in r.output and 'provider = "beads"' in manifest(project) and (project / RECORD).exists()


def test_it_needs_a_place_with_issues(sandbox, project):
    github(sandbox, has_issues=False)
    r = migrate()
    assert r.exit_code == 1 and "issues are switched off" in r.output and not (project / RECORD).exists()
    sandbox.git(project, "remote", "remove", "origin")
    r = migrate()
    assert r.exit_code == 1 and "origin is not a GitHub repository" in r.output


def test_only_a_source_that_has_all_tickets(sandbox, project):
    m = project / "cl9.toml"
    m.write_text(m.read_text().replace('provider = "beads"', 'provider = "linear"'))
    r = migrate()
    assert r.exit_code == 1 and "cannot be sure to read every task" in r.output and "issues" not in github(sandbox)


def test_long_comments_are_split():
    from cl9.parts import Comment, Task
    one = Task("a", "t", "open", 2, [], "")
    made = github_drafts.drafts([(one, [Comment("ann", "2026-01-01", "y" * 100000)])], False)[0]["a"]
    assert len(made.comments) == 2 and "part 2 of 2" in made.comments[1] and all(len(c) < 65536 for c in made.comments)
    assert sum(c.count("y") for c in made.comments) == 100000
