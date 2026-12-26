import json


def test_a_project_lists_its_things(sandbox):
    p = sandbox.project("home", tasks_provider="none")
    (p / "wiki/roof.md").write_text("---\ntitle: The roof\nupdated: 2026-12-01\n---\n# Roof\n")
    deck = p / "slides/2026-12-24-status"
    deck.mkdir(parents=True)
    (deck / "slides.md").write_text("---\ntitle: Status\ndate: 2026-12-24\n---\n# One\n\n---\n\n# Two\n")
    assert "wiki/roof.md" in sandbox.cl9("wiki", "list", cwd=p).stdout
    assert json.loads(sandbox.cl9("presentation", "list", "--json", cwd=p).stdout) == [
        {"presentation": "slides/2026-12-24-status", "date": "2026-12-24", "slides": 2, "title": "Status"}]
    r = sandbox.cl9("task", "list", cwd=p, check=False)
    assert r.returncode == 1 and "no task provider" in r.stderr
    assert "The roof" in sandbox.cl9("broadcast", "wiki", "list").stdout  # read-only: no prompt


def test_tasks_in_the_order_they_matter(sandbox):
    p = sandbox.projects / "t"
    p.mkdir()
    sandbox.cl9("init", p, "-t", "project", "--tasks", "todoist")
    t = {"projectId": "P1", "description": "", "labels": [], "priority": 1}
    state = json.loads((sandbox.todoist / "state.json").read_text())
    state["tasks"] = [{**t, "id": "a", "content": "Later"}, {**t, "id": "b", "content": "Soon", "priority": 4}, {**t, "id": "c", "content": "Waits", "labels": ["blocked"]},
                      {**t, "id": "d", "content": "Now", "labels": ["in_progress"]}, {**t, "id": "e", "content": "Past", "completedAt": "2026-12-20T00:00:00Z"}]
    (sandbox.todoist / "state.json").write_text(json.dumps(state))
    out = sandbox.cl9("task", "list", cwd=p).stdout.splitlines()
    assert [ln.split()[-1] for ln in out[1:]] == ["Now", "Waits", "Soon", "Later"] and out[3].split()[2] == "P1"
    assert [x["id"] for x in json.loads(sandbox.cl9("task", "list", "--all", "--json", cwd=p).stdout)] == ["d", "c", "b", "a", "e"]
