"""`cl9-gate` (ADR 0032) with the fake nono, which runs it as the profile says. Real mediation: test_nono_real.py."""

import json
import os
from pathlib import Path

import pytest
from conftest import DEV_CL9, FAKE_BD, FAKE_CLAUDE, FAKE_NONO
from test_start import make, wait_for

GATE = DEV_CL9.with_name("cl9-gate")
AGREED, RULES = ".cl9/isolation.agreed.json", ".cl9/nono.json"


def nono(p: Path) -> Path:
    f = p / "cl9.toml"
    f.write_text(f.read_text() + '\n[isolation]\nprovider = "nono"\n')
    return p


def test_the_rule_is_cl9s_and_doctor_keeps_it(sandbox):
    env = {"CL9_NONO": str(FAKE_NONO)}
    p, other = nono(sandbox.project("one")), sandbox.project("two")
    sandbox.cl9("doctor", p, "--fix", check=False, env=env)
    rules = lambda: json.loads((p / AGREED).read_text())
    gate = rules()["command_policies"]["commands"]["cl9-gate"]
    own = gate["sandbox"]["environment"]
    assert gate["executable"] == str(GATE) and rules()["environment"]["set_vars"]["CL9_SANDBOX"] == "nono"
    assert own["set_vars"]["CL9_GATE_PROJECT"] == str(p.resolve()) and own["set_vars"]["CL9_HOME"] == str(sandbox.cl9_home)
    assert not [v for v in own["allow_vars"] if v == "PATH" or v.startswith("CL9")]
    assert {str(p.resolve()), str(other.resolve())} <= set(gate["sandbox"]["fs_write"])
    assert "cl9-gate" not in (p / RULES).read_text()  # the owner's file stays the owner's
    assert "isolation" not in sandbox.cl9("doctor", p, check=False, env=env).stdout

    third = sandbox.project("three")
    assert "`cl9-gate` in .cl9/isolation.agreed.json is out of date" in sandbox.cl9("doctor", p, check=False, env=env).stdout
    sandbox.cl9("doctor", p, "--fix", check=False, env=env)  # no yes: it is not the owner's rule
    assert str(third.resolve()) in rules()["command_policies"]["commands"]["cl9-gate"]["sandbox"]["fs_write"]
    assert "isolation" not in sandbox.cl9("doctor", p, check=False, env=env).stdout


def test_bare_and_what_does_not_pass(sandbox):
    p = sandbox.project("one")
    out = sandbox.run([GATE], cwd=p).stdout
    assert all(w in out for w in ("send", "reply", "task"))
    for argv in (["send", "one", "x", "--force"], ["task", "one", "x", "--public"], ["task", "one", "x", "-f", "/etc/hosts"],
                 ["reply", "x", "-f", "/etc/hosts"]):
        assert sandbox.run([GATE, *argv], cwd=p, check=False).returncode == 2, argv


def test_through_the_gate(sandbox, tmux):
    one, two = nono(make(sandbox, "one")), make(sandbox, "two")
    sandbox.cl9("doctor", one, "--fix", check=False, env={"CL9_NONO": str(FAKE_NONO)})
    env = {"CL9_NONO": str(FAKE_NONO), "FAKE_NONO_KEEP": "CL9_BD CL9_HC CL9_BIN CL9_CLAUDE FAKE_*"}
    assert sandbox.env["CL9_BD"] == str(FAKE_BD) and sandbox.env["CL9_CLAUDE"] == str(FAKE_CLAUDE)
    inside = lambda *argv, **kw: sandbox.cl9("run", "--", *argv, cwd=one, env=env, **kw)

    sandbox.cl9("agent", "start", cwd=two)
    wait_for(lambda: (two / ".cl9/master.pid").exists())
    msg = inside("cl9-gate", "send", "two", "Brief me").stdout.strip()
    assert "from: one\n" in (two / f".cl9/msgs/{msg}.sent").read_text()
    wait_for(lambda: json.loads(sandbox.cl9("msg", "show", msg, "--json", cwd=two).stdout)["replied"])
    assert "(from one; reply with" in tmux.capture(tmux.panes()[0]["id"]).replace("\n", "")

    (one / ".cl9/msgs").mkdir(exist_ok=True)
    (one / ".cl9/msgs/m1.sent").write_text("hello\n")
    inside("cl9-gate", "reply", "m1", "--status", "partial", input="half\n")
    assert "status: partial" in (one / ".cl9/msgs/m1.reply.md").read_text()


def test_task_through_the_gate(sandbox):
    one, two = nono(sandbox.project("one")), sandbox.project("two", tasks_provider="beads")
    sandbox.cl9("doctor", one, "--fix", check=False, env={"CL9_NONO": str(FAKE_NONO)})
    env = {"CL9_NONO": str(FAKE_NONO), "FAKE_NONO_KEEP": "CL9_BD CL9_HC FAKE_*"}
    sandbox.cl9("run", "--", "cl9-gate", "task", "two", "Fix it", "-f", "-", cwd=one, env=env, input="the body\n")
    task = json.loads((two / ".beads/issues.jsonl").read_text())
    assert task["title"] == "Fix it"
    body = (two / f".beads/{task['id']}.txt").read_text()
    assert "the body" in body and "one" in body  # who left it


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write anything")
def test_the_hint_on_a_permission_error(sandbox):
    p = sandbox.project("one")
    msgs = p / ".cl9/msgs"
    msgs.mkdir()
    (msgs / "m1.sent").write_text("hello\n")
    msgs.chmod(0o500)
    try:
        r = sandbox.cl9("msg", "reply", "m1", cwd=p, check=False, input="x", env={"CL9_SANDBOX": "nono"})
        assert r.returncode == 1 and "Permission denied" in r.stderr and "cl9-gate" in r.stderr and "Traceback" not in r.stderr
        r = sandbox.cl9("msg", "reply", "m1", cwd=p, check=False, input="x")
        assert r.returncode == 1 and "cl9-gate" not in r.stderr
    finally:
        msgs.chmod(0o700)
    r = sandbox.cl9("msg", "reply", "nope", cwd=p, check=False, input="x", env={"CL9_SANDBOX": "nono"})
    assert r.returncode == 1 and "cl9-gate" not in r.stderr  # no permission error, no hint
