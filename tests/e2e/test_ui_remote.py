"""The web UI over projects on other machines (ADR 0025 §8, openspec specs/ui). The server runs in the test, the other
machine's cl9 behind the fake ssh."""

import base64
import json
import os
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote

import pytest
from conftest import DEV_CL9
from machines import Machine, calls, forget_calls, uuid
from test_start import wait_for

from cl9 import location, registry, ui
from cl9.project import Project
from cl9.providers import ssh
from cl9.ui import remote, watch

pytestmark = pytest.mark.slow

PNG = b"\x89PNG\r\n\x1a\n-not-really"
HOSTILE = ["$(touch PWNED)", "`touch PWNED`", "; touch PWNED #", "--help", "-oProxyCommand=touch PWNED", "a' b\" c", "../../.cl9/index.toml",
           "x\ny", "x\x00y"]


@pytest.fixture
def env(sandbox, monkeypatch):
    for k, v in sandbox.env.items():
        if k.startswith(("CL9_", "FAKE_")) or k == "DO_NOT_TRACK":
            monkeypatch.setenv(k, v)
    return sandbox


@pytest.fixture
def server(env):
    return Machine(env, "server")


@pytest.fixture
def there(server):
    """A project on the server with a task with a comment, wiki pages, a deck, images, and a secret beside them."""
    p = server.project("venus", tasks_provider="beads")
    (p / ".beads/list.json").write_text(json.dumps([{"id": "venus-1", "title": "Look up", "status": "open", "priority": 1, "comment_count": 1}]))
    (p / ".beads/comments-venus-1.json").write_text(json.dumps([{"id": 7, "author": "me", "text": "clouds", "created_at": "2026-01-01"}]))
    (p / "wiki/sky.md").write_text("# Sky\n![a](dot.png)\n")
    (p / "wiki/dot.png").write_bytes(PNG)
    (p / "secret.png").write_bytes(b"secret")
    (p / "wiki/link.png").symlink_to(p / "secret.png")
    deck = p / "slides/2026-01-01-d"
    deck.mkdir(parents=True)
    (deck / "slides.md").write_text("---\ntitle: Deck\n---\n# A\n![x](in.png)\n---\n# B\n")
    (deck / "in.png").write_bytes(PNG)
    (deck / "page.html").write_text("<script>1</script>")
    return p


@pytest.fixture
def known(env, server, there):
    env.cl9("registry", "import", "ssh://server", "--yes")
    forget_calls(env)
    return uuid(there)


@pytest.fixture
def web(env):
    """A server over the registry, and what it took to stop it."""
    started = []

    def start(local=False):
        hub = ui.global_hub(local)
        srv = ui.serve_global("127.0.0.1", 0, hub)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        started.append(srv)
        return Web(hub, f"http://127.0.0.1:{srv.server_address[1]}")

    yield start
    for srv in started:
        srv.shutdown()
        srv.server_close()
        # a question still on its way would end after the test, and write what it found into the real ~/.cl9
        wait_for(lambda hub=srv.hub: not hub._asking, timeout=60)
    assert not (env.ssh / "violations").exists(), (env.ssh / "violations").read_text()


class Web:
    def __init__(self, hub, url):
        self.hub, self.url = hub, url

    def read(self, path):
        with urllib.request.urlopen(self.url + path, timeout=60) as r:
            return r.read(), r.headers

    def get(self, path):
        return json.loads(self.read(path)[0])

    def status(self, path):
        try:
            self.read(path)
        except urllib.error.HTTPError as e:
            return e.code
        return 200

    def projects(self):
        return {p["name"]: p for p in self.get("/api/projects")}


def watches(sandbox):
    return [c for c in calls(sandbox) if " _watch " in c["command"]]


def session(web, pid):
    return web.hub.get(pid)._session  # type: ignore[attr-defined]


def until(q, kind, ok=lambda e: True, seconds=30):
    """The next event of this kind that fits."""
    end = time.monotonic() + seconds
    while True:
        frame = q.get(timeout=max(0.1, end - time.monotonic()))
        event = json.loads(frame.split("data: ", 1)[1])
        if event["type"] == kind and ok(event):
            return event


