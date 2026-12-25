import json
import os
import stat
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from cl9 import index, ui
from cl9.ui import live


@pytest.fixture
def fleet(tmp_path: Path, monkeypatch):
    """A temp CL9_HOME with two indexed fake projects (one beads, one provider none) and a fake bd."""
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "home"))
    calls = tmp_path / "bd-calls"
    fake = tmp_path / "bd"
    fake.write_text(f"#!/bin/sh\necho \"$@\" >> {calls}\nif [ \"$1\" = ready ]; then echo '[]'; "
                    "else echo '[{\"id\":\"a-1\",\"status\":\"open\"},{\"id\":\"a-2\",\"status\":\"closed\"}]'; fi\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("CL9_BD", str(fake))
    idx = index.Index()
    for name, provider in (("alpha", "beads"), ("beta", "none")):
        root = tmp_path / name
        (root / ".cl9").mkdir(parents=True)
        (root / ".cl9" / "project.toml").write_text(
            f'standard = 1\nuuid = "u-{name}"\nname = "{name}"\ntype = "research"\n[tasks]\nprovider = "{provider}"\n')
        (root / "wiki").mkdir()
        (root / "wiki" / "index.md").write_text(f"# {name} home\n")
        idx.register(f"u-{name}", root)
    (tmp_path / "gone").mkdir()
    idx.register("u-gone", tmp_path / "gone")
    idx.projects[-1].removed = "2026-12-24"
    idx.save()
    return tmp_path, calls


def test_index_projects_reads_index_only(fleet):
    ps = live.index_projects()
    assert [(p["id"], p["name"], p["tasks_provider"]) for p in ps] == [(1, "alpha", "beads"), (2, "beta", "none")]


def test_hub_is_lazy_and_counts_only_loaded(fleet):
    _, calls = fleet
    hub = live.Hub(live.index_projects)
    assert hub.loaded() == [] and not calls.exists()
    assert [p["open"] for p in hub.listing()] == [None, None]
    assert hub.get("1").tasks()["state"] == "ok"
    assert hub.loaded() == ["1"]
    assert [p["open"] for p in hub.listing()] == [1, None]
    assert hub.get("2").tasks()["state"] == "none"
    assert all(" " in ln for ln in calls.read_text().splitlines())  # bd ran only for alpha
    hub.stop()


def test_listing_follows_the_index_and_the_master(fleet):
    tmp_path, _ = fleet
    hub = live.Hub(live.index_projects)
    assert [p["master"] for p in hub.listing()] == [None, None]
    alpha = tmp_path / "alpha" / ".cl9"
    with (alpha / "project.toml").open("a") as f:
        f.write('[master]\nsession = "s-1"\n')
    assert hub.listing()[0]["master"] == "stopped"
    (alpha / "master.pid").write_text(f"session=s-1\npid={os.getpid()}\nstarted=\nterminal=-\nstate=idle\nsince=x\n")
    assert hub.listing()[0]["master"] == "idle"
    root = tmp_path / "gamma"  # registered while the server runs
    (root / ".cl9").mkdir(parents=True)
    (root / ".cl9" / "project.toml").write_text('standard = 2\nuuid = "u-gamma"\nname = "gamma"\ntype = "research"\n')
    idx = index.load()
    idx.register("u-gamma", root)
    idx.save()
    new = hub.listing()[-1]
    assert new["name"] == "gamma" and hub.get(str(new["id"])).wiki == []
    hub.stop()


def test_failed_bd_call_is_retried(fleet, monkeypatch):
    tmp_path, _ = fleet
    good = os.environ["CL9_BD"]
    bad = tmp_path / "bad-bd"
    bad.write_text("#!/bin/sh\necho not json\n")
    bad.chmod(0o755)
    monkeypatch.setenv("CL9_BD", str(bad))
    lv = live.Live(tmp_path / "alpha")
    assert lv.tasks()["state"] == "no-db"
    monkeypatch.setenv("CL9_BD", good)
    assert lv.tasks()["state"] == "ok"


def test_global_server_routes(fleet):
    srv = ui.serve_global("127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    get = lambda p: json.loads(urllib.request.urlopen(base + p, timeout=5).read())
    try:
        assert get("/api/project")["mode"] == "global"
        assert [p["name"] for p in get("/api/projects")] == ["alpha", "beta"]
        assert get("/api/p/2/wiki")[0]["title"] == "beta home"
        assert get("/api/p/2/tasks")["state"] == "none"
        with pytest.raises(urllib.error.HTTPError):
            get("/api/p/99/wiki")
        with pytest.raises(urllib.error.HTTPError):
            get("/api/wiki")  # no unprefixed routes in global mode
    finally:
        srv.shutdown()
        srv.server_close()


def test_files_only_from_the_wiki_and_the_deck_folder(fleet):
    tmp_path, _ = fleet
    root = tmp_path / "alpha"
    (root / "secret.png").write_bytes(b"secret")
    deck = root / "slides" / "2026-12-25-d"
    deck.mkdir(parents=True)
    (deck / "slides.md").write_text("# A\n")
    (deck / "ok.png").write_bytes(b"ok")
    (deck / "link.png").symlink_to(root / "secret.png")
    srv = ui.serve_global("127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/p/1/files/slides/2026-12-25-d/"
    try:
        assert urllib.request.urlopen(base + "ok.png", timeout=5).read() == b"ok"
        for bad in ("../../secret.png", "..%2F..%2Fsecret.png", "link.png", "slides.md", f"%2F{str(root)[1:]}/secret.png"):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(base + bad, timeout=5)
            assert e.value.code == 404, bad
    finally:
        srv.shutdown()
        srv.server_close()
