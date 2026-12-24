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
    r = sandbox.cl9("broadcast", "--yes", "start")
    assert r.stdout.count("already running") == 2
    assert sessions(tmux) == ["cl9-1", "cl9-3"]
    tmux.kill()  # reboot
    assert sessions(tmux) == []
    sandbox.cl9("broadcast", "--yes", "start")
    assert sessions(tmux) == ["cl9-1", "cl9-3"]


def test_running_check_is_exact_not_prefix(sandbox, tmux):
    """cl9-1 is not running just because cl9-10 is (tmux targets match by prefix without `=`)."""
    p = make(sandbox, "p")
    tmux.start("cl9-10", "sleep 60")
    assert "started in tmux" in sandbox.cl9("start", cwd=p).stdout
    assert sessions(tmux) == ["cl9-1", "cl9-10"]


def test_session_id_recorded_and_synced(sandbox, tmux):
    p = make(sandbox, "p")
    sandbox.cl9("start", cwd=p)
    ptr = p / ".cl9/sessions/master"
    sid = wait_for(lambda: ptr.exists() and ptr.read_text().strip())
    assert sid.startswith("fake-")
    assert json.loads(sandbox.cl9("info", "--json", cwd=p).stdout)["master"]["session"] == sid
    assert 'session = ""' in (p / ".cl9/project.toml").read_text()
    assert re.search(r"warn\s+master", sandbox.cl9("doctor", cwd=p, check=False).stdout)
    sandbox.cl9("doctor", "--fix", "--yes", cwd=p, check=False)
    toml = (p / ".cl9/project.toml").read_text()
    assert f'session = "{sid}"' in toml and f'"--resume", "{sid}"' in toml
    assert not re.search(r"warn\s+master", sandbox.cl9("doctor", cwd=p, check=False).stdout)


def test_trust_prompt_left_alone(sandbox, tmux):
    p = make(sandbox, "p")
    sandbox.cl9("start", cwd=p, env={"FAKE_CLAUDE_TRUST": "1"})
    pane = wait_for(lambda: (tmux.panes() or [{}])[0].get("id"))
    tmux.wait_for_text(pane, "do you trust the files")
    time.sleep(0.3)
    assert "do you trust" in tmux.capture(pane)
    assert not any(f.read_text().startswith("idle") for f in (p / ".cl9/sessions").glob("*.status"))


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


def test_hook_pointer_first_wins(sandbox):
    p = make(sandbox, "p")
    hook = p / ".cl9/hooks/status.sh"
    ptr = p / ".cl9/sessions/master"
    sandbox.run(["sh", hook], input='{"session_id":"U","hook_event_name":"SessionStart"}')
    assert not ptr.exists()  # not a master session
    for sid in ("S", "T"):
        sandbox.run(["sh", hook], input=f'{{"session_id":"{sid}","hook_event_name":"SessionStart"}}',
                    env={"CL9_MASTER": "1"})
    assert ptr.read_text() == "S\n"
