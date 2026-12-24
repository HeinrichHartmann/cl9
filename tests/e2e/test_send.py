"""`cl9 send` / `cl9 msg` on the harness's private tmux server (CL9_TMUX) with the fake Claude; herdr hits the failing stub."""

import json

from test_start import make, wait_for


def start(sandbox, p, **env):
    sandbox.cl9("start", cwd=p, env=env)
    ptr = p / ".cl9/sessions/master"
    sid = wait_for(lambda: ptr.exists() and ptr.read_text().strip())
    wait_for(lambda: (p / f".cl9/sessions/{sid}.status").exists())
    return sid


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
    sid = start(sandbox, p, FAKE_CLAUDE_DELAY="2")
    first = sandbox.cl9("send", "slow one", cwd=p).stdout.strip()
    wait_for(lambda: (p / f".cl9/sessions/{sid}.status").read_text().startswith("working"))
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
