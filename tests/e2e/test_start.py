"""`cl9 start` on the harness's private tmux server (CL9_TMUX) with the fake Claude; herdr hits the failing stub."""

import json
import re
import subprocess
import time
import tomllib
from pathlib import Path

import pytest

from cl9 import procinfo

pytestmark = pytest.mark.slow


def make(sandbox, name, manager="tmux", status="active"):
    p = sandbox.project(name)
    f = p / "cl9.toml"
    text = f.read_text().replace('manager = "herdr"', f'manager = "{manager}"')
    f.write_text(text.replace("[metadata.labels]\n", f'[metadata.labels]\nstatus = "{status}"\n') if status else text)
    return p


def terminal(project):
    """What cl9 calls the project's terminal."""
    uuid = tomllib.loads((project / "cl9.toml").read_text())["metadata"]["uuid"]
    return f"{project.name}-{uuid[:4]}"


def sessions(tmux):
    return sorted(tmux.run("list-sessions", "-F", "#{session_name}", check=False).stdout.split())


def wait_for(fn, timeout=5.0):
    end = time.monotonic() + timeout
    while not (v := fn()):
        assert time.monotonic() < end, "timed out"
        time.sleep(0.02)
    return v


def test_reboot_restore_via_broadcast(sandbox, tmux):
    a = make(sandbox, "a")
    make(sandbox, "b", status="inactive")
    c = make(sandbox, "c")
    both = sorted([terminal(a), terminal(c)])
    r = sandbox.cl9("broadcast", "-l", "status=active", "--yes", "agent", "start")
    assert "3 projects" not in r.stdout
    assert sessions(tmux) == both
    wait_for(lambda: all((sandbox.projects / n / ".cl9/master.pid").exists() for n in "ac"))
    r = sandbox.cl9("broadcast", "-l", "status=active", "--yes", "agent", "start")
    assert r.stdout.count("already running") == 2
    assert sessions(tmux) == both
    pids = [read_pid_file(sandbox.projects / n)["pid"] for n in "ac"]
    tmux.kill()  # reboot
    assert sessions(tmux) == []
    wait_for(lambda: not any(procinfo.started_of(int(pid)) for pid in pids))  # they take a moment to die
    sandbox.cl9("broadcast", "-l", "status=active", "--yes", "agent", "start")
    assert sessions(tmux) == both


def test_running_check_is_exact_not_prefix(sandbox, tmux):
    """`p-1234` is not open just because `p-12345` is (tmux targets match by prefix without `=`)."""
    p = make(sandbox, "p")
    tmux.start(f"{terminal(p)}5", "sleep 60")
    assert "started in tmux" in sandbox.cl9("agent", "start", cwd=p).stdout
    assert sessions(tmux) == [terminal(p), f"{terminal(p)}5"]


@pytest.mark.parametrize("old", ["cl9-7", "earlier-name"])
def test_an_open_terminal_under_another_name_is_not_missed(sandbox, tmux, old):
    """A terminal from before standard 5, or from before the project was renamed, still belongs to the project."""
    p, other = make(sandbox, "p"), make(sandbox, "other")
    old = old if old.startswith("cl9-") else f"{old}-{terminal(p)[-4:]}"
    tmux.run("new-session", "-d", "-s", old, "-c", str(p), "sleep 60")
    tmux.run("new-session", "-d", "-s", "cl9-3", "-c", str(sandbox.root), "sleep 60")  # not in this project's folder
    r = sandbox.cl9("agent", "start", cwd=p, check=False)
    assert r.returncode == 1 and f"{old} is still open" in r.stderr
    assert "started in tmux" in sandbox.cl9("agent", "start", cwd=other).stdout


def read_pid_file(p):
    f = p / ".cl9/master.pid"
    return dict(ln.split("=", 1) for ln in f.read_text().splitlines()) if f.exists() else {}


