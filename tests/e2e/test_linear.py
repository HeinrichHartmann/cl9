import json
import os
import tomllib

import pytest
from test_storage import fixes_nothing

from cl9.manifest import Manifest
from cl9.project import Project
from cl9.providers import linear
from cl9.state import State
from cl9.ui import live


def state(sandbox, **put):
    f = sandbox.linear / "state.json"
    s = json.loads(f.read_text()) if f.exists() else {}
    if put:
        sandbox.linear.mkdir(exist_ok=True)
        f.write_text(json.dumps({**s, **put}))
    return {**s, **put}


def recorded(p):
    return json.loads((p / ".cl9/state.json").read_text()).get("tasks", {}).get("project")


def tasks_table(p):
    return tomllib.loads((p / "cl9.toml").read_text())["spec"]["tasks"]


def init(sandbox, name, **env):
    p = sandbox.projects / name
    p.mkdir()
    return p, sandbox.cl9("init", p, "-t", "project", "--tasks", "linear", env=env).stdout


def issue(id, kind="unstarted", blockers=(), **more):
    return {"id": f"uuid-{id}", "identifier": id, "project": "abc1", "title": id, "description": None, "priority": 0, "createdAt": "2026-12-01T00:00:00Z",
            "updatedAt": "2026-12-02T00:00:00Z", "completedAt": None, "canceledAt": None, "dueDate": None, "state": {"type": kind}, "parent": None,
            "labels": {"nodes": []}, "inverseRelations": {"nodes": [{"type": t, "issue": {"identifier": b, "state": {"type": k}}} for t, b, k in blockers]}, **more}


def test_init_creates_the_linear_project(sandbox):
    p, _ = init(sandbox, "garden")
    assert [(x["name"], x["team"]) for x in state(sandbox)["projects"]] == [("garden", "T1")]
    assert tasks_table(p) == {"provider": "linear"} and recorded(p) == "abc1"
    assert "--project abc1" in (p / ".cl9/AGENTS.md").read_text() and not (p / ".beads").exists()
    assert "ok    tasks" in sandbox.cl9("doctor", p, "-v", check=False).stdout
    assert fixes_nothing(sandbox, p)


def test_an_existing_project_is_linked_only_by_id(sandbox):
    before = state(sandbox, projects=[{"slugId": "own1", "name": "Health", "trashed": None}])
    p, out = init(sandbox, "health")
    assert "there is a project 'health' already" in out and '"tasks": {"project": "own1"}' in out
    assert state(sandbox) == before and tasks_table(p) == {"provider": "linear"}
    f = p / ".cl9/state.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "tasks": {"project": "own1"}}, indent=2))
    sandbox.cl9("doctor", p, "--fix", check=False)
    assert "--project own1" in (p / ".cl9/AGENTS.md").read_text() and state(sandbox) == before


def test_with_several_teams_the_owner_chooses(sandbox):
    before = state(sandbox, teams=[{"id": "T1", "key": "ENG"}, {"id": "T2", "key": "OPS"}])
    p, out = init(sandbox, "choice")
    assert "set team_id" in out and state(sandbox) == before and tasks_table(p) == {"provider": "linear"}
    state(sandbox, team="OPS")  # as `linear team id` reads it from .linear.toml
    sandbox.cl9("doctor", p, "--fix", check=False)
    assert state(sandbox)["projects"][0]["team"] == "T2" and recorded(p) == "abc1"


def test_unknown_is_not_missing(sandbox):
    before = state(sandbox, login=False)
    _, out = init(sandbox, "out")
    assert "could not read Linear" in out and "Not logged in" in out and state(sandbox) == before
    _, out = init(sandbox, "without", CL9_LINEAR="/nonexistent/linear")
    assert "`linear` not on PATH" in out and state(sandbox) == before


def test_a_project_that_is_gone_is_reported(sandbox):
    p, _ = init(sandbox, "gone")
    projects = state(sandbox)["projects"]
    state(sandbox, projects=[{**projects[0], "trashed": True}])
    assert "is in Linear's trash" in sandbox.cl9("doctor", p, check=False).stdout
    state(sandbox, projects=[])
    assert "Could not find Project." in sandbox.cl9("doctor", p, check=False).stdout


def test_board(sandbox, tmp_path, monkeypatch):
    issues = [issue("E-1", priority=1, labels={"nodes": [{"name": "home"}]}), issue("E-2", "started", priority=4), issue("E-3", blockers=[("blocks", "E-1", "unstarted")]),
              issue("E-4", "backlog", blockers=[("blocks", "E-5", "completed"), ("related", "E-1", "unstarted")]),
              issue("E-5", "completed", completedAt="2026-12-20T00:00:00Z"), issue("E-6", "canceled", canceledAt="2026-12-21T00:00:00Z"), issue("X-1", project="other")]
    comments = {"E-1": [{"id": "2", "body": "later", "createdAt": "2026-12-03", "user": None, "botActor": {"name": "Bot"}, "externalUser": None},
                        {"id": "1", "body": "hi", "createdAt": "2026-12-02", "user": {"name": "Ann"}, "botActor": None, "externalUser": None}]}
    state(sandbox, issues=issues, comments=comments)
    for k in ("CL9_LINEAR", "FAKE_LINEAR_DIR"):
        monkeypatch.setenv(k, os.fspath(sandbox.env[k]))
    monkeypatch.setattr(linear, "REREAD", 1e12)  # never within this test
    State(tasks_project="abc1").save(tmp_path)
    lv = live.Live(Project(tmp_path, Manifest(name="x", type="project", tasks_provider="linear")))
    got = {i["id"]: i for i in lv.tasks()["issues"]}
    assert {k: (i["status"], i["priority"]) for k, i in got.items()} == {"E-1": ("open", 0), "E-2": ("in_progress", 3), "E-3": ("blocked", 4),
                                                                         "E-4": ("open", 4), "E-5": ("closed", 4), "E-6": ("closed", 4)}
    assert got["E-1"]["labels"] == ["home"] and got["E-3"]["dependencies"] == [{"depends_on_id": "E-1"}] and got["E-6"]["closed_at"]
    assert [(c["author"], c["text"]) for c in lv.comments("E-1")] == [("Ann", "hi"), ("Bot", "later")]
    with pytest.raises(KeyError):
        lv.comments("X-1")  # another project of the workspace

    calls = lambda: len((sandbox.linear / "calls").read_text().splitlines())
    lv.subscribe()
    n = calls()
    assert lv.poll() == [] and lv.poll() == [] and calls() == n  # asked a moment ago
    monkeypatch.setattr(linear, "POLL", 0)  # every poll asks again
    assert lv.poll() == [] and calls() == n + 1  # nothing changed: only the times were read
    state(sandbox, issues=[*issues[1:], issue("E-7")])
    assert [e["type"] for e in lv.poll()] == ["tasks"] and {i["id"] for i in lv.tasks()["issues"]} == {"E-2", "E-3", "E-4", "E-5", "E-6", "E-7"}
    state(sandbox, login=False)
    n = calls()
    assert lv.poll() == [] and lv.poll() == [] and len(lv.tasks()["issues"]) == 6  # unreachable: the last good list stays
    assert calls() == n + 1  # and Linear is not asked every second
