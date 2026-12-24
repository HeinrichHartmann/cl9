"""`cl9 send` / `cl9 msg` on the harness's private tmux server (CL9_TMUX) with the fake Claude; herdr hits the failing stub."""

import json

from test_start import make, wait_for


def start(sandbox, p, **env):
    sandbox.cl9("start", cwd=p, env=env)
    return wait_for(lambda: pid_record(p).get("session"))


def pid_record(p):
    f = p / ".cl9/master.pid"
    return dict(ln.split("=", 1) for ln in f.read_text().splitlines()) if f.exists() else {}


def show(sandbox, p, msg):
    return json.loads(sandbox.cl9("msg", "show", msg, "--json", cwd=p).stdout)


def test_round_trip_with_the_fake(sandbox, tmux):
    p = make(sandbox, "p")
    start(sandbox, p)
    msg = sandbox.cl9("send", "Brief me", cwd=p).stdout.strip()
    s = wait_for(lambda: show(sandbox, p, msg)["replied"] and show(sandbox, p, msg))
    assert s["sent"] and s["status"] == "done" and s["reply"] == "reply from p: done"
    assert "replied (done)" in sandbox.cl9("msg", "show", msg, cwd=p).stdout
    assert [r["msg"] for r in json.loads(sandbox.cl9("msg", "ls", "--json", cwd=p).stdout)] == [msg]


def test_two_line_text_gets_one_reply(sandbox, tmux):
    p = make(sandbox, "p")
    start(sandbox, p)
    msg = sandbox.cl9("send", "first line\nsecond line", cwd=p, env={"CL9_MSG_ID": "two-lines"}).stdout.strip()
    assert msg == "two-lines"
    wait_for(lambda: show(sandbox, p, msg)["replied"])
    assert sorted(f.name for f in (p / ".cl9/msgs").iterdir()) == ["two-lines.reply.md", "two-lines.sent"]


def test_guard_on_working_master(sandbox, tmux):
    p = make(sandbox, "p")
    start(sandbox, p, FAKE_CLAUDE_DELAY="0.6")
    first = sandbox.cl9("send", "slow one", cwd=p).stdout.strip()
    wait_for(lambda: pid_record(p).get("state") == "working")
    r = sandbox.cl9("send", "again", cwd=p, check=False, env={"CL9_MSG_ID": "refused"})
    assert r.returncode == 1 and "working" in r.stderr
    assert not (p / ".cl9/msgs/refused.sent").exists()
    forced = sandbox.cl9("send", "--force", "now", cwd=p, env={"CL9_MSG_ID": "forced"}).stdout.strip()
    assert forced == "forced" and (p / ".cl9/msgs/forced.sent").exists()
    wait_for(lambda: show(sandbox, p, first)["replied"], timeout=10)


def test_not_running_and_unknown_ids(sandbox, tmux):
    p = make(sandbox, "p")
    r = sandbox.cl9("send", "x", cwd=p, check=False)
    assert r.returncode == 1 and "master not running; `cl9 start`" in r.stderr
    assert sandbox.cl9("msg", "reply", "nope", cwd=p, check=False, input="x").returncode == 1
    assert sandbox.cl9("msg", "reply", "../x", cwd=p, check=False, input="x").returncode == 1
    assert not (p / ".cl9/msgs").exists()


def test_broadcast_send_shares_one_id(sandbox, tmux):
    a, b = make(sandbox, "a"), make(sandbox, "b")
    start(sandbox, a)
    start(sandbox, b)
    out = sandbox.cl9("broadcast", "--yes", "--keep-going", "send", "Brief me").stdout
    msg = next(ln for ln in out.splitlines() if ln.startswith("msg id: ")).removeprefix("msg id: ")
    assert (a / f".cl9/msgs/{msg}.sent").exists() and (b / f".cl9/msgs/{msg}.sent").exists()
    wait_for(lambda: show(sandbox, a, msg)["replied"] and show(sandbox, b, msg)["replied"])
    res = json.loads(sandbox.cl9("broadcast", "--json", "msg", "show", msg).stdout)
    assert [(e["name"], e["result"]["replied"], e["result"]["reply"]) for e in res] == [
        ("a", True, "reply from a: done"), ("b", True, "reply from b: done")]