def test_fresh_start_records_the_session_once(sandbox, tmux):
    p = make(sandbox, "p")
    before = (p / "cl9.toml").read_bytes()
    (p / ".cl9/master.pid").write_text("session=gone\npid=999999\nstarted=x\nterminal=-\nstate=idle\nsince=x\n")  # leftover
    assert json.loads((p / ".cl9/state.json").read_text()) == {"agent": {"session": ""}}
    tmux.start(terminal(p), "sleep 60")  # the session name is taken: the launch fails
    r = sandbox.cl9("agent", "start", cwd=p, check=False)
    assert r.returncode == 1 and f"{terminal(p)} is still open" in r.stderr
    assert not (p / ".cl9/master.pid").exists()  # the stale record was dropped before the launch
    assert (p / "cl9.toml").read_bytes() == before  # a failed launch leaves the manifest untouched
    tmux.run("kill-session", "-t", terminal(p))
    sandbox.cl9("agent", "start", cwd=p, env={"HC_TERMINAL_ID": "outer-terminal"})  # launched from a Herdr terminal
    toml = (p / "cl9.toml").read_text()
    assert toml == before.decode()  # a start writes no configuration
    sid = json.loads((p / ".cl9/state.json").read_text())["agent"]["session"]
    assert 'provider = "claude"' in toml
    rec = wait_for(lambda: read_pid_file(p))
    assert rec["session"] == sid and rec["terminal"].startswith("tmux:%")
    assert json.loads(sandbox.cl9("info", "--json", cwd=p).stdout)["master"]["session"] == sid
    assert not (p / ".cl9/sessions").exists()
    (p / ".cl9/sessions").mkdir()  # left over from the old layout: doctor --fix drops it
    (p / ".cl9/sessions/S.status").write_text("idle Stop 2026-12-24T10:00:00Z 1\n")
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert not (p / ".cl9/sessions").exists()
    r = sandbox.cl9("agent", "start", cwd=p)  # running: nothing starts, the terminal is named
    assert "already running" in r.stdout and rec["terminal"] in r.stdout
    assert (p / "cl9.toml").read_text() == toml and len(tmux.panes()) == 1


def running(p):
    sid = json.loads((p / ".cl9/state.json").read_text())["agent"]["session"]
    found = subprocess.run(["pgrep", "-f", sid], capture_output=True, text=True, check=False).stdout.split() if sid else []
    out = [procinfo.args_of(int(pid)) for pid in found]  # not `ps`: setuid on macOS, a sandbox does not run it
    return [ln for ln in out if "fake-claude" in ln and not ln.startswith("tmux")]


def test_stop_and_restart_keep_the_conversation_and_the_flags(sandbox, tmux):
    p = make(sandbox, "p")
    f = p / "cl9.toml"
    f.write_text(f.read_text().replace('# args = ["--model", "opus"]', 'args = ["--model", "sonnet"]'))
    sandbox.cl9("agent", "start", cwd=p)
    line = running(p)[0]
    assert "--session-id" in line and line.endswith("--model sonnet")
    sid = read_pid_file(p)["session"]
    sandbox.cl9("send", "hello", cwd=p)  # the first turn: now there is a conversation to resume
    wait_for(lambda: transcript(sandbox, p, sid).exists() and read_pid_file(p)["state"] == "idle")
    assert "up to date" in sandbox.cl9("agent", "restart", "--outdated", cwd=p).stdout
    assert "outdated" not in sandbox.cl9("list").stdout
    f.write_text(f.read_text().replace('["--model", "sonnet"]', '["--dangerously-skip-permissions"]'))
    assert "idle, outdated" in sandbox.cl9("list").stdout
    old = read_pid_file(p)["pid"]
    sandbox.cl9("agent", "restart", "--outdated", cwd=p)
    line = running(p)[0]
    assert f"--resume {sid}" in line and line.endswith("--dangerously-skip-permissions") and read_pid_file(p)["pid"] != old
    assert "stopped" in sandbox.cl9("agent", "stop", cwd=p).stdout and not running(p) and not tmux.panes()
    assert "not running" in sandbox.cl9("agent", "stop", cwd=p).stdout and "not running" in sandbox.cl9("agent", "restart", cwd=p).stdout


def transcript(sandbox, project, sid):
    folder = re.sub(r"[^A-Za-z0-9]", "-", str(project))
    return Path(sandbox.env["CLAUDE_CONFIG_DIR"]) / "projects" / folder / f"{sid}.jsonl"


@pytest.mark.parametrize("how", ["start", "restart"])
def test_a_session_without_a_turn_is_not_resumed(sandbox, tmux, how):
    p = make(sandbox, "p")
    sandbox.cl9("agent", "start", cwd=p)
    old = read_pid_file(p)["session"]
    if how == "start":
        sandbox.cl9("agent", "stop", cwd=p)
    r = sandbox.cl9("agent", how, cwd=p)
    new = read_pid_file(p)["session"]
    assert f"session {old} has no conversation yet: starting a new one" in r.stdout
    assert new != old and json.loads((p / ".cl9/state.json").read_text())["agent"]["session"] == new
    sandbox.cl9("send", "hello", cwd=p)
    wait_for(lambda: transcript(sandbox, p, new).exists() and read_pid_file(p)["state"] == "idle")
    r = sandbox.cl9("agent", "restart", cwd=p)
    assert "no conversation" not in r.stdout and read_pid_file(p)["session"] == new


