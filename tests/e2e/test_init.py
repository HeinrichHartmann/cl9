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


def test_inside_another_project(sandbox, bd):
    parent = sandbox.project("parent", tasks_provider="beads")
    own_tasks(sandbox, bd, parent, "parent")
    child = parent / "child"
    child.mkdir()
    init(sandbox, child)
    assert titles(bd, child) == []
    own_tasks(sandbox, bd, child, "child")
    assert titles(bd, parent) == ["parent task"]


def test_inside_a_plain_git_repository(sandbox, bd):
    repo = sandbox.projects / "repo"
    child = repo / "child"
    child.mkdir(parents=True)
    sandbox.git(repo, "init", "-q", "-b", "main")
    sandbox.git(repo, "commit", "-q", "--allow-empty", "-m", "initial commit")
    init(sandbox, child)
    own_tasks(sandbox, bd, child, "child")
    assert not (repo / ".beads").exists()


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
