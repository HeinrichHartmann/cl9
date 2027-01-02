"""Isolation with the real nono. In a temporary folder in the home, because nono always lets programs write in the system's
temporary folders. `make e2e-nono`."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from conftest import DEV_CL9, FAKE_CLAUDE

HAVE = shutil.which("nono") and subprocess.run(["nono", "profile", "show", "nolabs-ai/claude"], check=False, capture_output=True).returncode == 0
pytestmark = [pytest.mark.real_nono, pytest.mark.skipif(not HAVE, reason="needs nono and its profile nolabs-ai/claude")]


@pytest.fixture
def projects(sandbox):
    root = Path(tempfile.mkdtemp(prefix=".cl9-nono-test-", dir=Path.home()))
    sandbox.projects = root
    yield root
    shutil.rmtree(root)


@pytest.mark.parametrize("preset", ["project", "global-read"])
def test_agent_in_nono(sandbox, tmux, projects, preset):
    p, other = sandbox.project("one"), sandbox.project("two")
    shutil.copy(FAKE_CLAUDE, p / "fake-claude")
    env = {"CL9_CLAUDE": str(p / "fake-claude")}
    f = p / "cl9.toml"
    f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"').replace("[metadata.labels]\n", '[metadata.labels]\nstatus = "active"\n')
                 + f'\n[spec.isolation]\nprovider = "nono"\npreset = "{preset}"\n')
    assert "agreed" in sandbox.cl9("agent", "start", cwd=p, check=False, env=env).stderr
    sandbox.cl9("doctor", p, "--fix", check=False)
    r = sandbox.cl9("doctor", p, check=False)
    if preset == "global-read" and sys.platform != "darwin":  # nono cannot do it there, and says so itself
        assert "Refusing to grant '/'" in r.stdout
        r = sandbox.cl9("agent", "start", cwd=p, check=False, env=env)
        assert r.returncode == 1 and "Refusing to grant '/'" in r.stderr
        return
    assert "isolation" not in r.stdout, r.stdout

    inside = lambda script: sandbox.cl9("run", "--", "sh", "-c", script, cwd=p, check=False).returncode == 0
    assert inside("echo x > mine") and (p / "mine").exists()
    assert not inside(f"echo x > {other}/theirs") and not inside(f"rm -rf {other}/wiki") and (other / "wiki").is_dir()
    assert not inside("touch ~/.cl9-nono-test-file") and not (Path.home() / ".cl9-nono-test-file").exists()
    assert inside(f"ls {other}") is (preset == "global-read")

    sandbox.cl9("agent", "start", cwd=p, env=env)
    master = lambda: json.loads(sandbox.cl9("info", "--json", cwd=p, env=env).stdout)["master"]
    end = time.time() + 20
    while master()["state"] != "idle":
        assert time.time() < end, (master(), [tmux.capture(x["id"]) for x in tmux.panes()])
        time.sleep(0.2)
    sandbox.cl9("send", "hello", cwd=p, env=env)
    tmux.wait_for_text(tmux.panes()[0]["id"], "fake-claude: ok")


def test_the_gate(sandbox, tmux, projects):
    """Real command mediation (ADR 0032): from inside, `cl9-gate` reaches another project, and nothing else does."""
    sandbox.env["CL9_HOME"] = str(projects / "cl9-home")  # outside of the temporary folders, as the operator's is: closed to the agent
    sandbox.use_real_bd()  # the gate runs the bd on PATH: no override reaches it; skips without bd
    p, other = sandbox.project("one"), sandbox.project("two", tasks_provider="beads")
    shutil.copy(FAKE_CLAUDE, other / "fake-claude")
    f = other / "cl9.toml"
    f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"').replace("[metadata.labels]\n", '[metadata.labels]\nstatus = "active"\n'))
    f = p / "cl9.toml"
    f.write_text(f.read_text() + '\n[spec.isolation]\nprovider = "nono"\n')
    env = {"CL9_CLAUDE": str(other / "fake-claude"), "PATH": f"{DEV_CL9.parent}{os.pathsep}{os.environ['PATH']}"}
    sandbox.cl9("agent", "start", cwd=other, env=env)  # first: the tmux server's socket folder is there then
    sandbox.cl9("doctor", p, "--fix", check=False, env=env)
    # an installed cl9 is readable in the agent's sandbox; this one is the working tree's, which is not by itself
    agreed = p / ".cl9/isolation.agreed.json"
    rules = json.loads(agreed.read_text())
    rules["filesystem"]["read"] += [sys.prefix, sys.base_prefix, str(Path(__file__).parents[2] / "src")]
    agreed.write_text(json.dumps(rules))
    inside = lambda script: sandbox.cl9("run", "--", "sh", "-c", script, cwd=p, check=False, env=env)
    end = time.time() + 20
    while not (other / ".cl9/master.pid").exists():
        assert time.time() < end
        time.sleep(0.2)
    time.sleep(1)

    assert inside('test "$CL9_SANDBOX" = nono').returncode == 0
    r = inside("cl9 -p two send hello")
    assert r.returncode == 1 and "cl9-gate" in r.stderr, r.stderr
    r = inside("cl9-gate send two hello")
    assert r.returncode == 0, r.stderr
    assert "from: one" in (other / f".cl9/msgs/{r.stdout.strip()}.sent").read_text()
    tmux.wait_for_text(tmux.panes()[0]["id"], "fake-claude: ok")
    r = inside("CL9_BD=/usr/bin/false cl9-gate task two 'Through the gate' -d body")  # no override arrives
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().startswith("two-"), r.stdout
    r = inside("cl9-gate reply nothing </dev/null")
    assert r.returncode == 1 and "no message nothing was sent" in r.stderr
    assert inside(f"echo x > {other}/theirs").returncode != 0  # the agent's own sandbox is as before
