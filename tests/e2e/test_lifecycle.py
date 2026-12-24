"""The lifecycle story: grows by one stage per federation feature (index, broadcast, start, messages, status)."""

import tomllib

from conftest import OLD_BRIEF, old_project, playground


def findings(out: str, *severities: str) -> list[str]:
    return [ln.strip() for ln in out.splitlines() if ln.split()[:1] and ln.split()[0] in severities]


def test_lifecycle(sandbox):
    sandbox.cl9("skill", "install")
    boss = sandbox.project("boss", type="domain", upstream=True)
    kid = sandbox.project("kid", parent="boss", upstream=True)
    loner = sandbox.project("loner", upstream=True)
    play = playground(sandbox)
    old = old_project(sandbox)
    portfolio = [boss, kid, loner, play, old]

    # create -> check: everything but the old project is registered by init
    for p in portfolio:
        sandbox.cl9("doctor", p, check=False)
    assert [e["id"] for e in tomllib.loads((sandbox.cl9_home / "index.toml").read_text())["project"]] == [1, 2, 3, 4]

    # repair and upgrade, two passes: parents list children registered after them
    for _ in range(2):
        for p in portfolio:
            sandbox.git(p, "add", "-A")
            sandbox.git(p, "rm", "-r", "-q", "--cached", "--ignore-unmatch", ".cl9")  # never committed; --fix --yes needs a clean tree
            sandbox.git(p, "commit", "-q", "--allow-empty", "-m", "before doctor --fix")
            sandbox.cl9("doctor", p, "--fix", "--yes")

    index = tomllib.loads((sandbox.cl9_home / "index.toml").read_text())["project"]
    assert [e["id"] for e in index] == [1, 2, 3, 4, 5]
    assert {e["path"] for e in index} == {str(p.resolve()) for p in portfolio}
    problems = []
    for p in portfolio:
        problems += findings(sandbox.cl9("doctor", p, check=False).stdout, "warn", "error")
    assert len(problems) == 1 and "wiki" in problems[0] and "ideas.md" in problems[0], problems

    # the portfolio check: broadcast doctor runs in every project (the wiki finding is a warning)
    out = sandbox.cl9("broadcast", "doctor").stdout
    assert out.count("| result:") == 5 and "5 ok, 0 failed, 0 skipped, 0 not run" in out

    # own content survived
    brief = (old / "AGENTS.md").read_text()
    assert "we study old things" in brief and "BEGIN CL9" not in brief
    assert "A bone." in (old / "wiki/finds.md").read_text()
    assert (play / "notes.txt").read_text() == "loose notes\n"
    assert "**kid**" in (boss / ".cl9/AGENTS.md").read_text()
    assert OLD_BRIEF.split("<!--")[0].rstrip() in brief
