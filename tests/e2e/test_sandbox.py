import os
import sys

from conftest import DEV_CL9, FAKE_CLAUDE, Sandbox

import cl9


def test_every_subprocess_has_the_overrides(tmp_path, monkeypatch):
    for k in ("TMUX", "TMUX_PANE", "CLAUDE_CODE_SESSION", "CLAUDE_CONFIG_DIR", "HERDR_PANE"):
        monkeypatch.setenv(k, "x")
    box = Sandbox(tmp_path)
    out = dict(line.split("=", 1) for line in box.run(["env"]).stdout.splitlines() if "=" in line)
    assert out["CL9_HOME"] == str(box.cl9_home) and out["CL9_SKILL_HOME"] == str(box.skill_home)
    assert out["CL9_CLAUDE"] == str(FAKE_CLAUDE) and out["CL9_BIN"] == str(DEV_CL9)
    assert not {k for k in out if k in ("TMUX", "TMUX_PANE") or k.startswith(("CLAUDE_", "HERDR_")) and k != "CLAUDE_CONFIG_DIR"}
    assert out["CLAUDE_CONFIG_DIR"] == str(tmp_path / "claude-config")  # the sandbox's own, not the one from outside
    assert out["HOME"] == os.environ["HOME"] and out["PATH"] == os.environ["PATH"]


def test_dev_build_is_the_working_tree(sandbox):
    version = f"cl9, version {cl9.__version__}"
    assert sandbox.cl9("--version").stdout.strip() == version
    assert sandbox.run([sandbox.env["CL9_BIN"], "--version"]).stdout.strip() == version
    where = sandbox.run([sys.executable, "-c", "import cl9; print(cl9.__file__)"]).stdout.strip()
    assert where == cl9.__file__


def test_sandbox_state_is_separate(sandbox):
    sandbox.cl9("skill", "install")
    assert (sandbox.skill_home / ".agents/skills/cl9/SKILL.md").is_file()
