import json
import os
import stat
from pathlib import Path

from cl9 import ui


def test_split_slides_drops_headmatter_and_slide_frontmatter():
    text = "---\ntitle: Demo\ndate: 2026-12-24\n---\n# One\n\n---\nlayout: center\n---\n# Two\n```\n---\n```\n"
    slides = ui.split_slides(text)
    assert slides[0] == "# One"
    assert slides[1].startswith("# Two") and "---" in slides[1]
    assert len(slides) == 2


def test_slides_list_and_deck(tmp_path: Path):
    d = tmp_path / "slides" / "2026-12-24-demo"
    d.mkdir(parents=True)
    (d / "slides.md").write_text("---\ntitle: Demo deck\ndate: 2026-12-24\n---\n# A\n---\n# B\n")
    assert ui.slides_list(tmp_path) == [{"deck": "2026-12-24-demo", "title": "Demo deck", "date": "2026-12-24"}]
    assert ui.slide_deck(tmp_path, "2026-12-24-demo")["slides"] == ["# A", "# B"]
    assert ui.slides_list(tmp_path / "nope") == []


def test_wiki_links_and_backlinks(tmp_path: Path):
    w = tmp_path / "wiki"
    (w / "topics").mkdir(parents=True)
    (w / "index.md").write_text("---\ntitle: Home\ntags: [a]\n---\nSee [[alpha|the alpha]] and [[ghost]].\n")
    (w / "topics" / "alpha.md").write_text("---\ntype: topic\n---\n# Alpha page\n")
    pages = {p["slug"]: p for p in ui.wiki_list(tmp_path)}
    assert pages["topics/alpha"]["title"] == "Alpha page" and pages["index"]["tags"] == ["a"]
    home = ui.wiki_page(tmp_path, "index")
    assert "[the alpha](#/wiki/topics/alpha)" in home["markdown"] and "[ghost](#missing)" in home["markdown"]
    assert ui.wiki_page(tmp_path, "alpha")["backlinks"] == [{"slug": "index", "title": "Home"}]


def test_wiki_all_has_content_and_backlinks(tmp_path: Path):
    w = tmp_path / "wiki"
    w.mkdir()
    (w / "index.md").write_text("---\ntitle: Home\n---\nSee [[other]].\n")
    (w / "other.md").write_text("# Other\n")
    pages = {p["slug"]: p for p in ui.wiki_all(tmp_path)}
    assert "(#/wiki/other)" in pages["index"]["markdown"]
    assert pages["other"]["backlinks"] == [{"slug": "index", "title": "Home"}]


def test_tasks_uses_cl9_bd_and_flags_ready(tmp_path: Path, monkeypatch):
    fake = tmp_path / "bd"
    issues = [{"id": "x-1", "status": "open"}, {"id": "x-2", "status": "open"}]
    fake.write_text("#!/bin/sh\nif [ \"$1\" = ready ]; then echo '[{\"id\":\"x-1\"}]'; else echo '"
                    + json.dumps(issues) + "'; fi\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("CL9_BD", str(fake))
    r = ui.tasks(tmp_path)
    assert r["state"] == "ok" and [i["ready"] for i in r["issues"]] == [True, False]
    monkeypatch.setenv("CL9_BD", os.fspath(tmp_path / "missing"))
    assert ui.tasks(tmp_path)["state"] == "no-bd"
