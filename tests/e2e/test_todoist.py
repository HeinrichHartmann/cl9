import json
import os
import tomllib

import pytest
from test_storage import fixes_nothing

from cl9.manifest import Manifest
from cl9.project import Project
from cl9.providers import todoist
from cl9.state import State
from cl9.ui import live


def state(sandbox, **put):
    f = sandbox.todoist / "state.json"
    s = json.loads(f.read_text()) if f.exists() else {"projects": [], "tasks": [], "comments": {}}
    if put:
        sandbox.todoist.mkdir(exist_ok=True)
        f.write_text(json.dumps({**s, **put}))
    return {**s, **put}


def recorded(p):
    return json.loads((p / ".cl9/state.json").read_text()).get("tasks", {}).get("project")


def tasks_table(p):
    return tomllib.loads((p / "cl9.toml").read_text())["spec"]["tasks"]


def init(sandbox, name, tasks="todoist"):
    p = sandbox.projects / name
    p.mkdir()
    return p, sandbox.cl9("init", p, "-t", "project", "--tasks", tasks).stdout


def test_init_creates_the_todoist_project(sandbox):
    p, _ = init(sandbox, "garden")
    assert state(sandbox)["projects"] == [{"id": "P1", "name": "garden"}]
    assert tasks_table(p) == {"provider": "todoist"} and recorded(p) == "P1"
    assert "--project id:P1" in (p / ".cl9/AGENTS.md").read_text() and not (p / ".beads").exists()
    assert "ok    tasks" in sandbox.cl9("doctor", p, "-v", check=False).stdout
    assert fixes_nothing(sandbox, p)


def test_an_existing_project_is_linked_only_by_id(sandbox):
    before = state(sandbox, projects=[{"id": "Own1", "name": "Health"}])
    p, out = init(sandbox, "health")
    assert "there is a project 'health' already" in out and '"tasks": {"project": "Own1"}' in out
    assert state(sandbox) == before and tasks_table(p) == {"provider": "todoist"}
    f = p / ".cl9/state.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "tasks": {"project": "Own1"}}, indent=2))
    sandbox.cl9("doctor", p, "--fix", check=False)
    assert "--project id:Own1" in (p / ".cl9/AGENTS.md").read_text() and state(sandbox) == before


def test_switching_from_beads_keeps_the_tracker(sandbox):
    p, _ = init(sandbox, "late", "beads")
    m = p / "cl9.toml"
    m.write_text(m.read_text().replace('provider = "beads"', 'provider = "todoist"'))
    assert "no Todoist project recorded" in sandbox.cl9("doctor", p, check=False).stdout
    sandbox.cl9("doctor", p, "--fix", check=False)
    assert recorded(p) == "P1" and (p / ".beads").is_dir()
    assert fixes_nothing(sandbox, p)


def test_without_td_nothing_is_created(sandbox):
    p = sandbox.projects / "x"
    p.mkdir()
    out = sandbox.cl9("init", p, "-t", "project", "--tasks", "todoist", env={"CL9_TD": "/nonexistent/td"}).stdout
    assert "`td` not on PATH" in out and tasks_table(p) == {"provider": "todoist"}


def test_board(sandbox, tmp_path, monkeypatch):
    t = {"projectId": "P1", "labels": [], "priority": 1, "description": "", "addedAt": "2026-12-01T00:00:00Z"}
    tasks = [{**t, "id": "a", "content": "Open", "priority": 4}, {**t, "id": "b", "content": "Doing", "labels": ["in_progress", "home"]},
             {**t, "id": "c", "content": "Waits", "labels": ["blocked"]}, {**t, "id": "d", "content": "Done", "completedAt": "2026-12-20T00:00:00Z"},
             {**t, "id": "z", "content": "Private", "projectId": "Other"}]
    state(sandbox, tasks=tasks, comments={"a": [{"id": "1", "content": "hi", "postedAt": "2026-12-02T00:00:00Z"}], "z": [{"id": "2", "content": "no"}]})
    for k in ("CL9_TD", "FAKE_TD_DIR"):
        monkeypatch.setenv(k, os.fspath(sandbox.env[k]))
    State(tasks_project="P1").save(tmp_path)
    lv = live.Live(Project(tmp_path, Manifest(name="x", type="project", tasks_provider="todoist")))
    got = lv.tasks()["issues"]
    assert [(i["id"], i["status"], i["priority"], i["labels"]) for i in got] == [
        ("a", "open", 1, []), ("b", "in_progress", 4, ["home"]), ("c", "blocked", 4, []), ("d", "closed", 4, [])]
    assert lv.comments("a")[0]["text"] == "hi"
    with pytest.raises(KeyError):
        lv.comments("z")  # another project of the account

    lv.subscribe()
    monkeypatch.setattr(todoist, "POLL", 1e-9)  # every poll asks again
    assert lv.poll() == []  # nothing changed: nothing pushed
    state(sandbox, tasks=[*tasks, {**t, "id": "e", "content": "From the phone"}])
    assert [e["type"] for e in lv.poll()] == ["tasks"] and len(lv.tasks()["issues"]) == 5
    monkeypatch.setenv("CL9_TD", "/nonexistent/td")
    assert lv.poll() == [] and len(lv.tasks()["issues"]) == 5  # unreachable: the last good list stays
