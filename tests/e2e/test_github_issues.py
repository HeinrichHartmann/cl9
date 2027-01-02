import json
import os
import shutil
import tomllib

import pytest

from cl9.manifest import Manifest
from cl9.project import Project
from cl9.providers import github_issues
from cl9.ui import live


def gh(sandbox, name, **put):
    f = sandbox.github / f"{name}.json"
    d = {**json.loads(f.read_text()), **put}
    if put:
        f.write_text(json.dumps(d))
    return d


def init(sandbox, name, *args):
    p = sandbox.projects / name
    p.mkdir()
    sandbox.cl9("init", p, "-t", "project", "--storage", "github", *args, check=False)
    return p


def provider(p):
    return tomllib.loads((p / "cl9.toml").read_text())["spec"]["tasks"]["provider"]


def issue(n, state="OPEN", labels=(), blockers=(), **more):
    return {"number": n, "title": f"issue {n}", "body": None, "state": state, "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-20T00:00:00Z",
            "closedAt": None if state == "OPEN" else "2026-12-20T00:00:00Z", "comments": {"totalCount": 0}, "parent": None, "issueType": None,
            "labels": {"nodes": [{"name": x} for x in labels]},
            "blockedBy": {"nodes": [{"number": b, "state": s, "repository": {"nameWithOwner": r}} for r, b, s in blockers]}, **more}


def test_a_project_on_github_has_its_tasks_there(sandbox):
    p = init(sandbox, "garden")
    assert provider(p) == "github" and not (p / ".beads").exists()
    assert gh(sandbox, "garden")["labels"] == ["in_progress", "P0", "P1", "P2", "P3", "P4"]
    assert "the GitHub issues of this repository" in (p / ".cl9/AGENTS.md").read_text()
    assert "ok    tasks" in sandbox.cl9("doctor", p, "-v", check=False).stdout
    assert provider(init(sandbox, "chosen", "--tasks", "beads")) == "beads"
    assert provider(sandbox.project("plain", tasks_provider="beads")) == "beads"


def test_what_cannot_be_read_is_said_and_nothing_is_created(sandbox):
    p = init(sandbox, "out")
    gh(sandbox, "out", labels=[])
    (sandbox.github / "logged-out").touch()
    assert "could not read the GitHub issues" in sandbox.cl9("doctor", p, "--fix", check=False).stdout
    (sandbox.github / "logged-out").rename(sandbox.github / "logged-in")
    assert gh(sandbox, "out")["labels"] == []
    gh(sandbox, "out", has_issues=False)
    assert "issues are switched off: gh repo edit me/out --enable-issues" in sandbox.cl9("doctor", p, "--fix", check=False).stdout
    assert gh(sandbox, "out")["labels"] == []


def test_the_issues_of_an_enclosing_repository_are_not_its_own(sandbox):
    outer = init(sandbox, "outer")
    gh(sandbox, "outer", issues=[issue(1)])
    p = outer / "inner"
    p.mkdir()
    (outer / "cl9.toml").unlink()
    shutil.rmtree(outer / ".cl9")  # a plain repository around it: no project is made inside another
    sandbox.cl9("init", p, "-t", "project", "--storage", "none", "--tasks", "github", check=False)
    assert "part of the repository" in sandbox.cl9("doctor", p, check=False).stdout
    r = sandbox.cl9("task", "list", cwd=p, check=False)
    assert r.returncode == 1 and "part of the repository" in r.stderr and "issue 1" not in r.stdout
    assert sandbox.cl9("task", "create", "x", cwd=p, check=False).returncode == 1 and len(gh(sandbox, "outer")["issues"]) == 1


def test_board(sandbox, monkeypatch):
    p = init(sandbox, "board")
    recent, old = github_issues.dt.datetime.now(github_issues.dt.UTC), "2020-01-01T00:00:00Z"
    now = recent.strftime("%Y-%m-%dT%H:%M:%SZ")
    issues = [issue(1, labels=["home", "P0"]), issue(2, labels=["in_progress", "P4"]), issue(3, blockers=[("Me/Board", 1, "OPEN")]),
              issue(4, blockers=[("me/board", 5, "CLOSED")]), issue(5, "CLOSED", updatedAt=now, closedAt=now),
              issue(6, "CLOSED", updatedAt=now, closedAt=old), issue(7, blockers=[("me/other", 1, "OPEN")])]
    comments = {"1": [{"id": 9, "body": "hi", "created_at": "2026-12-02", "user": {"login": "ann"}}, {"id": 10, "body": "gone", "created_at": "2026-12-03", "user": None}]}
    gh(sandbox, "board", issues=issues, comments=comments)
    for k in ("CL9_GH", "FAKE_GH_DIR"):
        monkeypatch.setenv(k, os.fspath(sandbox.env[k]))
    monkeypatch.setattr(github_issues, "REREAD", 1e12)  # never within this test
    lv = live.Live(Project(p, Manifest(name="x", type="project", tasks_provider="github")))
    got = {i["id"]: i for i in lv.tasks()["issues"]}
    assert {k: (i["status"], i["priority"]) for k, i in got.items()} == {"1": ("open", 0), "2": ("in_progress", 4), "3": ("blocked", 2),
                                                                         "4": ("open", 2), "5": ("closed", 2), "7": ("blocked", 2)}
    assert got["1"]["labels"] == ["home"] and [got[n]["dependencies"][0]["depends_on_id"] for n in "37"] == ["1", "me/other#1"]
    assert [(c["author"], c["text"]) for c in lv.comments("1")] == [("ann", "hi"), ("", "gone")]
    with pytest.raises(KeyError):
        lv.comments("6")

    calls = lambda: len((sandbox.github / "calls").read_text().splitlines())
    lv.subscribe()
    n = calls()
    assert lv.poll() == [] and calls() == n  # asked a moment ago
    monkeypatch.setattr(github_issues, "POLL", 0)
    assert lv.poll() == [] and calls() == n + 1  # nothing changed: only the latest change was read
    gh(sandbox, "board", issues=[*issues, issue(8, updatedAt=now)])
    assert [e["type"] for e in lv.poll()] == ["tasks"] and "8" in {i["id"] for i in lv.tasks()["issues"]}
    (sandbox.github / "logged-out").touch()
    n = calls()
    assert lv.poll() == [] and lv.poll() == [] and len(lv.tasks()["issues"]) == 7  # the last good list stays
    assert calls() == n + 1


