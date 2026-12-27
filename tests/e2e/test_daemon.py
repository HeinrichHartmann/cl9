"""`cl9 daemon run` as a real process, with the private tmux server, the fake Claude and the fake launchctl.

No test waits for a time of day: each entry was due a moment ago, and the state says it was last looked at before that.
CL9_DAEMON_ROUND makes the rounds short."""

import json
import re
import signal
import socket
import subprocess
import sys
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest
from conftest import DEV_CL9
from test_send import pid_record, show, start
from test_start import make, wait_for

mac = pytest.mark.skipif(sys.platform != "darwin", reason="launchd is macOS's")


def free_port() -> str:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return str(s.getsockname()[1])


class Daemon:
    def __init__(self, sandbox, *args, command=("daemon", "run"), log="daemon.out"):
        self.log = sandbox.root / log
        with self.log.open("w") as out:
            self.proc = subprocess.Popen([str(DEV_CL9), *command, "--port", "0", *args], stdout=out, stderr=subprocess.STDOUT,
                                         env={**sandbox.env, "CL9_DAEMON_ROUND": "0.2", "PYTHONUNBUFFERED": "1"})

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


def labelled(sandbox, name, running=True):
    p = make(sandbox, name)
    f = p / ".cl9/project.toml"
    f.write_text(f.read_text() + 'routine = "daily"\n')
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
    path = sandbox.cl9_home / "cron-state.json"
    state = json.loads(path.read_text()) if path.exists() else {"handled": {}, "waiting": [], "results": {}}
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


def test_busy_then_idle_not_running_and_restart(sandbox, tmux, daemons):
    a = labelled(sandbox, "a")
    b = labelled(sandbox, "b", running=False)
    record = a / ".cl9/master.pid"
    record.write_text(record.read_text().replace("state=started", "state=working"))
    msg = due_now(sandbox, "morning")
    d = daemons()
    wait_for(lambda: results(sandbox, "morning") == {"a": "waiting", "b": "not running"}, timeout=30)
    assert not (a / ".cl9/msgs").exists() and not (b / ".cl9/msgs").exists()
    record.write_text(record.read_text().replace("state=working", "state=idle"))
    wait_for(lambda: show(sandbox, a, msg)["replied"], timeout=30)
    assert d.stop() == 0

    wait_for(lambda: pid_record(a).get("state") == "idle", timeout=30)
    second = due_now(sandbox, "second")  # something to send shows that the new daemon has had its rounds
    daemons(log="again.out")
    wait_for(lambda: show(sandbox, a, second)["replied"], timeout=30)
    assert sorted(f.name for f in (a / ".cl9/msgs").glob("*.sent")) == sorted([f"{msg}.sent", f"{second}.sent"])
    assert show(sandbox, a, msg)["reply"] == "reply from a: done"  # once
    assert results(sandbox, "morning") == {"a": "sent", "b": "not running"}


def test_a_second_daemon_refuses(sandbox, daemons):
    first = daemons()
    first.url()
    r = sandbox.cl9("daemon", "run", "--port", "0", check=False)
    assert r.returncode == 1 and "a daemon already runs" in r.stderr
    assert first.get("api/project")["mode"] == "global"
    ui = daemons("--no-open", command=("global", "ui"), log="ui.out")  # the UI alone needs no lock
    assert ui.get("api/project")["mode"] == "global"
    assert first.stop() == 0
    again = daemons(log="again.out")  # the lock is free
    assert again.get("api/project")["mode"] == "global"
    assert again.stop() == 0
    r = sandbox.cl9("daemon", "run", "--port", ui.port(), check=False)
    assert r.returncode == 1 and "cannot serve on" in r.stderr


@mac
def test_install_twice_port_in_use_uninstall(sandbox, daemons):
    r = sandbox.cl9("daemon", "uninstall")
    assert r.stdout == "not installed\n"
    other = daemons("--no-open", command=("global", "ui"), log="ui.out")
    port = other.port()
    r = sandbox.cl9("daemon", "install", "--port", port, check=False)
    assert r.returncode == 1 and "is taken" in r.stderr and not sandbox.launch_agents.exists()
    first, second = free_port(), free_port()
    sandbox.cl9("daemon", "install", "--port", first)
    sandbox.cl9("daemon", "install", "--port", second)
    [agent] = sandbox.launch_agents.iterdir()
    assert f"--port {second}<" in agent.read_text() and (sandbox.launchd / "loaded").read_text().strip() == str(agent)
    assert "launchd agent: installed" in sandbox.cl9("daemon", "status").stdout
    assert sandbox.cl9("daemon", "uninstall").stdout == "uninstalled\n"
    assert not agent.exists() and not (sandbox.launchd / "loaded").exists()


@pytest.mark.skipif(sys.platform == "darwin", reason="what other systems are told")
def test_install_elsewhere_names_daemon_run(sandbox):
    r = sandbox.cl9("daemon", "install", check=False)
    assert r.returncode == 1 and "cl9 daemon run" in r.stderr
