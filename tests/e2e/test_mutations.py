"""`cl9 doctor` tells and changes nothing; `--fix` changes, and a second time there is nothing left to change (ADR 0016).

Compared is the whole sandbox: the projects, their repositories, cl9's index, and what GitHub, Todoist and Linear know."""

import hashlib
import json
import os
from pathlib import Path

import pytest

READS = {"gh": ("api repos/", "api graphql", "api user", "auth status"), "td": ("project list", "project view", "task list", "completed list", "comment list", "auth status"),
         "linear": ("api query", "team id")}


def state(sandbox) -> dict[str, str]:
    """Every file, folder and link with its content. Not the files git rewrites when it only looks (`index`: compared by
    what is staged) and not the fakes' logs of calls (see `calls`)."""
    out = {}
    for folder, dirs, files in os.walk(sandbox.root):
        here = Path(folder)
        if ".git" in dirs:
            out[f"{here}: staged"] = sandbox.git(here, "ls-files", "-s").stdout
        for name in [*dirs, *files]:
            p = here / name
            if p.is_symlink():
                out[str(p)] = f"-> {os.readlink(p)}"
            elif p.is_dir():
                out[str(p)] = "folder"
            elif not (name == "index" and here.name == ".git") and not (name == "calls" and here in (sandbox.github, sandbox.todoist, sandbox.linear)):
                out[str(p)] = f"{p.stat().st_mode:o} {hashlib.sha256(p.read_bytes()).hexdigest()}"
    return out


def changed(before: dict, after: dict) -> list[str]:
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def calls(sandbox) -> list[tuple[str, str]]:
    logs = {"gh": sandbox.github / "calls", "td": sandbox.todoist / "calls", "linear": sandbox.linear / "calls"}
    return [(tool, line) for tool, f in logs.items() if f.exists() for line in f.read_text().splitlines()]


def edit(p: Path, old: str, new: str) -> None:
    m = p / ".cl9/project.toml"
    assert old in m.read_text()
    m.write_text(m.read_text().replace(old, new, 1))


def bare(sandbox) -> Path:
    """The spec wants a GitHub repo with Pages, a tracker, a wiki, an agent hook and a brief; none of it is there."""
    p = sandbox.project("bare")
    edit(p, 'provider = "git"', 'provider = "github"\nvisibility = "private"\npages = true')
    edit(p, 'provider = "none"', 'provider = "beads"')
    for f in (".gitignore", "AGENTS.md", "CLAUDE.md", ".cl9/AGENTS.md", ".claude/settings.local.json"):
        (p / f).unlink(missing_ok=True)
    for d in ("wiki", ".cl9/hooks", ".cl9/local"):
        if (p / d).exists():
            (p / d).rename(sandbox.root / f"gone-{d.replace('/', '-')}")
    sandbox.git(p, "commit", "-q", "-a", "-m", "without cl9's files")  # bd init waits while they are uncommitted
    return p


def drifted(sandbox) -> Path:
    """On GitHub, but public there and private here, with a commit that is not pushed and a change that is not committed."""
    p = sandbox.project("drifted")
    edit(p, 'provider = "git"', 'provider = "github"\nvisibility = "private"\npages = false')
    sandbox.run([sandbox.env["CL9_GH"], "repo", "create", "drifted", "--public", "--source", p, "--remote", "origin", "--push"])
    (p / "note.txt").write_text("one\n")
    sandbox.git(p, "add", "note.txt")
    sandbox.git(p, "commit", "-q", "-m", "not pushed")
    (p / "note.txt").write_text("two\n")
    return p


def unlinked(sandbox) -> Path:
    """Tasks in Todoist, but no project there yet; somebody else's project is."""
    p = sandbox.project("unlinked")
    edit(p, 'provider = "none"', 'provider = "todoist"')
    sandbox.todoist.mkdir(exist_ok=True)
    (sandbox.todoist / "state.json").write_text(json.dumps({"projects": [{"id": "Own1", "name": "Health"}], "tasks": [], "comments": {}}))
    return p


def unlinked_at_linear(sandbox) -> Path:
    """The same in Linear, with more than one team and one of them chosen."""
    p = sandbox.project("unlinked-at-linear")
    edit(p, 'provider = "none"', 'provider = "linear"')
    sandbox.linear.mkdir(exist_ok=True)
    (sandbox.linear / "state.json").write_text(json.dumps({"projects": [{"slugId": "own1", "name": "Health", "trashed": None}],
                                                           "teams": [{"id": "T1", "key": "ENG"}, {"id": "T2", "key": "OPS"}], "team": "OPS"}))
    return p


def unlabelled(sandbox) -> Path:
    """Tasks in GitHub issues, and one of the labels is there already."""
    p = sandbox.project("unlabelled")
    sandbox.run([sandbox.env["CL9_GH"], "repo", "create", "unlabelled", "--private", "--source", p, "--remote", "origin", "--push"])
    f = sandbox.github / "unlabelled.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "labels": ["P1"]}))
    edit(p, 'provider = "none"', 'provider = "github"')
    return p


def moved(sandbox) -> Path:
    """The index still has the old place."""
    p = sandbox.project("moved")
    return p.rename(p.with_name("moved-here"))


@pytest.mark.parametrize("make", [bare, drifted, unlinked, unlinked_at_linear, unlabelled, moved])
def test_doctor_changes_nothing_and_fix_is_done_after_once(sandbox, make):
    p = make(sandbox)
    before, seen = state(sandbox), len(calls(sandbox))
    sandbox.cl9("doctor", p, check=False)
    sandbox.cl9("doctor", p, "-v", check=False)
    sandbox.cl9("broadcast", "--keep-going", "doctor", check=False)
    assert changed(before, state(sandbox)) == []
    assert [c for c in calls(sandbox)[seen:] if not c[1].startswith(READS[c[0]])] == []

    sandbox.cl9("doctor", p, "--fix", check=False, input="y\n")
    fixed = state(sandbox)
    assert changed(before, fixed), "nothing to fix: this project proves nothing"
    sandbox.cl9("doctor", p, "--fix", check=False, input="y\n")
    assert changed(fixed, state(sandbox)) == []


def test_looking_at_the_daemon_changes_nothing(sandbox):
    """Before there is a state or a lock, and with a state from an earlier daemon."""
    sandbox.project("p")
    sandbox.cl9_home.mkdir(exist_ok=True)
    (sandbox.cl9_home / "cron.toml").write_text('[morning]\ncron = "30 7 * * *"\nto = "all"\ntext = "hello"\n')
    for _ in range(2):
        before = state(sandbox)
        for args in (["cron", "list"], ["cron", "list", "--json"], ["daemon", "status"]):
            sandbox.cl9(*args)
        assert changed(before, state(sandbox)) == []
        (sandbox.cl9_home / "state").mkdir(exist_ok=True)
        (sandbox.cl9_home / "state/daemon.lock").write_text("")
        (sandbox.cl9_home / "state/cron.json").write_text(json.dumps({"handled": {}, "waiting": [], "results": {"morning": {
            "0c5f7a1e-0000-4000-8000-000000000000": {"result": "sending", "time": "2027-01-04T06:30:00Z", "msg": "morning-20270104-0630", "detail": ""}}}}))
