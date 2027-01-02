"""`cl9 daemon run` as a real process, with the private tmux server, the fake Claude and the fake launchctl.

No test waits for a time of day: each entry was due a moment ago, and the state says it was last looked at before that.
CL9_DAEMON_ROUND makes the rounds short."""

import json
import os
import re
import signal
import socket
import subprocess
import sys
import tomllib
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest
from conftest import DEV_CL9
from test_send import pid_record, show, start
from test_start import make, wait_for

pytestmark = pytest.mark.slow

mac = pytest.mark.skipif(sys.platform != "darwin", reason="launchd is macOS's")


def free_port() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return str(s.getsockname()[1])


def configure(sandbox, port: str, *addresses: str) -> None:
    sandbox.cl9_home.mkdir(exist_ok=True)
    (sandbox.cl9_home / "daemon.toml").write_text(f"port = {port}\nlisten = {json.dumps(addresses or ['127.0.0.1'])}\n")


class Daemon:
    def __init__(self, sandbox, *args, command=("daemon", "run"), log="daemon.out", at="0", listen=("127.0.0.1",), env=None):
        self.log = sandbox.root / log
        if command == ("daemon", "run"):
            configure(sandbox, at, *listen)
        else:
            args = ("--port", at, *args)
        with self.log.open("w") as out:
            self.proc = subprocess.Popen([str(DEV_CL9), *command, *args], stdout=out, stderr=subprocess.STDOUT,
                                         env={**sandbox.env, "CL9_DAEMON_ROUND": "0.2", "PYTHONUNBUFFERED": "1", **(env or {})})

    def url(self) -> str:
        def found():
            assert self.proc.poll() is None, self.log.read_text()
            return re.search(r"http://127\.0\.0\.1:\d+/", self.log.read_text())

        return wait_for(found, timeout=30)[0]

    def port(self) -> str:
        return self.url().rsplit(":", 1)[1].strip("/")

    def get(self, path: str):
        with urllib.request.urlopen(self.url() + path, timeout=30) as r:
            return json.load(r)

    def stop(self) -> int:
        self.proc.send_signal(signal.SIGTERM)
        return self.proc.wait(timeout=20)


@pytest.fixture
def daemons(sandbox):
    started = []

    def run(*args, **kw):
        started.append(Daemon(sandbox, *args, **kw))
        return started[-1]

    yield run
    for d in started:
        if d.proc.poll() is None:
            d.proc.kill()
            d.proc.wait(timeout=20)


def mark(p, state: str) -> None:
    record = p / ".cl9/master.pid"
    record.write_text(re.sub(r"state=\w+", f"state={state}", record.read_text()))


def labelled(sandbox, name, running=True):
    p = make(sandbox, name)
    f = p / "cl9.toml"
    f.write_text(f.read_text().replace("[metadata.labels]\n", '[metadata.labels]\nroutine = "daily"\n'))
    if running:
        start(sandbox, p)
        wait_for(lambda: pid_record(p).get("state") == "started", timeout=30)
    return p


def due_now(sandbox, name: str) -> str:
    """Add an entry that was due two minutes ago and is not handled yet (no daemon runs meanwhile). Its msg id."""
    due = (datetime.now() - timedelta(minutes=2)).replace(second=0, microsecond=0)
    cron = f"{due.minute} {due.hour} * * *"
    sandbox.cl9_home.mkdir(exist_ok=True)
    with (sandbox.cl9_home / "cron.toml").open("a") as f:
        f.write(f'[{name}]\ncron = "{cron}"\nto = "routine=daily"\ntext = "do {name}"\n')
    path = sandbox.cl9_home / "state/cron.json"
    state = json.loads(path.read_text()) if path.exists() else {"handled": {}, "waiting": [], "results": {}}
    path.parent.mkdir(exist_ok=True)
    state["handled"][name] = {"cron": cron, "at": f"{(due - timedelta(minutes=10)).astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"}
    path.write_text(json.dumps(state))
    return f"{name}-{due.astimezone(UTC):%Y%m%d-%H%M}"


def results(sandbox, entry: str) -> dict:
    data = json.loads(sandbox.cl9("cron", "list", "--json").stdout)
    return {p["name"]: p["result"] for e in data["entries"] if e["name"] == entry for p in e["projects"]}


