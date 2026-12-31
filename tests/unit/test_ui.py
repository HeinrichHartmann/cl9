import http.client
import json
import os
import stat
import threading
import time
from pathlib import Path

from cl9 import ui
from cl9.manifest import Manifest
from cl9.project import Project
from cl9.providers.slides import split_slides
from cl9.ui.live import Live


def project(root: Path) -> Project:
    return Project(root, Manifest(name="x", type="project"))


def test_split_slides_drops_headmatter_and_slide_frontmatter():
    text = "---\ntitle: Demo\ndate: 2026-12-24\n---\n# One\n\n---\nlayout: center\n---\n# Two\n```\n---\n```\n"
    slides = split_slides(text)
    assert slides[0] == "# One"
    assert slides[1].startswith("# Two") and "---" in slides[1]
    assert len(slides) == 2


def test_deck(tmp_path: Path):
    d = tmp_path / "slides" / "2026-12-24-demo"
    d.mkdir(parents=True)
    (d / "slides.md").write_text("---\ntitle: Demo deck\ndate: 2026-12-24\n---\n# A\n---\n# B\n")
    assert project(tmp_path).presentations.get("2026-12-24-demo").slides == ["# A", "# B"]
    assert Live(project(tmp_path)).slides == [{"deck": "2026-12-24-demo", "title": "Demo deck", "date": "2026-12-24"}]
    assert Live(project(tmp_path / "nope")).slides == []


def test_wiki_links_and_backlinks(tmp_path: Path):
    w = tmp_path / "wiki"
    (w / "topics").mkdir(parents=True)
    (w / "index.md").write_text("---\ntitle: Home\ntags: [a]\n---\nSee [[alpha|the alpha]] and [[ghost]].\n")
    (w / "topics" / "alpha.md").write_text("---\ntype: topic\n---\n# Alpha page\n")
    pages = {p["slug"]: p for p in Live(project(tmp_path)).wiki}
    assert pages["topics/alpha"]["title"] == "Alpha page" and pages["index"]["tags"] == ["a"]
    home = pages["index"]
    assert "[the alpha](#/wiki/topics/alpha)" in home["markdown"] and "[ghost](#missing)" in home["markdown"]
    assert pages["topics/alpha"]["backlinks"] == [{"slug": "index", "title": "Home"}]


def test_wiki_all_has_content_and_backlinks(tmp_path: Path):
    w = tmp_path / "wiki"
    w.mkdir()
    (w / "index.md").write_text("---\ntitle: Home\n---\nSee [[other]].\n")
    (w / "other.md").write_text("# Other\n")
    pages = {p["slug"]: p for p in Live(project(tmp_path)).wiki}
    assert "(#/wiki/other)" in pages["index"]["markdown"]
    assert pages["other"]["backlinks"] == [{"slug": "index", "title": "Home"}]


def test_tasks_uses_cl9_bd_and_flags_ready(tmp_path: Path, monkeypatch):
    fake = tmp_path / "bd"
    issues = [{"id": "x-1", "status": "open"}, {"id": "x-2", "status": "open"}]
    fake.write_text("#!/bin/sh\nif [ \"$1\" = ready ]; then echo '[{\"id\":\"x-1\"}]'; else echo '"
                    + json.dumps(issues) + "'; fi\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("CL9_BD", str(fake))
    r = Live(project(tmp_path)).tasks()
    assert r["state"] == "ok" and [i["ready"] for i in r["issues"]] == [True, False]
    monkeypatch.setenv("CL9_BD", os.fspath(tmp_path / "missing"))
    assert Live(project(tmp_path)).tasks()["hint"] == "bd is not installed"


def test_one_bad_file_does_not_hide_the_others(tmp_path: Path):
    w = tmp_path / "wiki"
    (w / "folder.md").mkdir(parents=True)
    (w / "good.md").write_text("# Good\n[[my page]]\n")
    (w / "my page.md").write_text("---\nupdated: 2026-02-30\n---\n# Spaces\n")
    (w / ".#good.md").symlink_to("nobody@nowhere.1")  # an Emacs lock
    (w / "dangling.md").symlink_to("nowhere.md")
    (tmp_path.parent / "outside.md").write_text("# Outside\n")
    (w / "outside.md").symlink_to(tmp_path.parent / "outside.md")
    (w / "secret.md").write_text("# Secret\n")
    (w / "secret.md").chmod(0)
    deck = tmp_path / "slides" / "2026-12-24-d"
    deck.mkdir(parents=True)
    (deck / "slides.md").write_text("---\ndate: 2026-13-45\n---\n# A\n")
    (tmp_path.parent / "elsewhere").mkdir()
    (tmp_path.parent / "elsewhere" / "slides.md").write_text("# Outside\n")
    (tmp_path / "slides" / "linked").symlink_to(tmp_path.parent / "elsewhere")
    lv = Live(project(tmp_path))
    pages = {p["slug"]: p for p in lv.wiki}
    assert set(pages) == {"good", "my page", "secret"}
    assert "(#/wiki/my%20page)" in pages["good"]["markdown"] and pages["my page"]["title"] == "Spaces"
    if os.geteuid() != 0:
        assert "Could not read" in pages["secret"]["markdown"]
    assert [d["deck"] for d in lv.slides] == ["2026-12-24-d"] and lv.deck("2026-12-24-d")["slides"] == ["# A"]


def test_a_page_of_brackets_takes_no_time(tmp_path: Path):
    w = tmp_path / "wiki"
    w.mkdir()
    for n, text in enumerate(("[[", "[[a|", "[[a#", "[[a\n", "[[a|b]", "[[ ")):
        (w / f"{n}.md").write_text(text * (100_000 // len(text)))
    began = time.monotonic()
    assert len(Live(project(tmp_path)).wiki) == 6
    assert time.monotonic() - began < 1


def test_a_browser_that_does_not_read_is_dropped(tmp_path: Path):
    lv = Live(project(tmp_path))
    slow, closing = lv.subscribe(), lv.subscribe()
    lv.publish([{"type": "wiki"}] * slow.maxsize)
    assert lv.clients == [slow, closing]
    while not closing.empty():
        closing.get_nowait()
    lv.publish([{"type": "wiki"}])
    assert lv.clients == [closing] and slow.get_nowait() is None and slow.empty()
    lv.publish([{"type": "wiki"}] * (closing.maxsize - 1))
    assert closing.full()
    lv.close()
    assert closing.get_nowait() is None
    lv.unsubscribe(slow)  # as its thread does in the end


def test_binds_loopback_by_default(tmp_path: Path):
    srv = ui.serve(project(tmp_path))
    assert srv.server_address[0] == "127.0.0.1"
    srv.server_close()


def test_a_quiet_event_stream_pings(tmp_path: Path, monkeypatch):
    """The browser's script sees these (a comment it would not): without them it gives the connection up."""
    monkeypatch.setattr(ui, "HEARTBEAT", 0.05)
    srv = ui.serve(project(tmp_path))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    try:
        conn.request("GET", "/api/events")
        r = conn.getresponse()
        assert r.getheader("cache-control") == "no-store"
        for _ in range(3):
            assert [r.readline() for _ in range(3)] == [b"event: ping\n", b"data: {}\n", b"\n"]
    finally:
        conn.close()
        srv.shutdown()
        srv.server_close()