def test_master_started_by_hand_is_found(sandbox, tmux):
    """A master cl9 did not start (any pane, here a private-tmux one) is found by start and send."""
    p = make(sandbox, "p")
    f = p / ".cl9/project.toml"
    f.write_text(f.read_text().replace('session = ""', 'session = "H1"').replace("resume = []", 'resume = ["claude", "--resume", "H1"]'))
    pane = tmux.start("by-hand", f"cd {p} && exec {sandbox.env['CL9_CLAUDE']} --resume H1")
    rec = wait_for(lambda: pid_record(p))
    assert rec["session"] == "H1" and rec["terminal"] == f"tmux:{pane}"
    r = sandbox.cl9("start", cwd=p)
    assert "already running" in r.stdout and f"tmux:{pane}" in r.stdout
    assert [x["id"] for x in tmux.panes()] == [pane]  # nothing was started
    msg = sandbox.cl9("send", "Brief me", cwd=p).stdout.strip()
    s = wait_for(lambda: show(sandbox, p, msg)["replied"] and show(sandbox, p, msg))
    assert s["reply"] == "reply from p: done"
    tmux.wait_for_text(pane, "reply with")


def test_duplicate_keeps_first_stale_is_taken_over_other_session_ignored(sandbox):
    import subprocess

    def fake(sid, p, **env):
        return subprocess.Popen([sandbox.env["CL9_CLAUDE"], "--resume", sid], cwd=p, env={**sandbox.env, **env},
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    p = make(sandbox, "p")
    f = p / ".cl9/project.toml"
    f.write_text(f.read_text().replace('session = ""', 'session = "D1"').replace("resume = []", 'resume = ["claude", "--resume", "D1"]'))
    procs = []
    try:
        other = fake("T1", p)  # another session in the project: writes nothing
        procs.append(other)
        assert other.stdout.readline().startswith("fake-claude session T1")
        import time
        time.sleep(0.3)
        assert not (p / ".cl9/master.pid").exists()
        first = fake("D1", p)
        procs.append(first)
        wait_for(lambda: pid_record(p).get("pid") == str(first.pid))
        second = fake("D1", p)
        procs.append(second)
        banner = second.stdout.readline()
        warning = second.stdout.readline()
        assert banner.startswith("fake-claude session D1")
        assert f"pid {first.pid}" in warning and "duplicate" in warning
        assert pid_record(p)["pid"] == str(first.pid)
        first.terminate()
        first.wait(timeout=5)
        (p / ".cl9/master.pid").write_text(f"session=D1\npid={first.pid}\nterminal=-\nstate=idle\nsince=x\n")  # stale
        third = fake("D1", p)
        procs.append(third)
        wait_for(lambda: pid_record(p).get("pid") == str(third.pid))
        assert pid_record(p)["state"] == "started"
    finally:
        for q in procs:
            q.terminate()
            q.wait(timeout=5)


def test_ended_or_reused_pid_is_not_running(sandbox, tmux):
    """A live pid does not make a master: state=ended (`/clear` left the session) or another start time.
    Also: a master outside a screen manager is running, but send refuses."""
    import subprocess
    p = make(sandbox, "p")
    f = p / ".cl9/project.toml"
    f.write_text(f.read_text().replace('session = ""', 'session = "E1"').replace("resume = []", 'resume = ["claude", "--resume", "E1"]'))
    proc = subprocess.Popen([sandbox.env["CL9_CLAUDE"], "--resume", "E1"], cwd=p, env=sandbox.env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        wait_for(lambda: pid_record(p).get("pid") == str(proc.pid))
        rec = pid_record(p)
        assert rec["terminal"] == "-"
        r = sandbox.cl9("send", "x", cwd=p, check=False)
        assert r.returncode == 1 and "master not in a screen manager" in r.stderr
        assert "already running" in sandbox.cl9("start", cwd=p).stdout
        pidf = p / ".cl9/master.pid"
        good = pidf.read_text()
        pidf.write_text(good.replace("state=started", "state=ended"))
        r = sandbox.cl9("send", "x", cwd=p, check=False)
        assert r.returncode == 1 and "master not running" in r.stderr
        pidf.write_text(good.replace(rec["started"], "Thu Jan  1 00:00:00 2000"))  # same program, other process
        r = sandbox.cl9("send", "x", cwd=p, check=False)
        assert r.returncode == 1 and "master not running" in r.stderr
        assert "started in tmux" in sandbox.cl9("start", cwd=p).stdout  # start may launch
        wait_for(lambda: len(tmux.panes()) == 1)
    finally:
        proc.terminate()
        proc.wait(timeout=5)