def test_a_blocked_agent_is_restarted_only_with_force(sandbox, tmux):
    p = make(sandbox, "p")
    sandbox.cl9("agent", "start", cwd=p, env={"FAKE_CLAUDE_BLOCK": "1"})
    sandbox.cl9("send", "work", cwd=p)
    wait_for(lambda: read_pid_file(p).get("state") == "blocked")
    old = read_pid_file(p)["pid"]
    r = sandbox.cl9("agent", "restart", cwd=p, check=False)
    assert r.returncode == 1 and "the agent is blocked" in r.stderr and read_pid_file(p)["pid"] == old
    r = sandbox.cl9("agent", "restart", "--wait", "1", cwd=p, check=False)  # a question is not the end of the turn
    assert r.returncode == 1 and "still blocked after 1 s, nothing restarted" in r.stderr and read_pid_file(p)["pid"] == old
    r = sandbox.cl9("agent", "restart", "--wait", "--force", cwd=p, check=False)
    assert r.returncode == 2 and "exclude each other" in r.stderr
    sandbox.cl9("agent", "restart", "--force", cwd=p)
    assert read_pid_file(p)["pid"] != old


def test_restart_waits_for_the_turn_to_end(sandbox, tmux):
    p = make(sandbox, "p")
    sandbox.cl9("agent", "start", cwd=p, env={"FAKE_CLAUDE_DELAY": "3"})
    sandbox.cl9("send", "work", cwd=p)
    wait_for(lambda: read_pid_file(p).get("state") == "working")
    old, began = read_pid_file(p)["pid"], time.monotonic()
    r = sandbox.cl9("agent", "restart", "--wait", cwd=p)
    assert time.monotonic() - began > 1 and "started in tmux" in r.stdout and read_pid_file(p)["pid"] != old


def test_a_working_agent_is_left_alone(sandbox, tmux):
    p = make(sandbox, "p")
    sandbox.cl9("agent", "start", cwd=p, env={"FAKE_CLAUDE_DELAY": "30"})
    sandbox.cl9("send", "work", cwd=p)
    wait_for(lambda: read_pid_file(p).get("state") == "working")
    for what in ("stop", "restart"):
        r = sandbox.cl9("agent", what, cwd=p, check=False)
        assert r.returncode == 1 and "the agent is working" in r.stderr and running(p)
    old = read_pid_file(p)["pid"]
    sandbox.cl9("agent", "restart", "--force", cwd=p)
    assert read_pid_file(p)["pid"] != old and running(p)
    sandbox.cl9("agent", "stop", cwd=p)
    assert not running(p)


def test_an_agent_that_does_not_come_up_is_a_failure(sandbox, tmux):
    p = make(sandbox, "p")
    r = sandbox.cl9("agent", "start", cwd=p, check=False, env={"CL9_CLAUDE": "/usr/bin/false", "CL9_AGENT_WAIT": "1"})
    assert r.returncode == 1 and "did not report within 1 s" in r.stderr


@pytest.mark.parametrize("status", ["", "inactive"])
def test_start_sets_the_project_active(sandbox, tmux, status):
    p = make(sandbox, "p", status=status)
    r = sandbox.cl9("agent", "start", cwd=p)
    assert "p: status=active" in r.stdout and running(p)
    assert tomllib.loads((p / "cl9.toml").read_text())["metadata"]["labels"]["status"] == "active"
    sandbox.cl9("deactivate", cwd=p)
    sandbox.cl9("agent", "start", cwd=p)  # it runs already
    assert tomllib.loads((p / "cl9.toml").read_text())["metadata"]["labels"]["status"] == "active"


def test_trust_prompt_left_alone(sandbox, tmux):
    p = make(sandbox, "p")
    r = sandbox.cl9("agent", "start", cwd=p, check=False, env={"FAKE_CLAUDE_TRUST": "1", "CL9_AGENT_WAIT": "1"})
    assert r.returncode == 1 and "came up and asks something" in r.stderr
    pane = wait_for(lambda: (tmux.panes() or [{}])[0].get("id"))
    tmux.wait_for_text(pane, "do you trust the files")
    time.sleep(0.3)
    assert "do you trust" in tmux.capture(pane)
    assert read_pid_file(p).get("state") != "idle"