def test_leaving_a_task_for_another_project(sandbox):
    a, b = sandbox.project("alpha", tasks_provider="beads"), init(sandbox, "beta")
    title = '--odd "title" @x'
    url = sandbox.cl9("task", "create", "--to", "beta", "-d", "Please.", "--", title, cwd=a).stdout.strip()
    left = gh(sandbox, "beta")["issues"]
    assert url == "https://github.com/me/beta/issues/1"
    assert [(i["title"], i["body"]) for i in left] == [(title, "Please.\n\nLeft by the agent of the cl9 project alpha.")]
    assert "issue" not in (a / ".beads/issues.jsonl").read_text()
    assert title in sandbox.cl9("task", "list", cwd=b).stdout

    id = sandbox.cl9("task", "create", "An export", "--to", "alpha", "-f", "-", cwd=b, input="From stdin\n").stdout.strip()  # alpha, in beads
    assert id == "alpha-1" and (a / ".beads/alpha-1.txt").read_text() == "From stdin\n\nLeft by the agent of the cl9 project beta."
    sandbox.cl9("task", "create", "My own", "-d", "Text", "--to", "beta", cwd=b)
    sandbox.cl9("task", "create", "Mine too", cwd=b)
    assert [i["body"] for i in gh(sandbox, "beta")["issues"][1:]] == ["Text", ""]


def test_publishing_a_task_needs_to_be_said(sandbox):
    a = sandbox.project("secret-plan")
    init(sandbox, "site")
    gh(sandbox, "site", visibility="public")
    r = sandbox.cl9("task", "create", "Fix the link", "--to", "site", cwd=a, check=False)
    assert r.returncode == 1 and "--public" in r.stderr and "issues" not in gh(sandbox, "site")
    sandbox.cl9("task", "create", "Fix the link", "-d", "It is dead.", "--to", "site", "--public", cwd=a)
    assert "secret-plan" not in json.dumps(gh(sandbox, "site")) and gh(sandbox, "site")["issues"][0]["body"] == "It is dead."
    (sandbox.github / "logged-out").touch()
    assert sandbox.cl9("task", "create", "Another", "--to", "site", "--public", cwd=a, check=False).returncode == 1
    assert len(gh(sandbox, "site")["issues"]) == 1


def test_who_is_meant_must_be_clear(sandbox):
    a, b = sandbox.project("twin", tasks_provider="beads"), sandbox.project("other", tasks_provider="beads")
    m = b / "cl9.toml"
    m.write_text(m.read_text().replace('name = "other"', 'name = "twin"'))
    say = lambda *args: sandbox.cl9("task", "create", "x", *args, cwd=a, check=False).stderr
    assert "fits several projects" in say("--to", "twin") and "no project 'nobody'" in say("--to", "nobody") and "no project '9'" in say("--to", "9")
    assert "broadcast already says" in sandbox.cl9("broadcast", "--yes", "task", "create", "x", "--to", "other", check=False).stderr
    assert [(p / ".beads/issues.jsonl").read_text() for p in (a, b)] == ["", ""]
    sandbox.cl9("broadcast", "--yes", "task", "create", "Same for both")
    assert ["Same for both" in (p / ".beads/issues.jsonl").read_text() for p in (a, b)] == [True, True]


def test_without_a_place_for_tasks_it_says_so(sandbox):
    a = sandbox.project("bare")
    r = sandbox.cl9("task", "create", "x", cwd=a, check=False)
    assert r.returncode == 1 and "no task provider" in r.stderr


@pytest.mark.real_bd
def test_leaving_a_task_in_real_beads(sandbox):
    sandbox.use_real_bd()
    a, b = sandbox.project("from-here"), sandbox.project("to-there", tasks_provider="beads")
    id = sandbox.cl9("task", "create", "--to", "to-there", "-d", "Line 1\n\n- 2", "--", 'odd "title" @x', cwd=a).stdout.strip()
    sandbox.cl9("task", "create", "no text", cwd=b)
    found = {i["id"]: i for i in json.loads(sandbox.run(["bd", "list", "--json"], cwd=b).stdout)}
    assert len(found) == 2 and found[id]["title"] == 'odd "title" @x'
    assert found[id]["description"] == "Line 1\n\n- 2\n\nLeft by the agent of the cl9 project from-here."