def test_shown_as_a_local_one_and_follows(env, server, there, known, web):
    env.project("mars")
    w = web()
    assert set(w.projects()) == {"mars", "venus"} and not watches(env)
    wait_for(lambda: w.projects()["venus"]["machine"] == "server" and w.hub._there)
    base = f"/api/p/{known}"
    tasks = w.get(f"{base}/tasks")
    assert tasks["state"] == "ok" and tasks["issues"][0]["title"] == "Look up"
    assert w.get(f"{base}/tasks/venus-1")[0]["text"] == "clouds"
    assert "Sky" in [p["title"] for p in w.get(f"{base}/wiki")]
    assert w.get(f"{base}/slides")[0]["title"] == "Deck"
    assert len(w.get(f"{base}/slides/2026-01-01-d")["slides"]) == 2
    for path in (f"/p/{known}/files/wiki/dot.png", f"/p/{known}/files/slides/2026-01-01-d/in.png", f"{base}/files/wiki/dot.png"):
        body, headers = w.read(path)
        assert body == PNG and headers["content-type"] == "image/png" and "default-src 'self'" in headers["content-security-policy"]
    assert w.projects()["venus"]["open"] == 1
    [call] = watches(env)
    assert call["options"]["BatchMode"] == "yes" and call["tty"] is False and known in call["command"]
    assert (call["options"]["ForwardX11"], call["options"]["ClearAllForwardings"]) == ("no", "yes")

    feed = w.hub.get(known)
    q = feed.subscribe()
    assert until(q, "state")["current"]
    (there / "wiki/new.md").write_text("# Brand new\n")
    until(q, "wiki", lambda e: "new.md" in e["changed"])
    (there / ".beads/list.json").write_text(json.dumps([{"id": "venus-1", "title": "Looked", "status": "closed"}]))
    manifest = there / ".beads/embeddeddolt/x/.dolt/noms/manifest"  # how beads shows that it was written
    manifest.parent.mkdir(parents=True)
    manifest.write_text("2")
    until(q, "tasks", lambda e: e["data"]["issues"][0]["title"] == "Looked")
    feed.unsubscribe(q)
    assert len(watches(env)) == 1
    seen = json.loads((env.cl9_home / "state/seen.json").read_text())
    assert known in seen


def test_an_unknown_uuid_starts_nothing(env, known, web):
    w = web()
    for path in ("/api/p/nope/tasks", "/api/p/$(id)/wiki", "/p/nope/files/wiki/dot.png", f"/api/p/{known[:8]}/wiki"):
        assert w.status(path) == 404, path
    assert not calls(env)


def test_what_the_browser_says_is_data(env, server, there, known, web):
    w = web()
    base = f"/api/p/{known}"
    assert w.get(f"{base}/tasks")["state"] == "ok"
    for bad in HOSTILE:
        q = quote(bad, safe="")
        for path in (f"{base}/tasks/{q}", f"{base}/slides/{q}", f"{base}/files/wiki/{q}.png", f"{base}/files/slides/{q}/in.png",
                     f"{base}/files/slides/2026-01-01-d/{q}.png"):
            assert w.status(path) == 404, path
    deck = f"/p/{known}/files/slides/2026-01-01-d/"
    for bad in ("../../secret.png", "..%2F..%2Fsecret.png", "page.html", "slides.md", f"%2F{str(there)[1:]}/secret.png", "a" * 5000 + ".png"):
        assert w.status(deck + bad) == 404, bad
    for bad in ("link.png", "../secret.png", "..%2Fsecret.png"):
        assert w.status(f"/p/{known}/files/wiki/{bad}") == 404, bad
    [call] = watches(env)  # the same one all along: nothing of this ended it
    assert "PWNED" not in json.dumps(calls(env)) and call["command"].endswith(f"_watch -- {there} {known}")
    assert not list(env.root.rglob("PWNED"))


def test_not_reached_blocks_nothing(env, server, there, known, web, monkeypatch):
    env.project("mars")
    w = web()
    wait_for(lambda: w.projects() and w.hub._there)
    server.down()
    w = web()
    began = time.monotonic()
    w.projects()
    assert time.monotonic() - began < 3
    venus = wait_for(lambda: (p := w.projects()["venus"])["problem"] and p)
    assert venus["problem"] == "not reached" and venus["seen"] and venus["name"] == "venus"
    assert w.status(f"/api/p/{known}/wiki") == 502
    mars = w.projects()["mars"]
    assert mars["problem"] == "" and w.status(f"/api/p/{mars['uuid']}/wiki") == 200


