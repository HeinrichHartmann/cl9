import tomllib


def test_declared_portfolio_exists(sandbox):
    boss = sandbox.project("boss", type="domain", upstream=True, envrc=True)
    kid = sandbox.project("kid", parent="boss")
    sandbox.project("loner")
    for p in (boss, kid, sandbox.projects / "loner"):
        assert (p / ".git").is_dir() and (p / ".cl9/project.toml").is_file()
    assert tomllib.loads((kid / ".cl9/project.toml").read_text())["parent"] == "boss"
    assert (boss / ".envrc").is_file()
    # the upstream accepts a push
    (boss / "x.txt").write_text("x\n")
    sandbox.git(boss, "add", "x.txt")
    sandbox.git(boss, "commit", "-q", "-m", "x")
    sandbox.git(boss, "push", "-q")
    log = sandbox.run(["git", "-C", sandbox.root / "upstream/boss.git", "log", "--oneline", "main"]).stdout
    assert log.splitlines()[0].endswith(" x")
    assert len(sandbox.cl9("ls").stdout.splitlines()) == 3


def test_playground_is_realistic(sandbox):
    from conftest import ISSUES, playground
    p = playground(sandbox)
    out = sandbox.cl9("doctor", p, check=False).stdout
    assert "1/5 pages fail the header schema: wiki/ideas.md" in out
    listing = sandbox.run(["bd", "list"], cwd=p).stdout
    assert all(title in listing for title in ISSUES)
