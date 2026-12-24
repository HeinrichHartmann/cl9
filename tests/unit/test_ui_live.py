import json
import os
import stat
from pathlib import Path

from cl9.ui import live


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
    lv = live.Live(tmp_path)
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
    lv = live.Live(tmp_path)
    seen: list[str] = []
    real = live.ui._parse
    monkeypatch.setattr(live.ui, "_parse", lambda d, rel: (seen.append(rel), real(d, rel))[1])
    (w / "b.md").write_text("# b2\n")
    _bump(w / "b.md", 2000)
    lv.poll()
    assert seen == ["b.md"]


def test_slides_event_carries_changed_deck(tmp_path: Path):
    lv = live.Live(tmp_path)
    d = tmp_path / "slides" / "2026-12-24-demo"
    d.mkdir(parents=True)
    (d / "slides.md").write_text("---\ntitle: Demo\n---\n# A\n---\n# B\n")
    ev = lv.poll()
    assert ev[0]["type"] == "slides" and ev[0]["changed"] == ["2026-12-24-demo"]
    assert ev[0]["data"]["2026-12-24-demo"]["slides"] == ["# A", "# B"]
    assert ev[0]["decks"][0]["title"] == "Demo"


def test_tasks_event_on_last_touched(tmp_path: Path, monkeypatch):
    _fake_bd(tmp_path, monkeypatch, [{"id": "x-1", "status": "open"}])
    (tmp_path / ".beads").mkdir()
    lv = live.Live(tmp_path)
    assert lv.tasks()["issues"][0]["id"] == "x-1"
    assert lv.poll() == []
    (tmp_path / "issues.json").write_text(json.dumps([{"id": "x-1", "status": "closed"}]))
    (tmp_path / ".beads" / "last-touched").write_text("x")
    ev = lv.poll()
    assert ev[0]["type"] == "tasks" and ev[0]["data"]["issues"][0]["status"] == "closed"


def test_sse_frame_and_publish(tmp_path: Path):
    lv = live.Live(tmp_path)
    q = lv.subscribe()
    lv.publish([{"type": "wiki", "pages": []}])
    frame = q.get_nowait()
    assert frame.startswith("event: wiki\ndata: ") and frame.endswith("\n\n")
    assert json.loads(frame.split("data: ", 1)[1]) == {"type": "wiki", "pages": []}
    lv.unsubscribe(q)
    assert lv.clients == []