def test_a_slow_machine_holds_up_no_other(env, server, there, known, web, monkeypatch):
    monkeypatch.setattr(remote.RemoteLive, "first", 1.0)
    mars = env.project("mars")
    server.mode("slow")
    w = web()
    waiting = threading.Thread(target=w.status, args=(f"/api/p/{known}/wiki",), daemon=True)
    waiting.start()
    time.sleep(0.3)
    began = time.monotonic()
    w.projects()
    assert w.status(f"/api/p/{uuid(mars)}/wiki") == 200
    assert time.monotonic() - began < 3
    waiting.join(20)
    assert not waiting.is_alive()


def test_a_broken_connection_keeps_the_content(env, server, there, known, web, monkeypatch):
    monkeypatch.setattr(remote, "FIRST_PAUSE", 0.2)
    monkeypatch.setattr(remote, "LAST_PAUSE", 0.5)
    w = web()
    feed = w.hub.get(known)
    q = feed.subscribe()
    until(q, "state", lambda e: e["current"])
    server.down()
    subprocess.run(["pkill", "-KILL", "-f", f"_watch -- {there} "], check=True)  # the connection is gone: its shell and cl9
    state = until(q, "state", lambda e: not e["current"])
    assert state["problem"] == "broken off" and state["seen"] and state["machine"] == "server"
    assert until(q, "state", lambda e: e["problem"] == "not reached")
    assert "Sky" in [p["title"] for p in w.get(f"/api/p/{known}/wiki")]
    assert w.get(f"/api/p/{known}/tasks")["state"] == "ok"
    assert w.status(f"/api/p/{known}/tasks/venus-1") == 502
    (there / "wiki/later.md").write_text("# Later\n")
    server.up()
    until(q, "state", lambda e: e["current"])
    assert "Later" in [p["title"] for p in w.get(f"/api/p/{known}/wiki")]
    feed.unsubscribe(q)


def alive(session_):
    return session_._p.poll() is None


def test_nothing_runs_once_nobody_looks(env, there, known, web, monkeypatch):
    monkeypatch.setattr(remote.RemoteLive, "idle", 1.0)
    w = web()
    feed = w.hub.get(known)
    q = feed.subscribe()
    until(q, "state", lambda e: e["current"])
    running = session(w, known)
    time.sleep(2)
    assert alive(running), "a browser is connected"
    feed.unsubscribe(q)
    wait_for(lambda: not alive(running))  # the shell there has waited for cl9
    assert running._p.returncode == 0
    time.sleep(1)
    assert len(watches(env)) == 1
    assert w.get(f"/api/p/{known}/wiki")  # what was there, at once
    wait_for(lambda: len(watches(env)) == 2)


def test_stopping_the_server_ends_the_watch(env, there, known, web):
    w = web()
    w.get(f"/api/p/{known}/wiki")
    running = session(w, known)
    w.hub.stop()
    assert running._p.returncode == 0


@pytest.mark.parametrize("how", [signal.SIGINT, signal.SIGTERM, signal.SIGKILL])
def test_nothing_stays_behind_when_the_server_ends(env, there, known, how):
    """`cl9 global ui` itself, however it ends: the pipes close, and so does the command on the other machine."""
    srv = subprocess.Popen([DEV_CL9, "global", "ui", "--no-open"], env=env.env, stdout=subprocess.PIPE, text=True)
    running = lambda: subprocess.run(["pgrep", "-f", f"_watch -- {there} "], capture_output=True, check=False).returncode == 0
    try:
        url = srv.stdout.readline().split()[-4]
        with urllib.request.urlopen(f"{url}api/p/{known}/wiki", timeout=60) as r:
            assert r.status == 200
        assert running()
        srv.send_signal(how)
        srv.wait(20)
        wait_for(lambda: not running())
    finally:
        srv.kill()


