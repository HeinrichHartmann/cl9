"""Isolation with the real nono. In a temporary folder in the home, because nono always lets programs write in the system's
temporary folders. `make e2e-nono`."""

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from conftest import FAKE_CLAUDE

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
    f = p / ".cl9/project.toml"
    f.write_text(f.read_text().replace('[isolation]\nprovider = "none"', f'[isolation]\nprovider = "nono"\npreset = "{preset}"').replace('manager = "herdr"', 'manager = "tmux"')
                 + '\n[labels]\nstatus = "active"\n')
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
    while master()["state"] != "started":
        assert time.time() < end, (master(), [tmux.capture(x["id"]) for x in tmux.panes()])
        time.sleep(0.2)
    sandbox.cl9("send", "hello", cwd=p, env=env)
    tmux.wait_for_text(tmux.panes()[0]["id"], "fake-claude: ok")