def test_a_due_prompt_reaches_the_labelled_projects(sandbox, tmux, daemons):
    a, b = labelled(sandbox, "a"), labelled(sandbox, "b")
    c = make(sandbox, "c")
    start(sandbox, c)
    msg = due_now(sandbox, "morning")
    d = daemons()
    wait_for(lambda: show(sandbox, a, msg)["replied"] and show(sandbox, b, msg)["replied"], timeout=30)
    assert show(sandbox, a, msg)["sent"] and not (c / ".cl9/msgs").exists()
    res = json.loads(sandbox.cl9("broadcast", "-l", "routine=daily", "--json", "msg", "show", msg).stdout)
    assert [(e["name"], e["result"]["reply"]) for e in res] == [("a", "reply from a: done"), ("b", "reply from b: done")]
    [entry] = d.get("api/cron")["entries"]  # the UI of the same process
    assert [(p["name"], p["result"]) for p in entry["projects"]] == [("a", "sent"), ("b", "sent")]
    assert "daemon: running" in sandbox.cl9("daemon", "status").stdout
    assert d.stop() == 0
    assert "daemon: not running" in sandbox.cl9("daemon", "status").stdout


def test_working_blocked_started_later_and_restart(sandbox, tmux, daemons):
    a, b, c = labelled(sandbox, "a"), labelled(sandbox, "b", running=False), labelled(sandbox, "c")
    mark(a, "blocked")
    mark(c, "working")
    msg = due_now(sandbox, "morning")
    d = daemons()
    wait_for(lambda: show(sandbox, c, msg)["replied"], timeout=30)  # during a turn: sent at once
    assert results(sandbox, "morning") == {"a": "waiting", "b": "waiting", "c": "sent"}
    assert not (a / ".cl9/msgs").exists() and not (b / ".cl9/msgs").exists()
    mark(a, "idle")
    start(sandbox, b)  # its hook reports: ready
    wait_for(lambda: show(sandbox, a, msg)["replied"] and show(sandbox, b, msg)["replied"], timeout=30)
    assert d.stop() == 0

    second = due_now(sandbox, "second")  # something to send shows that the new daemon has had its rounds
    daemons(log="again.out")
    wait_for(lambda: show(sandbox, a, second)["replied"], timeout=30)
    assert sorted(f.name for f in (a / ".cl9/msgs").glob("*.sent")) == sorted([f"{msg}.sent", f"{second}.sent"])  # once
    assert results(sandbox, "morning") == {"a": "sent", "b": "sent", "c": "sent"}
    log = [json.loads(ln) for ln in (sandbox.cl9_home / "cache/audit.jsonl").read_text().splitlines()]
    assert [e["event"] for e in log if e["entry"] == "morning" and e["project"] == tomllib.loads((b / "cl9.toml").read_text())["metadata"]["uuid"]] == ["due", "waiting", "sent"]


def test_a_second_daemon_refuses(sandbox, daemons):
    first = daemons()
    first.url()
    r = sandbox.cl9("daemon", "run", check=False)
    assert r.returncode == 1 and "a daemon already runs" in r.stderr
    assert first.get("api/project")["mode"] == "global"
    ui = daemons("--no-open", command=("global", "ui"), log="ui.out")  # the UI alone needs no lock
    assert ui.get("api/project")["mode"] == "global"
    assert first.stop() == 0
    again = daemons(log="again.out")  # the lock is free
    assert again.get("api/project")["mode"] == "global"
    assert again.stop() == 0


def test_a_taken_port_holds_up_only_the_ui(sandbox, tmux, daemons):
    a = labelled(sandbox, "a")
    other = daemons("--no-open", command=("global", "ui"), log="ui.out")
    port = other.port()
    msg = due_now(sandbox, "morning")
    d = daemons(at=port)
    wait_for(lambda: show(sandbox, a, msg)["replied"], timeout=30)  # sent meanwhile
    assert "is taken" in d.log.read_text() and "http://" not in d.log.read_text()
    other.proc.kill()
    other.proc.wait(timeout=20)
    assert d.port() == port
    assert d.get("api/cron")["entries"][0]["name"] == "morning"
    assert d.stop() == 0


def test_two_addresses_and_one_that_is_not_there(sandbox, daemons):
    """192.0.2.1 is for documentation, so no machine has it: like the address of a VPN that is not up."""
    try:
        with socket.socket(socket.AF_INET6) as s:
            s.bind(("::1", 0))
    except OSError:
        pytest.skip("no IPv6 here")
    port = free_port()
    d = daemons(at=port, listen=("192.0.2.1", "127.0.0.1", "::1"))
    wait_for(lambda: f"http://[::1]:{port}/" in d.log.read_text(), timeout=30)
    assert d.get("api/project")["mode"] == "global"
    with urllib.request.urlopen(f"http://[::1]:{port}/api/project", timeout=30) as r:
        assert json.load(r)["mode"] == "global"
    assert d.log.read_text().count("cannot serve on 192.0.2.1") == 1
    assert d.stop() == 0