def test_follows_the_registry(env, server, there, known, web):
    w = web()
    w.get(f"/api/p/{known}/wiki")
    old, running = w.hub.get(known), session(w, known)
    moved = there.parent / "moved"
    there.rename(moved)
    wait_for(lambda: not alive(running))
    env.cl9("registry", "import", f"ssh://server{moved}", "--yes")
    assert "Sky" in [p["title"] for p in w.get(f"/api/p/{known}/wiki")]
    assert old.stopped.is_set() and w.hub.get(known) is not old
    index = env.cl9_home / "index.toml"
    index.write_text(index.read_text().split("[[remote]]")[0])
    assert w.status(f"/api/p/{known}/wiki") == 404 and not w.hub.loaded()


def test_only_this_machine(env, known, web):
    env.project("mars")
    w = web(local=True)
    assert set(w.projects()) == {"mars"} and w.status(f"/api/p/{known}/wiki") == 404
    assert not calls(env)


def test_without_other_machines_ssh_never_starts(env, web):
    mars = env.project("mars")
    w = web()
    assert set(w.projects()) == {"mars"} and w.status(f"/api/p/{uuid(mars)}/wiki") == 200
    assert not calls(env)


def line(**message):
    return json.dumps(message).encode() + b"\n"


EMPTY = (line(type="tasks", data={"state": "ok", "issues": []}) + line(type="wiki", changed=[], removed=[], pages=[])
         + line(type="slides", changed=[], removed=[], decks=[], data={}))


@pytest.mark.parametrize("answer", [
    b"hello\n",
    b"[1]\n",
    line(type="tasks", data={"state": "ok", "issues": [{"id": 1, "title": "t", "status": "open"}]}),
    line(type="wiki", changed=[], removed=[], pages=[{"slug": "a"}]),
    line(type="slides", changed=[], removed=[], decks="x", data={}),
    b"[" * 100_000 + b"\n",
    b"x" * 5000 + b"\n",
], ids=["no json", "no object", "a wrong type", "a field missing", "no list", "deep", "too long"])
def test_a_wrong_answer(env, server, known, web, monkeypatch, answer):
    monkeypatch.setattr(remote, "LINE_LIMIT", 4000 if answer.startswith(b"xxx") else 1 << 20)
    server.mode("watch", answer.decode())
    w = web()
    assert w.status(f"/api/p/{known}/wiki") == 502
    feed = w.hub.get(known)
    assert feed._problem == "wrong answer" and not feed._got and feed._tasks is None  # type: ignore[attr-defined]


def test_only_known_messages_and_fields_are_taken(env, server, known, web):
    page = {"slug": "a", "rel": "a.md", "title": "A", "type": "", "tags": [], "created": "", "updated": "", "markdown": "m", "backlinks": [],
            "evil": "<script>"}
    server.mode("watch", (EMPTY + line(type="run", command="x") + line(type="answer", id=99, data=1)
                          + line(type="wiki", changed=["a.md"], removed=[], pages=[page], more=1)).decode())
    w = web()
    w.get(f"/api/p/{known}/tasks")
    pages = wait_for(lambda: w.get(f"/api/p/{known}/wiki"))
    assert pages == [{k: v for k, v in page.items() if k != "evil"}]


@pytest.mark.parametrize(("data", "status"), [
    ({"suffix": ".png", "content": base64.b64encode(PNG).decode()}, 200),
    ({"suffix": ".html", "content": base64.b64encode(b"<script>").decode()}, 502),
    ({"suffix": "text/html", "content": ""}, 502),
    ({"suffix": ".png", "content": "not base64!"}, 502),
    ({"suffix": ".png", "content": base64.b64encode(b"x" * 2000).decode()}, 502),
], ids=["an image", "a page", "a type of its own", "garbage", "too large"])
def test_a_wrong_image(env, server, known, web, monkeypatch, data, status):
    monkeypatch.setattr(remote, "IMAGE_LIMIT", 1000)
    # the fake answers no request: the answer to the first one, number 1, is put in as if it had been read
    server.mode("watch", EMPTY.decode())
    w = web()
    w.get(f"/api/p/{known}/wiki")
    feed = w.hub.get(known)
    wait_for(lambda: feed._current)  # type: ignore[attr-defined]

    def answer(data_):
        feed._take(line(type="answer", id=1, data=data_))  # type: ignore[attr-defined]

    send = feed._session.send  # type: ignore[attr-defined]
    monkeypatch.setattr(feed._session, "send", lambda raw: (send(raw), answer(data)))  # type: ignore[attr-defined]
    assert w.status(f"/p/{known}/files/wiki/a.png") == status


