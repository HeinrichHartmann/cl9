"""`cl9 start` on the harness's private tmux server (CL9_TMUX) with the fake Claude; herdr hits the failing stub."""

import json
import re
import time


def make(sandbox, name, manager="tmux", status="active"):
    p = sandbox.project(name)
    f = p / ".cl9/project.toml"
    text = f.read_text().replace('manager = "herdr"', f'manager = "{manager}"')
    f.write_text(text + (f'\n[labels]\nstatus = "{status}"\n' if status else ""))
    return p


def sessions(tmux):
    return sorted(tmux.run("list-sessions", "-F", "#{session_name}", check=False).stdout.split())


def wait_for(fn, timeout=5.0):
    end = time.monotonic() + timeout
    while not (v := fn()):
        assert time.monotonic() < end, "timed out"
        time.sleep(0.02)
    return v


def test_reboot_restore_via_broadcast(sandbox, tmux):
    make(sandbox, "a")
    make(sandbox, "b", status="inactive")
    make(sandbox, "c")
    r = sandbox.cl9("broadcast", "--yes", "start")
    assert "not active" in r.stdout
    assert sessions(tmux) == ["cl9-1", "cl9-3"]
    wait_for(lambda: all((sandbox.projects / n / ".cl9/master.pid").exists() for n in "ac"))
    r = sandbox.cl9("broadcast", "--yes", "start")
    assert r.stdout.count("already running") == 2
    assert sessions(tmux) == ["cl9-1", "cl9-3"]
    pids = [read_pid_file(sandbox.projects / n)["pid"] for n in "ac"]
    tmux.kill()  # reboot
    assert sessions(tmux) == []
    wait_for(lambda: not any(sandbox.run(["ps", "-p", pid], check=False).returncode == 0 for pid in pids))  # they take a moment to die
    sandbox.cl9("broadcast", "--yes", "start")
    assert sessions(tmux) == ["cl9-1", "cl9-3"]


def test_running_check_is_exact_not_prefix(sandbox, tmux):
    """cl9-1 is not running just because cl9-10 is (tmux targets match by prefix without `=`)."""
    p = make(sandbox, "p")
    tmux.start("cl9-10", "sleep 60")
    assert "started in tmux" in sandbox.cl9("start", cwd=p).stdout
    assert sessions(tmux) == ["cl9-1", "cl9-10"]


def read_pid_file(p):
    f = p / ".cl9/master.pid"
    return dict(ln.split("=", 1) for ln in f.read_text().splitlines()) if f.exists() else {}


def test_fresh_start_records_the_session_once(sandbox, tmux):
    p = make(sandbox, "p")
    before = (p / ".cl9/project.toml").read_bytes()
    (p / ".cl9/master.pid").write_text("session=gone\npid=999999\nstarted=x\nterminal=-\nstate=idle\nsince=x\n")  # leftover
    assert b'session = ""' in before
    tmux.start("cl9-1", "sleep 60")  # the session name is taken: the launch fails
    r = sandbox.cl9("start", cwd=p, check=False)
    assert r.returncode == 1 and "cl9-1 is still open" in r.stderr
    assert not (p / ".cl9/master.pid").exists()  # the stale record was dropped before the launch
    assert (p / ".cl9/project.toml").read_bytes() == before  # a failed launch leaves the manifest untouched
    tmux.run("kill-session", "-t", "cl9-1")
    sandbox.cl9("start", cwd=p, env={"HC_TERMINAL_ID": "outer-terminal"})  # launched from a Herdr terminal
    toml = (p / ".cl9/project.toml").read_text()
    sid = re.search(r'^session = "([0-9a-f-]{36})"', toml, re.MULTILINE).group(1)
    assert "resume = " not in toml and 'profile = "claude"' in toml
    rec = wait_for(lambda: read_pid_file(p))
    assert rec["session"] == sid and rec["terminal"].startswith("tmux:%")
    assert json.loads(sandbox.cl9("info", "--json", cwd=p).stdout)["master"]["session"] == sid
    assert not (p / ".cl9/sessions").exists()
    (p / ".cl9/sessions").mkdir()  # left over from the old layout: doctor --fix drops it
    (p / ".cl9/sessions/S.status").write_text("idle Stop 2026-12-24T10:00:00Z 1\n")
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert not (p / ".cl9/sessions").exists()
    r = sandbox.cl9("start", cwd=p)  # running: nothing starts, the terminal is named
    assert "already running" in r.stdout and rec["terminal"] in r.stdout
    assert (p / ".cl9/project.toml").read_text() == toml and len(tmux.panes()) == 1


def test_the_profile_counts_on_the_first_start_and_on_resume(sandbox, tmux):
    p = make(sandbox, "p")
    f = p / ".cl9/project.toml"
    args = lambda: [ln for ln in sandbox.run(["ps", "-Aww", "-o", "args="]).stdout.splitlines()
                    if (m := re.search(r'^session = "(.+)"', f.read_text(), re.MULTILINE)) and m.group(1) in ln and "fake-claude" in ln]
    f.write_text(f.read_text().replace('profile = "claude"', 'profile = "gone"'))
    before = f.read_bytes()
    r = sandbox.cl9("start", cwd=p, check=False)
    assert r.returncode == 1 and "unknown harness profile 'gone'" in r.stderr
    assert f.read_bytes() == before and not sessions(tmux)
    assert json.loads(sandbox.cl9("info", "--json", cwd=p).stdout)["profile"] is None
    f.write_text(f.read_text().replace('profile = "gone"', 'profile = "claude-yolo"'))
    sandbox.cl9("start", cwd=p)
    line = wait_for(args)[0]
    assert "--session-id" in line and line.endswith("--dangerously-skip-permissions")
    wait_for(lambda: read_pid_file(p))
    tmux.kill()
    wait_for(lambda: not args())
    info = json.loads(sandbox.cl9("info", "--json", cwd=p).stdout)
    assert info["profile"] == {"name": "claude-yolo", "from": "cl9"} and "--dangerously-skip-permissions" in info["screen"]["launch"]
    sandbox.cl9("start", cwd=p)
    line = wait_for(args)[0]
    assert "--resume" in line and line.endswith("--dangerously-skip-permissions")


def test_trust_prompt_left_alone(sandbox, tmux):
    p = make(sandbox, "p")
    sandbox.cl9("start", cwd=p, env={"FAKE_CLAUDE_TRUST": "1"})
    pane = wait_for(lambda: (tmux.panes() or [{}])[0].get("id"))
    tmux.wait_for_text(pane, "do you trust the files")
    time.sleep(0.3)
    assert "do you trust" in tmux.capture(pane)
    assert read_pid_file(p).get("state") != "idle"


def test_no_manager_fails_and_herdr_hits_the_stub(sandbox, tmux):
    n = make(sandbox, "n", manager="none")
    r = sandbox.cl9("start", cwd=n, check=False)
    assert r.returncode == 1 and "no screen manager configured" in r.stderr
    b = make(sandbox, "b", manager="bogus")
    r = sandbox.cl9("start", cwd=b, check=False)
    assert r.returncode == 1 and "no screen manager configured" in r.stderr
    h = make(sandbox, "h", manager="herdr")
    r = sandbox.cl9("start", cwd=h, check=False)
    assert r.returncode == 1 and "fake-hc" in r.stderr
    assert sessions(tmux) == []