def test_no_manager_fails_and_herdr_hits_the_stub(sandbox, tmux):
    n = make(sandbox, "n", manager="none")
    r = sandbox.cl9("agent", "start", cwd=n, check=False)
    assert r.returncode == 1 and "no screen manager configured" in r.stderr
    b = make(sandbox, "b", manager="bogus")
    r = sandbox.cl9("agent", "start", cwd=b, check=False)
    assert r.returncode == 1 and "no screen manager configured" in r.stderr
    h = make(sandbox, "h", manager="herdr")
    r = sandbox.cl9("agent", "start", cwd=h, check=False)
    assert r.returncode == 1 and "fake-hc" in r.stderr
    assert sessions(tmux) == []


def test_a_project_that_differs_from_the_node_needs_a_yes(sandbox, tmux):
    """ADR 0031 §2, without a terminal: --yes answers, also the one of broadcast; the answer is kept."""
    a, b = make(sandbox, "a"), make(sandbox, "b")
    for p in (a, b):
        f = p / "cl9.toml"
        f.write_text(f.read_text() + '\n[spec.isolation]\nprovider = "none"\n')
    sandbox.cl9_home.mkdir(exist_ok=True)
    (sandbox.cl9_home / "node.toml").write_text('[isolation]\ndefault = "nono"\n')
    r = sandbox.cl9("agent", "start", cwd=a, check=False)
    assert r.returncode == 1 and "a runs with none, this node's default is nono" in r.stderr and "--yes" in r.stderr
    assert sessions(tmux) == []
    assert "started in tmux" in sandbox.cl9("agent", "start", "--yes", cwd=a).stdout
    sandbox.cl9("agent", "stop", "--force", cwd=a)
    assert "started in tmux" in sandbox.cl9("agent", "start", cwd=a).stdout  # kept
    sandbox.cl9("broadcast", "--yes", "agent", "start")
    assert sessions(tmux) == sorted([terminal(a), terminal(b)])
    (sandbox.cl9_home / "node.toml").write_text('[isolation]\ndefault = "unix-user"\n')
    r = sandbox.cl9("agent", "restart", "--force", cwd=a, check=False)
    assert r.returncode == 1 and "default is unix-user" in r.stderr and len(sessions(tmux)) == 2  # still running
    sandbox.cl9("agent", "restart", "--force", "--yes", cwd=a)


def test_inside_nono_an_unreadable_node_file_is_no_error(sandbox):
    p = sandbox.project("p")
    sandbox.cl9_home.mkdir(exist_ok=True)
    node = sandbox.cl9_home / "node.toml"
    node.write_text('[isolation]\ndefault = "none"\n')
    node.chmod(0)
    try:
        outside = sandbox.cl9("doctor", p, check=False)
        assert outside.returncode == 1 and "node.toml" in outside.stdout
        inside = sandbox.cl9("doctor", p, check=False, env={"NONO_CAP_FILE": "/x/caps"})
        assert "node.toml" not in inside.stdout + inside.stderr
    finally:
        node.chmod(0o600)


def test_without_the_hook_nothing_is_started(sandbox, tmux):
    """A clone has no `.claude/settings.local.json`: its agent would run and never report."""
    p = make(sandbox, "a")
    settings = p / ".claude/settings.local.json"
    settings.unlink()
    r = sandbox.cl9("agent", "start", cwd=p, check=False)
    assert r.returncode == 1 and "not registered" in r.stderr and "cl9 doctor --fix" in r.stderr, r.stdout + r.stderr
    assert not sessions(tmux)
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    (p / ".cl9/hooks/status.sh").write_text((p / ".cl9/hooks/status.sh").read_text() + "# older\n")  # outdated is no reason
    sandbox.cl9("agent", "start", cwd=p)
    assert sessions(tmux)


def test_stop_waits_for_the_turn_to_end(sandbox, tmux):
    p = make(sandbox, "p")
    sandbox.cl9("agent", "start", cwd=p, env={"FAKE_CLAUDE_DELAY": "3"})
    [session] = sessions(tmux)
    tmux.run("new-window", "-d", "-t", session, "-n", "mine", "sleep 60")  # the owner's own, next to the agent
    sandbox.cl9("send", "work", cwd=p)
    wait_for(lambda: read_pid_file(p).get("state") == "working")
    r = sandbox.cl9("agent", "stop", "--wait", "0.2", cwd=p, check=False)
    assert r.returncode == 1 and "still working after 0.2 s, nothing stopped" in r.stderr and running(p)
    r = sandbox.cl9("agent", "stop", "--wait", "--force", cwd=p, check=False)
    assert r.returncode == 2 and "exclude each other" in r.stderr
    began = time.monotonic()
    assert "stopped" in sandbox.cl9("agent", "stop", "--wait", cwd=p).stdout
    assert time.monotonic() - began > 1 and not running(p)
    assert tmux.run("list-windows", "-t", session, "-F", "#{window_name}").stdout.split() == ["mine"]