@pytest.mark.parametrize("how", ["deaf", "mute"])
def test_a_machine_that_stops_reading_holds_nobody(env, server, known, web, monkeypatch, how):
    """It sends its three first messages and never reads: writes fill the pipe."""
    monkeypatch.setattr(ssh.Session, "deadline", 1.0)
    monkeypatch.setattr(remote.RemoteLive, "idle", 2.0)
    monkeypatch.setattr(remote.RemoteLive, "ping", 0.2)
    monkeypatch.setattr(remote, "FIRST_PAUSE", 0.2)
    server.mode("watch", EMPTY.decode())
    server.mode(how)
    w = web()
    before = set(threading.enumerate())
    w.get(f"/api/p/{known}/wiki")
    if how == "deaf":
        stuck = session(w, known)
        statuses = []
        asking = [threading.Thread(target=lambda: statuses.append(w.status(f"/api/p/{known}/tasks/{'x' * 4000}"))) for _ in range(40)]
        for t in asking:
            t.start()
        for t in asking:
            t.join(30)
        assert statuses == [502] * 40
        assert not alive(stuck)
    else:
        running = session(w, known)
        wait_for(lambda: not alive(running), timeout=30)
    (env.ssh / f"server.{how}").unlink()
    (env.ssh / "server.watch").unlink()
    wait_for(lambda: w.status(f"/api/p/{known}/wiki") == 200 and w.hub.get(known)._current, timeout=30)  # type: ignore[attr-defined]
    w.hub.stop()
    wait_for(lambda: not set(threading.enumerate()) - before, timeout=30)


