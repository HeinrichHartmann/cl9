"""The web UI's stop, start and restart (ADR 0033): the PIN, the lockout, cross-site requests, and the actions, with an agent
that is only pretended. The PIN here is made up."""

from __future__ import annotations

import http.client
import json
import threading
import time
from pathlib import Path

import pytest

from cl9 import actions, index, ui
from cl9.parts import PartError, Running
from cl9.providers.claude import ClaudeCode
from cl9.providers.herdr import Herdr
from cl9.ui import control

PIN = "4071"


class FakeAgent:
    def __init__(self) -> None:
        self.state: str | None = None  # None: not running
        self.calls: list[str] = []
        self.fails = ""
        self.hold = threading.Event()
        self.hold.set()

    def status(self, _=None) -> Running | None:
        return Running("s", 1, "tmux:%1", self.state, "") if self.state else None

    def start(self, _=None) -> None:
        self.hold.wait(10)
        self.calls.append("start")
        if self.fails:
            raise PartError(self.fails)
        self.state = "idle"

    def stop(self, _=None) -> None:
        self.calls.append("stop")
        self.state = None


@pytest.fixture
def agent(monkeypatch) -> FakeAgent:
    fake = FakeAgent()
    for name in ("status", "start", "stop"):
        monkeypatch.setattr(ClaudeCode, name, lambda self, name=name: getattr(fake, name)())
    return fake


@pytest.fixture
def server(tmp_path: Path, monkeypatch, agent):
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "home"))
    idx = index.Index()
    root = tmp_path / "alpha"
    (root / ".cl9").mkdir(parents=True)
    (root / "cl9.toml").write_text('apiVersion = "cl9/v99"\nkind = "Project"\n[metadata]\nuuid = "u-alpha"\nname = "alpha"\nlabels = {type = "research"}\n[spec.tasks]\nprovider = "none"\n')
    idx.register("u-alpha", root)
    idx.save()
    monkeypatch.setattr(actions, "STANDARD", 1)
    running = []

    def serve(pin: str = PIN):
        hub = ui.global_hub(True)
        c = control.Control(hub, pin)
        srv = ui.serve_global(hub=hub, control=c)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        running.append(srv)
        return Client(srv.server_address[1], c)

    yield serve
    for srv in running:
        srv.shutdown()
        srv.server_close()


class Client:
    def __init__(self, port: int, c: control.Control):
        self.port, self.control, self.cookie = port, c, ""

    def request(self, method: str, path: str, body: object = None, headers: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, None if body is None else json.dumps(body), headers or {})
            r = conn.getresponse()
            raw = r.read()
            return r.status, json.loads(raw) if r.getheader("content-type", "").startswith("application/json") else raw, r
        finally:
            conn.close()

    def page(self) -> dict:
        """The headers the page sends."""
        return {"X-CL9-Action": "1", "Origin": f"http://127.0.0.1:{self.port}", **({"Cookie": self.cookie} if self.cookie else {})}

    def post(self, path: str, body: object = None, headers: dict | None = None):
        return self.request("POST", path, body or {}, self.page() if headers is None else headers)[:2]

    def unlock(self, pin: str = PIN) -> int:
        code, _, r = self.request("POST", "/api/unlock", {"pin": pin}, self.page())
        if code == 200:
            given = r.getheader("set-cookie")
            assert "HttpOnly" in given and "SameSite=Strict" in given and pin not in given
            self.cookie = given.split(";")[0]
        return code

    def act(self, name: str):
        return self.post(f"/api/p/u-alpha/agent/{name}")

    def row(self) -> dict:
        [row] = self.request("GET", "/api/projects")[1]
        return row

    def state(self) -> dict:
        return self.request("GET", "/api/actions", headers={"Cookie": self.cookie})[1]


def wait_for(fn):
    end = time.monotonic() + 5
    while not fn():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.02)


def test_actions_need_the_pin(server, agent):
    web = server()
    assert web.state() == {"enabled": True, "unlocked": False, "digits": 4}
    assert web.act("start") == (401, {"error": "locked"}) and not agent.calls
    assert web.unlock("0000") == 401
    web.cookie = f"{control.COOKIE}=forged"
    assert web.act("start")[0] == 401
    assert web.unlock() == 200 and web.state()["unlocked"]
    assert web.act("start")[0] == 202
    wait_for(lambda: web.row()["action"] is None)
    assert agent.calls == ["start"]


def test_without_a_pin_there_are_no_actions(server, agent):
    web = server("")
    assert web.state() == {"enabled": False, "unlocked": False, "digits": 0}
    assert web.unlock("") == 403
    web.cookie = f"{control.COOKIE}={control.token('')}"  # what an empty PIN would give
    assert web.act("start")[0] == 403 and not agent.calls


def test_a_changed_pin_ends_the_cookie(server, agent):
    web = server()
    web.unlock()
    other = server("55555")
    other.cookie = web.cookie
    assert other.act("start")[0] == 401


