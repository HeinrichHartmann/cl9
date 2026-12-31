"""`cl9 init` where something is around or already there: every project has its own tasks (principle 13)."""

import json
import tomllib

import pytest


@pytest.fixture(params=["fake", pytest.param("real", marks=pytest.mark.real_bd)])
def bd(sandbox, request):
    if request.param == "real":
        sandbox.use_real_bd()

    def run(path, *args):
        return sandbox.run([sandbox.bd, *args], cwd=path, env={"BEADS_DIR": str(path / ".beads")}).stdout

    return run


def init(sandbox, path, where=None, cwd=None):
    sandbox.cl9("init", where or path, "-t", "development", "--tasks", "beads", cwd=cwd)
    sandbox.cl9("skill", "install")
    assert (path / ".git").is_dir()  # its own: the commit below must not reach a repository around it
    sandbox.git(path, "add", "-A", ".")
    sandbox.git(path, "commit", "-q", "--allow-empty", "-m", "cl9 init")
    r = sandbox.cl9("doctor", cwd=path, check=False)
    assert r.returncode == 0 and "error" not in r.stdout and "warn " not in r.stdout, r.stdout + r.stderr
    assert (path / ".beads").is_dir()


def titles(bd, path):
    return sorted(json.loads(line)["title"] for line in bd(path, "export").splitlines() if '"title"' in line)


def own_tasks(sandbox, bd, path, name):
    sandbox.cl9("task", "create", f"{name} task", cwd=path)
    assert titles(bd, path) == [f"{name} task"]


def seen(sandbox, repo):
    """What a repository around a project must keep: its history, what it shows as changed, its index and settings."""
    return [sandbox.git(repo, *args).stdout for args in (("log", "--all", "--format=%H"), ("status", "--porcelain"), ("diff", "--cached"))] + [
        (repo / ".git/config").read_text()]


def child_of(repo):
    """With a file, so that the repository around lists the folder before and after alike."""
    child = repo / "child"
    child.mkdir(parents=True, exist_ok=True)
    (child / "notes.txt").write_text("notes\n")
    return child


def plain_repository(sandbox):
    repo = sandbox.projects / "repo"
    repo.mkdir()
    sandbox.git(repo, "init", "-q", "-b", "main")
    sandbox.git(repo, "commit", "-q", "--allow-empty", "-m", "initial commit")
    return repo


def test_inside_another_project(sandbox, bd):
    parent = sandbox.project("parent", tasks_provider="beads")
    own_tasks(sandbox, bd, parent, "parent")
    child = child_of(parent)
    before = seen(sandbox, parent)
    init(sandbox, child)
    assert seen(sandbox, parent) == before
    assert titles(bd, child) == []
    own_tasks(sandbox, bd, child, "child")
    assert titles(bd, parent) == ["parent task"]


def test_inside_a_plain_git_repository(sandbox, bd):
    repo = plain_repository(sandbox)
    child = child_of(repo)
    before = seen(sandbox, repo)
    init(sandbox, child)
    assert seen(sandbox, repo) == before
    own_tasks(sandbox, bd, child, "child")
    assert not (repo / ".beads").exists()


def test_a_plain_folder_inside_a_repository(sandbox, bd):
    """Storage none: no repository of its own, and what is staged around it neither holds bd back nor gets committed."""
    repo = plain_repository(sandbox)
    child = child_of(repo)
    (repo / "staged.txt").write_text("theirs\n")
    sandbox.git(repo, "add", "staged.txt")
    before = seen(sandbox, repo)
    sandbox.cl9("init", child, "-t", "development", "--tasks", "beads", "--storage", "none")
    assert seen(sandbox, repo) == before
    assert not (child / ".git").exists() and (child / ".beads").is_dir()
    own_tasks(sandbox, bd, child, "child")
    assert seen(sandbox, repo) == before


def test_dot_takes_the_folders_name(sandbox, bd):
    path = sandbox.projects / "dotted"
    path.mkdir()
    init(sandbox, path, where=".", cwd=path)
    assert tomllib.loads((path / ".cl9/project.toml").read_text())["name"] == "dotted"
    own_tasks(sandbox, bd, path, "dotted")


def test_a_folder_that_has_tasks_keeps_them(sandbox, bd):
    path = sandbox.projects / "had"
    path.mkdir()
    sandbox.git(path, "init", "-q", "-b", "main")
    sandbox.run([sandbox.bd, "init", "--skip-agents", "--skip-hooks", "--non-interactive", "--quiet"], cwd=path)
    bd(path, "create", "older task")
    init(sandbox, path)
    assert titles(bd, path) == ["older task"]