def test_a_large_image_and_a_large_wiki(env, server, there, known, web):
    big = PNG + os.urandom(remote.LINE_LIMIT)
    (there / "wiki/big.png").write_bytes(big)
    w = web()
    assert w.read(f"/p/{known}/files/wiki/big.png")[0] == big
    feed = w.hub.get(known)
    q = feed.subscribe()
    until(q, "state", lambda e: e["current"])
    (there / "wiki/huge.md").write_text("# Huge\n" + "word " * (remote.LINE_LIMIT // 4))
    until(q, "wiki", lambda e: "too large" in e["pages"][0]["title"])
    assert "too large" in w.get(f"/api/p/{known}/wiki")[0]["markdown"]
    assert w.get(f"/api/p/{known}/tasks")["state"] == "ok" and feed._problem == ""  # type: ignore[attr-defined]
    feed.unsubscribe(q)
    assert len(watches(env)) == 1


@pytest.mark.parametrize("what", ["not asked for", "not an image", "more than an image"])
def test_a_long_line_is_only_an_image_that_was_asked_for(env, server, known, web, monkeypatch, what):
    monkeypatch.setattr(remote, "LINE_LIMIT", 1000)
    server.mode("watch", EMPTY.decode())
    w = web()
    w.get(f"/api/p/{known}/wiki")
    feed = w.hub.get(known)
    wait_for(lambda: feed._current)  # type: ignore[attr-defined]
    start = b'{"type": "answer", "id": 1, "data": {"suffix": ".png", "content": "'
    long = {"not asked for": start + b"A" * 2000 + b'"}}\n',
            "not an image": b'{"type": "answer", "id": 1, "data": [' + b"[]," * 2000 + b"[]]}\n",
            "more than an image": start + b"A" * 2000 + b'", "more": [[], []]}}\n'}[what]
    asked = remote._Asked(for_image=what != "not asked for")
    feed._asked[1] = asked  # type: ignore[attr-defined]

    class Rest:
        def line(self, limit):
            return long[1001:]

    with pytest.raises(ValueError):
        feed._take_image(long[:1001], Rest())  # type: ignore[attr-defined, arg-type]
    assert not asked.done.is_set()


@pytest.mark.parametrize(("error", "said"), [("x" * 100_000, "x" * 500), ({"a": "b"}, "wrong answer"), (5, "wrong answer")])
def test_an_error_from_there_is_text_and_short(env, server, known, web, monkeypatch, error, said):
    server.mode("watch", EMPTY.decode())
    w = web()
    w.get(f"/api/p/{known}/wiki")
    feed = w.hub.get(known)
    wait_for(lambda: feed._current)  # type: ignore[attr-defined]
    send = feed._session.send  # type: ignore[attr-defined]
    monkeypatch.setattr(feed._session, "send", lambda raw: (send(raw), feed._take(line(type="answer", id=1, error=error))))  # type: ignore[attr-defined]
    with pytest.raises(urllib.error.HTTPError) as e:
        w.read(f"/api/p/{known}/tasks/venus-1")
    assert e.value.code == 502 and json.load(e.value)["error"] == f"server: {said}"


def look_row(**more):
    return {"asked": "/a", "path": "/a", "uuid": "25404251-2375-4a7e-9d55-000000000000", "project": "p", "problem": "", "agent": None,
            "outdated": False} | more


def looked(env, server, answer):
    server.mode("answer", answer)
    return registry._ask(location.Location("server", path="/a"), ["/a"])


def test_what_look_says_has_a_size(env, server):
    a = looked(env, server, json.dumps([look_row(project="n" * 100_000)]))
    assert a.problem == "" and a.rows[0]["project"] == "n" * 200
    for field in ("path", "problem", "agent", "asked"):
        assert looked(env, server, json.dumps([look_row(**{field: "/" * 5000})])).problem == "wrong answer", field
    began = time.monotonic()
    a = looked(env, server, json.dumps([look_row(more="x" * 2_000_000)]))
    assert a.problem == "wrong answer" and "more than" in a.detail and time.monotonic() - began < 10


# ---- `_watch` itself ----------------------------------------------------------------------------

def start_watch(sandbox, project, pid=None, **kw):
    return subprocess.Popen([DEV_CL9, "--local", "_watch", "--", str(project), pid or uuid(project)], env={**sandbox.env, **kw},
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def said(p):
    return json.loads(p.stdout.readline())


def ask(p, **request):
    p.stdin.write(line(**request))
    p.stdin.flush()
    while (m := said(p))["type"] != "answer":
        pass
    return m


def test_watch_checks_what_is_asked_and_ends_with_stdin(sandbox):
    p = sandbox.project("venus", tasks_provider="beads")
    (p / ".beads/list.json").write_text(json.dumps([{"id": "venus-1", "title": "t", "status": "open"}]))
    (p / ".beads/comments---help.json").write_text(json.dumps([{"text": "not from the list"}]))
    (p / "secret.png").write_bytes(b"secret")
    w = start_watch(sandbox, p)
    try:
        assert [said(w)["type"] for _ in range(3)] == ["tasks", "wiki", "slides"]
        assert ask(w, id=1, ask="comments", task="venus-1")["data"] == []
        for n, request in enumerate([{"ask": "comments", "task": "--help"}, {"ask": "comments", "task": 5},
                                     {"ask": "file", "deck": None, "path": "../secret.png"},
                                     {"ask": "file", "deck": None, "path": str(p / "secret.png")},
                                     {"ask": "file", "deck": "..", "path": "secret.png"}, {"ask": "deck", "deck": "../wiki"},
                                     {"ask": "run", "command": "id"}]):
            assert ask(w, id=10 + n, **request).get("missing") is True, request
        w.stdin.write(b"not json\n[1]\n" + line(ask="ping"))
        assert ask(w, id=2, ask="comments", task="venus-1")["data"] == []
        w.stdin.close()
        assert w.wait(20) == 0
    finally:
        w.kill()


def test_watch_is_only_for_that_project(sandbox):
    p = sandbox.project("venus")
    w = start_watch(sandbox, p, "00000000-0000-0000-0000-000000000000")
    out, err = w.communicate(timeout=20)
    assert w.returncode == 96 and out == b"" and b"no project" in err


def test_watch_ends_when_nothing_arrives(env):
    """A connection that is gone without a word: stdin stays open."""
    p = env.project("venus")
    (stdin, keep), (out, into) = os.pipe(), os.pipe()
    threading.Thread(target=lambda: all(iter(lambda: os.read(out, 4096), b"")), daemon=True).start()
    began = time.monotonic()
    watch.watch(Project.load(p.resolve()), uuid(p), stdin, into, silence=1.0)
    assert 1.0 <= time.monotonic() - began < 10
    for fd in (keep, into):
        os.close(fd)