def test_five_wrong_pins_lock_for_a_while(server, monkeypatch):
    web = server()
    now = [1000.0]
    monkeypatch.setattr(control.time, "monotonic", lambda: now[0])
    assert [web.unlock("0000") for _ in range(5)] == [401] * 5
    assert web.unlock() == 429  # also the right one
    now[0] += 31
    assert web.unlock() == 200


def test_a_request_from_elsewhere_is_refused(server, agent):
    web = server()
    web.unlock()
    good = web.page()
    for headers in ({k: v for k, v in good.items() if k != "X-CL9-Action"}, {k: v for k, v in good.items() if k != "Origin"},
                    {**good, "Origin": "http://evil.example"}, {**good, "Origin": "null"}):
        assert web.post("/api/p/u-alpha/agent/start", headers=headers) == (403, {"error": "not from this page"})
        assert web.post("/api/unlock", {"pin": PIN}, headers=headers)[0] == 403
    assert not agent.calls
    assert web.request("GET", "/api/p/u-alpha/agent/start")[0] == 404
    assert web.request("PUT", "/api/p/u-alpha/agent/start", {}, good)[0] == 501


def test_bad_requests(server, agent):
    web = server()
    web.unlock()
    assert web.post("/api/unlock", [1])[0] == 400
    assert web.post("/api/unlock", {"pin": "1" * 2000})[0] == 413
    assert web.act("export")[0] == 404
    assert web.post("/api/p/nobody/agent/start")[0] == 404
    assert web.post("/api/cron")[0] == 404
    assert web.act("cancel")[0] == 409 and not agent.calls


def test_stop_waits_for_the_turn_and_can_be_cancelled(server, agent):
    web = server()
    web.unlock()
    agent.state = "working"
    assert web.act("stop")[0] == 202
    assert web.row()["action"] == {"name": "stop", "waiting": True}
    assert web.act("restart") == (409, {"error": "a stop is pending already"})
    assert web.act("cancel")[0] == 202
    wait_for(lambda: web.row()["action"] is None)
    assert not agent.calls and agent.state == "working" and web.row()["error"] is None
    web.act("stop")
    agent.state = "blocked"  # a question is not the end of the turn
    time.sleep(0.7)
    assert not agent.calls
    agent.state = "idle"
    wait_for(lambda: agent.calls == ["stop"] and web.row()["action"] is None)


def test_restart_and_what_goes_wrong_is_said_in_the_row(server, agent):
    web = server()
    web.unlock()
    agent.state = "idle"
    assert web.act("restart")[0] == 202
    wait_for(lambda: web.row()["action"] is None)
    assert agent.calls == ["stop", "start"]
    agent.state, agent.fails = None, "nothing came up"
    web.act("start")
    wait_for(lambda: web.row()["error"] == "nothing came up")
    agent.fails = ""
    web.act("start")
    wait_for(lambda: agent.state == "idle" and web.row()["action"] is None)
    assert web.row()["error"] is None


def test_an_action_that_ends_while_the_list_is_read_is_still_pending_there(server, agent, monkeypatch):
    """Else the row would show the state from before the action, and nothing pending."""
    web = server()
    web.unlock()
    agent.hold.clear()
    web.act("start")
    listing = web.control.hub.listing

    def slow() -> list[dict]:
        rows = listing()
        agent.hold.set()
        wait_for(lambda: not web.control.jobs)
        return rows

    monkeypatch.setattr(web.control.hub, "listing", slow)
    assert web.row()["action"] == {"name": "start", "waiting": False}


def test_open_streams_are_told(server, agent):
    web = server()
    web.unlock()
    live = web.control.hub.get("u-alpha")
    q = live.subscribe()
    web.act("start")
    said = [q.get(timeout=5), q.get(timeout=5)]
    assert all(s.startswith("event: agent\n") and "u-alpha" in s for s in said)


def test_a_start_cannot_be_cancelled(server, agent):
    web = server()
    web.unlock()
    agent.hold.clear()
    web.act("start")
    assert web.act("cancel")[0] == 409
    agent.hold.set()
    wait_for(lambda: agent.calls == ["start"])


def test_a_ui_without_control_takes_no_post(server):
    srv = ui.serve_global()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        web = Client(srv.server_address[1], None)  # type: ignore[arg-type]
        assert web.post("/api/p/u-alpha/agent/start")[0] == 501
        assert web.state()["enabled"] is False
    finally:
        srv.shutdown()
        srv.server_close()


def test_herdr_takes_the_ended_terminal_away(tmp_path: Path, monkeypatch):
    """`hc kill` ends it, `hc rm` removes it, so Herdr closes its tab, and the space if that was all of it. No other one is named."""
    calls = []
    monkeypatch.setattr(Herdr, "_call", lambda self, argv, *a, **kw: (calls.append(argv[1:]), (argv[1] == "kill", ""))[1])
    Herdr(None).close("t7")  # type: ignore[arg-type]  # a Herdr that does not know `rm` does not make the stop fail
    assert calls == [["kill", "t7"], ["rm", "t7"]]
