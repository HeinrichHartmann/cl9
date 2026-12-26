import json
import os
import stat
from pathlib import Path

from cl9.manifest import Manifest
from cl9.project import Project
from cl9.providers import wiki
from cl9.ui import live


def open_live(root: Path) -> live.Live:
    return live.Live(Project(root, Manifest(name="x", type="project")))


def _bump(p: Path, t: float) -> None:
    os.utime(p, (t, t))


def _fake_bd(tmp_path: Path, monkeypatch, issues: list[dict]) -> None:
    fake = tmp_path / "bd"
    fake.write_text("#!/bin/sh\nif [ \"$1\" = ready ]; then echo '[]'; else cat " + str(tmp_path / "issues.json") + "; fi\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "issues.json").write_text(json.dumps(issues))
    monkeypatch.setenv("CL9_BD", str(fake))


def test_diff():
    assert live.diff({"a": 1, "b": 2}, {"a": 1, "b": 3, "c": 1}) == (["b", "c"], [])
    assert live.diff({"a": 1}, {}) == ([], ["a"])


def test_poll_quiet_then_wiki_change(tmp_path: Path):
    w = tmp_path / "wiki"
    w.mkdir()
    (w / "index.md").write_text("# Home\nSee [[other]].\n")
    lv = open_live(tmp_path)
    assert lv.poll() == []
    (w / "other.md").write_text("# Other\n")
    ev = lv.poll()
    assert [e["type"] for e in ev] == ["wiki"]
    assert ev[0]["changed"] == ["other.md"] and ev[0]["removed"] == []
    pages = {p["slug"]: p for p in ev[0]["pages"]}
    assert pages["other"]["backlinks"] == [{"slug": "index", "title": "Home"}]
    (w / "other.md").unlink()
    ev = lv.poll()
    assert ev[0]["removed"] == ["other.md"] and len(ev[0]["pages"]) == 1


def test_wiki_only_changed_pages_reparsed(tmp_path: Path, monkeypatch):
    w = tmp_path / "wiki"
    w.mkdir()
    for n in ("a", "b"):
        (w / f"{n}.md").write_text(f"# {n}\n")
        _bump(w / f"{n}.md", 1000)
    lv = open_live(tmp_path)
    seen: list[str] = []
    real = wiki._parse
    monkeypatch.setattr(wiki, "_parse", lambda d, rel: (seen.append(rel), real(d, rel))[1])
    (w / "b.md").write_text("# b2\n")
    _bump(w / "b.md", 2000)
    lv.poll()
    assert seen == ["b.md"]


def test_slides_event_carries_changed_deck(tmp_path: Path):
    lv = open_live(tmp_path)
    d = tmp_path / "slides" / "2026-12-24-demo"
    d.mkdir(parents=True)
    (d / "slides.md").write_text("---\ntitle: Demo\n---\n# A\n---\n# B\n")
    ev = lv.poll()
    assert ev[0]["type"] == "slides" and ev[0]["changed"] == ["2026-12-24-demo"]
    assert ev[0]["data"]["2026-12-24-demo"]["slides"] == ["# A", "# B"]
    assert ev[0]["decks"][0]["title"] == "Demo"


def _write_db(root: Path, state: str) -> None:
    m = root / ".beads" / "embeddeddolt" / "x" / ".dolt" / "noms" / "manifest"
    m.parent.mkdir(parents=True, exist_ok=True)
    m.write_text(state)


def test_tasks_event_when_the_database_changes(tmp_path: Path, monkeypatch):
    _fake_bd(tmp_path, monkeypatch, [{"id": "x-1", "status": "open"}])
    _write_db(tmp_path, "1")
    lv = open_live(tmp_path)
    assert lv.tasks()["issues"][0]["id"] == "x-1"
    lv.subscribe()
    _bump(tmp_path / ".beads/embeddeddolt/x/.dolt/noms/manifest", 5000)  # a read moves its mtime only
    assert lv.poll() == []
    (tmp_path / "issues.json").write_text(json.dumps([{"id": "x-1", "status": "closed"}]))
    _write_db(tmp_path, "2")
    ev = lv.poll()
    assert ev[0]["type"] == "tasks" and ev[0]["data"]["issues"][0]["status"] == "closed"


def test_sse_frame_and_publish(tmp_path: Path):
    lv = open_live(tmp_path)
    q = lv.subscribe()
    lv.publish([{"type": "wiki", "pages": []}])
    frame = q.get_nowait()
    assert frame.startswith("event: wiki\ndata: ") and frame.endswith("\n\n")
    assert json.loads(frame.split("data: ", 1)[1]) == {"type": "wiki", "pages": []}
    lv.unsubscribe(q)
    assert lv.clients == []


def test_failed_bd_call_keeps_the_list_and_is_retried(tmp_path: Path, monkeypatch):
    _fake_bd(tmp_path, monkeypatch, [{"id": "x-1", "status": "open"}])
    _write_db(tmp_path, "1")
    lv = open_live(tmp_path)
    assert lv.tasks()["state"] == "ok"
    q = lv.subscribe()
    (tmp_path / "issues.json").write_text("database is locked")
    _write_db(tmp_path, "2")
    assert lv.poll() == [] and lv.tasks()["issues"][0]["status"] == "open"
    (tmp_path / "issues.json").write_text(json.dumps([{"id": "x-1", "status": "closed"}]))
    assert lv.poll() == []  # not again at once
    lv.project.tasks._failed = (0.0, lv.project.tasks._failed[1])  # the wait is over
    lv.unsubscribe(q)
    assert lv.poll() == []  # nobody connected: no bd
    lv.subscribe()
    assert lv.poll()[0]["data"]["issues"][0]["status"] == "closed"


def test_first_bd_call_fails_then_recovers(tmp_path: Path, monkeypatch):
    _fake_bd(tmp_path, monkeypatch, [])
    (tmp_path / "issues.json").write_text("not json")
    lv = open_live(tmp_path)
    lv.subscribe()
    assert lv.poll() == [] and lv._tasks is None  # nobody asked for tasks: no bd
    assert lv.tasks()["state"] == "no-db"
    (tmp_path / "issues.json").write_text("[]")
    lv.project.tasks._failed = (0.0, lv.project.tasks._failed[1])  # the wait is over
    assert lv.poll()[0]["data"]["state"] == "ok"


def test_subscribing_to_a_closed_project_ends_at_once(tmp_path: Path):
    lv = open_live(tmp_path)
    lv.close()
    assert lv.subscribe().get_nowait() is None