def test_a_hanging_screen_manager_holds_up_only_its_project(sandbox, tmux, daemons):
    a = make(sandbox, "a", manager="herdr")
    f = a / "cl9.toml"
    f.write_text(f.read_text().replace("[metadata.labels]\n", '[metadata.labels]\nroutine = "daily"\n'))
    (a / ".cl9/state.json").write_text('{\n  "agent": {\n    "session": "H1"\n  }\n}\n')
    (a / ".cl9/master.pid").write_text(f"session=H1\npid={os.getpid()}\nterminal=herdr:t1\nstate=idle\nsince=x\n")
    b = labelled(sandbox, "b")
    msg = due_now(sandbox, "morning")
    daemons(env={"FAKE_HC_HANG": "1"})
    wait_for(lambda: show(sandbox, b, msg)["replied"], timeout=60)
    assert results(sandbox, "morning") == {"a": "uncertain", "b": "sent"}

    def last_round():
        return json.loads(sandbox.cl9("cron", "list", "--json").stdout)["last_round"]

    seen = wait_for(last_round, timeout=30)
    wait_for(lambda: last_round() != seen, timeout=30)  # later rounds run


@mac
def test_install_twice_port_in_use_uninstall(sandbox, daemons):
    r = sandbox.cl9("daemon", "uninstall")
    assert r.stdout == "not installed\n"
    other = daemons("--no-open", command=("global", "ui"), log="ui.out")
    port = other.port()
    configure(sandbox, port)
    r = sandbox.cl9("daemon", "install")
    assert "the UI is served there once the port is free" in r.stdout and (sandbox.launchd / "loaded").exists()
    configure(sandbox, free_port())
    sandbox.cl9("daemon", "install")
    [agent] = sandbox.launch_agents.iterdir()
    assert (sandbox.launchd / "loaded").read_text().strip() == str(agent)
    assert "launchd agent: installed" in sandbox.cl9("daemon", "status").stdout
    assert sandbox.cl9("daemon", "uninstall").stdout == "uninstalled\n"
    assert not agent.exists() and not (sandbox.launchd / "loaded").exists()


@pytest.mark.skipif(sys.platform == "darwin", reason="what other systems are told")
def test_install_elsewhere_names_daemon_run(sandbox):
    r = sandbox.cl9("daemon", "install", check=False)
    assert r.returncode == 1 and "cl9 daemon run" in r.stderr


def test_the_ui_stops_and_starts_an_agent(sandbox, tmux, daemons):
    """ADR 0033, with the daemon as a process and a made-up PIN: the stop waits for the turn, the start resumes. The agent the
    daemon starts does not get the PIN."""
    p = make(sandbox, "p")
    start(sandbox, p, FAKE_CLAUDE_DELAY="2")
    sid, uid = pid_record(p)["session"], tomllib.loads((p / "cl9.toml").read_text())["metadata"]["uuid"]
    d = daemons(env={"CL9D_PIN": "4071"})
    url = d.url()
    headers = {"X-CL9-Action": "1", "Origin": url.rstrip("/")}

    def post(path: str, body: dict | None = None):
        request = urllib.request.Request(url + path, json.dumps(body or {}).encode(), headers, method="POST")
        with urllib.request.urlopen(request, timeout=30) as r:
            return r.headers["set-cookie"]

    headers["Cookie"] = post("api/unlock", {"pin": "4071"}).split(";")[0]
    sandbox.cl9("send", "work", cwd=p)
    wait_for(lambda: pid_record(p).get("state") == "working")
    post(f"api/p/{uid}/agent/stop")
    assert d.get("api/projects")[0]["action"] == {"name": "stop", "waiting": True}
    wait_for(lambda: d.get("api/projects")[0]["action"] is None, timeout=30)
    assert d.get("api/projects")[0]["master"] == "stopped" and not tmux.panes()
    post(f"api/p/{uid}/agent/start")
    wait_for(lambda: d.get("api/projects")[0]["action"] is None, timeout=60)
    row = d.get("api/projects")[0]
    assert row["error"] is None and row["master"] == "idle" and pid_record(p)["session"] == sid
    assert "CL9D_PIN" not in tmux.run("show-environment", "-g").stdout
    assert "4071" not in d.log.read_text()
