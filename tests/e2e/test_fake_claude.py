import subprocess
import time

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
