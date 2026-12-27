import subprocess
import time

import pytest
from conftest import FAKE_CLAUDE


def start(*args, cwd=None, env=None):
    return subprocess.Popen([str(FAKE_CLAUDE), *args], cwd=cwd, env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)


def stop(p):
    """End the fake the deterministic way: EOF on stdin ends its read loop and runs SessionEnd.
    SIGTERM is racy in sh: a signal landing between the shell's pending-trap check and the blocking
    read(2) is not interrupted, so the fake can sit in read forever."""
    p.stdin.close()
    p.stdout.close()
    return p.wait(timeout=5)


def test_starts_fast_and_banner_shows_the_resumed_id(sandbox):
    t = time.monotonic()
    p = start("--resume", "abc", env=sandbox.env)
    banner = p.stdout.readline()
    assert time.monotonic() - t < 1
    assert "fake-claude" in banner and "session abc" in banner
    assert stop(p) == 0


def test_new_session_id_when_not_resumed(sandbox):
    p = start(env=sandbox.env)
    banner = p.stdout.readline()
    stop(p)
    assert banner.startswith("fake-claude session fake-")


def hooked_project(sandbox, events=("SessionStart", "UserPromptSubmit", "Stop", "Notification", "SessionEnd")):
    """A project folder whose settings.local.json registers a stub hook that records what it receives."""
    import json
    proj = sandbox.root / "hooked"
    (proj / ".claude").mkdir(parents=True)
    log = proj / "events.log"
    stub = proj / "stub-hook"
    stub.write_text(f"#!/bin/sh\ncat >> {log}\necho >> {log}\n")
    stub.chmod(0o755)
    hooks = {e: [{"hooks": [{"type": "command", "command": str(stub)}]}] for e in events}
    (proj / ".claude/settings.local.json").write_text(json.dumps({"hooks": hooks}, indent=2))
    return proj, log


def seen(log):
    import json
    if not log.exists():
        return []
    return [json.loads(x) for x in log.read_text().splitlines() if x.strip()]


