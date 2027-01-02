import json
import tomllib

import pytest


def test_declared_portfolio_exists(sandbox):
    boss = sandbox.project("boss", type="domain", upstream=True, envrc=True)
    kid = sandbox.project("kid", parent="boss")
    sandbox.project("loner")
    for p in (boss, kid, sandbox.projects / "loner"):
        assert (p / ".git").is_dir() and (p / "cl9.toml").is_file()
    assert tomllib.loads((kid / "cl9.toml").read_text())["metadata"]["labels"]["parent"] == "boss"
    assert (boss / ".envrc").is_file()
    # the upstream accepts a push
    (boss / "x.txt").write_text("x\n")
    sandbox.git(boss, "add", "x.txt")
    sandbox.git(boss, "commit", "-q", "-m", "x")
    sandbox.git(boss, "push", "-q")
    log = sandbox.run(["git", "-C", sandbox.root / "upstream/boss.git", "log", "--oneline", "main"]).stdout
    assert log.splitlines()[0].endswith(" x")
    assert len(json.loads(sandbox.cl9("list", "--json").stdout)) == 3


def test_playground_is_realistic(sandbox):
    from conftest import ISSUES, playground
    p = playground(sandbox)
    out = sandbox.cl9("doctor", p, check=False).stdout
    assert "1/5 pages fail the header schema: wiki/ideas.md" in out
    listing = sandbox.run([sandbox.bd, "list"], cwd=p).stdout
    assert all(title in listing for title in ISSUES)


@pytest.mark.real_bd
def test_playground_with_real_bd(sandbox):
    sandbox.use_real_bd()
    test_playground_is_realistic(sandbox)
    p = sandbox.projects / "playground"
    assert sandbox.git(p, "ls-files", ".beads").stdout.strip()  # bd committed its own config (tools keep their behaviour)


def test_old_project_is_upgraded_by_doctor_fix(sandbox):
    from conftest import OLD_BRIEF, old_project
    p = old_project(sandbox)
    assert json.loads(sandbox.cl9("list", "--json").stdout) == []  # unregistered
    out = sandbox.cl9("doctor", p, check=False).stdout
    assert "migrations pending" in out and "not registered" in out and "old cl9 section" in out
    sandbox.cl9("doctor", p, "--fix")
    m = tomllib.loads((p / "cl9.toml").read_text())
    assert m["apiVersion"] == "cl9/v7" and m["metadata"]["uuid"] and "id" not in m
    assert json.loads(sandbox.cl9("list", "--json").stdout) == []  # `doctor` registers nothing
    sandbox.cl9("registry", "import", p, "--yes")
    assert "old" in sandbox.cl9("list").stdout
    brief = (p / "AGENTS.md").read_text()
    assert "BEGIN CL9" not in brief and ".cl9/AGENTS.md" in brief
    assert brief.startswith(OLD_BRIEF.split("<!-- BEGIN")[0].rstrip())
    assert "A bone." in (p / "wiki/finds.md").read_text()
