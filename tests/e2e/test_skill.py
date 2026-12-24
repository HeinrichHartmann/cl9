"""`cl9 skill install` / `status` against the sandbox's CL9_SKILL_HOME (both ~/.agents and ~/.claude
targets resolve under it; the real home is never touched)."""

from __future__ import annotations

import os


def test_skill_install_status_journey(sandbox):
    agents = sandbox.skill_home / ".agents/skills/cl9"
    claude = sandbox.skill_home / ".claude/skills/cl9"

    r = sandbox.cl9("skill", "status", check=False)
    assert r.returncode == 1 and "not installed" in r.stdout

    sandbox.cl9("skill", "install")
    assert (agents / "SKILL.md").is_file()
    assert claude.is_symlink() and claude.resolve() == agents.resolve()
    assert not os.path.isabs(os.readlink(claude))
    assert sandbox.cl9("skill", "status").returncode == 0

    skill_md = agents / "SKILL.md"
    skill_md.write_text(skill_md.read_text().replace("version:", "version: 0.0.0-old #", 1))
    r = sandbox.cl9("skill", "status", check=False)
    assert r.returncode == 1 and "0.0.0-old" in r.stdout

    sandbox.cl9("skill", "install")
    assert sandbox.cl9("skill", "status").returncode == 0