def wait_for(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_hook_events_in_order(sandbox):
    proj, log = hooked_project(sandbox)
    p = start("--resume", "abc", cwd=proj, env=sandbox.env)
    p.stdout.readline()
    p.stdin.write("hello\n")
    p.stdin.flush()
    assert wait_for(lambda: len(seen(log)) >= 3)
    stop(p)
    events = seen(log)
    assert [e["hook_event_name"] for e in events] == ["SessionStart", "UserPromptSubmit", "Stop", "SessionEnd"]
    assert {e["session_id"] for e in events} == {"abc"} and {e["cwd"] for e in events} == {str(proj)}


def test_no_hooks_is_silent(sandbox):
    p = start(cwd=sandbox.root, env=sandbox.env)
    p.stdout.readline()
    p.stdin.write("hello\n")
    p.stdin.close()
    assert p.wait(timeout=2) == 0


def test_message_triggers_the_reply_command(sandbox):
    proj, log = hooked_project(sandbox)
    calls = sandbox.root / "calls.log"
    stub = sandbox.root / "cl9-stub"
    stub.write_text(f'#!/bin/sh\necho "args: $*" >> {calls}\ncat >> {calls}\n')
    stub.chmod(0o755)
    p = start(cwd=proj, env={**sandbox.env, "CL9_BIN": str(stub)})
    p.stdout.readline()
    p.stdin.write("Please brief me. When done, reply with `cl9 msg reply m1`.\n")
    p.stdin.flush()
    assert wait_for(lambda: [e["hook_event_name"] for e in seen(log)][-1:] == ["Stop"])
    stop(p)
    assert calls.read_text() == "args: msg reply m1\nreply from hooked: done\n"


def names(log):
    return [e["hook_event_name"] for e in seen(log)]


def send(p, text):
    p.stdin.write(text + "\n")
    p.stdin.flush()


def test_trust_prompt_blocks_input_until_answered(sandbox):
    proj, log = hooked_project(sandbox)
    p = start(cwd=proj, env={**sandbox.env, "FAKE_CLAUDE_TRUST": "1"})
    p.stdout.readline()
    assert "trust" in p.stdout.readline()
    assert wait_for(lambda: names(log) == ["Notification"])
    send(p, "hello")  # ignored
    time.sleep(0.2)
    assert names(log) == ["Notification"]
    send(p, "y")
    assert wait_for(lambda: names(log) == ["Notification", "SessionStart"])
    send(p, "hello")
    assert wait_for(lambda: names(log)[-2:] == ["UserPromptSubmit", "Stop"])
    stop(p)


def test_permission_block_holds_stop_until_released(sandbox):
    proj, log = hooked_project(sandbox)
    p = start(cwd=proj, env={**sandbox.env, "FAKE_CLAUDE_BLOCK": "1"})
    p.stdout.readline()
    send(p, "hello")
    assert wait_for(lambda: names(log) == ["SessionStart", "UserPromptSubmit", "Notification"])
    time.sleep(0.2)
    assert "Stop" not in names(log)
    send(p, "y")
    assert wait_for(lambda: names(log)[-1] == "Stop")
    stop(p)


def test_slow_turn(sandbox):
    proj, log = hooked_project(sandbox)
    p = start(cwd=proj, env={**sandbox.env, "FAKE_CLAUDE_DELAY": "0.4"})
    p.stdout.readline()
    send(p, "hello")
    assert wait_for(lambda: "UserPromptSubmit" in names(log))
    time.sleep(0.15)
    assert "Stop" not in names(log)
    assert wait_for(lambda: names(log)[-1] == "Stop")
    stop(p)


def master_state(sandbox, proj):
    import json
    return json.loads(sandbox.cl9("info", "--json", cwd=proj).stdout)["master"]


def test_status_hook_end_to_end(sandbox):
    import json
    proj = sandbox.projects / "hooked"
    proj.mkdir(parents=True)
    sandbox.git(proj, "init", "-q", "-b", "main")
    sandbox.cl9("init", proj, "-t", "development", "--tasks", "none", "--session", "S1")
    settings = proj / ".claude/settings.local.json"
    data = json.loads(settings.read_text())
    data["permissions"] = {"allow": ["Bash(ls)"]}
    settings.write_text(json.dumps(data, indent=2))
    sandbox.git(proj, "add", "-A")
    sandbox.git(proj, "commit", "-q", "-m", "init")
    assert sandbox.git(proj, "status", "--porcelain").stdout == ""  # hook files are ignored

    p = start("--resume", "S1", cwd=proj, env={**sandbox.env, "FAKE_CLAUDE_BLOCK": "1", "FAKE_CLAUDE_IDLE_PROMPT": "1"})
    p.stdout.readline()
    assert wait_for(lambda: master_state(sandbox, proj)["state"] == "started")
    send(p, "hello")
    assert wait_for(lambda: master_state(sandbox, proj)["state"] == "blocked")
    send(p, "y")
    assert wait_for(lambda: master_state(sandbox, proj)["state"] == "idle")
    m = master_state(sandbox, proj)
    assert m["session"] == "S1" and m["since"]
    assert m["pid"] == p.pid and m["terminal"] == "-"
    assert (proj / ".cl9/master.pid").read_text().startswith("session=S1\n")
    assert not (proj / ".cl9/sessions").exists()
    stop(p)
    assert wait_for(lambda: master_state(sandbox, proj)["state"] == "stopped")  # ended: the pid is gone
    assert json.loads(settings.read_text())["permissions"] == {"allow": ["Bash(ls)"]}


def test_moved_project_is_reregistered_once(sandbox):
    import json
    proj = sandbox.project("before")
    new = sandbox.projects / "after path"  # a space: the quoted command must still run
    proj.rename(new)
    sandbox.cl9("doctor", new, "--fix")
    hooks = json.loads((new / ".claude/settings.local.json").read_text())["hooks"]
    for ev in ("SessionStart", "UserPromptSubmit", "Stop", "StopFailure", "Interrupt", "Notification", "SessionEnd"):
        assert [e["hooks"][0]["command"] for e in hooks[ev]] == [f'sh "{new.resolve()}/.cl9/hooks/status.sh"']
    toml = new / ".cl9/project.toml"
    toml.write_text(toml.read_text().replace('session = ""', 'session = "S2"'))
    p = start("--resume", "S2", cwd=new, env=sandbox.env)
    p.stdout.readline()
    send(p, "hi")
    assert wait_for(lambda: "state=idle" in (new / ".cl9/master.pid").read_text()
                    if (new / ".cl9/master.pid").exists() else False)
    stop(p)


@pytest.mark.parametrize("end", ["StopFailure", "Interrupt"])
def test_a_turn_that_breaks_off_ends_idle_and_a_compaction_changes_nothing(sandbox, end):
    """With cl9's own hook: what the fake can send."""
    p = sandbox.project("p")
    f = p / ".cl9/project.toml"
    f.write_text(f.read_text().replace('session = ""', 'session = "I1"').replace("resume = []", 'resume = ["claude", "--resume", "I1"]'))
    record = p / ".cl9/master.pid"
    proc = subprocess.Popen([sandbox.env["CL9_CLAUDE"], "--resume", "I1"], cwd=p, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, env={**sandbox.env, "FAKE_CLAUDE_END": end, "FAKE_CLAUDE_COMPACT": "1",
                                            "FAKE_CLAUDE_BLOCK": "1"})
    try:
        def state(want):
            return wait_for(lambda: record.exists() and f"state={want}\n" in record.read_text(), timeout=30)

        state("started")
        proc.stdin.write("go\n")
        proc.stdin.flush()
        state("blocked")
        proc.stdin.write("y\n")
        proc.stdin.flush()
        state("idle")  # not `started`: the compaction after the answer said nothing
    finally:
        proc.stdin.close()
        proc.wait(timeout=30)
