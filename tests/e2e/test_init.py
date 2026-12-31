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
    child = child_of(parent / "sub")  # a folder further down is inside it too
    before = seen(sandbox, parent), everything(parent)
    for extra in ((), ("--storage", "none"), ("--dry-run",)):
        r = sandbox.cl9("init", child, "-t", "development", *extra, check=False)
        assert r.returncode == 1 and f"nested cl9 projects are not supported: {parent.resolve()} is a cl9 project" in r.stderr
    assert sandbox.cl9("init", parent / "new", "-t", "development", check=False).returncode == 1
    assert (seen(sandbox, parent), everything(parent)) == before
    assert titles(bd, parent) == ["parent task"]


@pytest.mark.parametrize("marker", [".cl9/project.toml", "cl9.toml"])
def test_a_project_found_inside_another_is_left_alone(sandbox, marker):
    """The one around it became a project afterwards."""
    outer = sandbox.projects / "outer"
    inner = outer / "inner"
    inner.mkdir(parents=True)
    sandbox.cl9("init", inner, "-t", "development", "--tasks", "none")
    (outer / marker).parent.mkdir(exist_ok=True)
    (outer / marker).write_text("")
    before = everything(outer), sandbox.cl9("registry", "list", "--json").stdout
    for args in (("doctor",), ("doctor", "--fix"), ("doctor", "--fix", "--yes")):
        r = sandbox.cl9(*args, cwd=inner, check=False)
        assert r.returncode == 1 and "nested cl9 projects are not supported" in r.stdout
    assert (everything(outer), sandbox.cl9("registry", "list", "--json").stdout) == before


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


def everything(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() if p.is_file() else None for p in folder.rglob("*") if ".git" not in p.parts}


def tracking_child(sandbox):
    repo = plain_repository(sandbox)
    child = child_of(repo)
    sandbox.git(repo, "add", "child")
    sandbox.git(repo, "commit", "-q", "-m", "track child")
    return repo, child


@pytest.mark.parametrize("storage", ["git", "github"])
def test_files_tracked_around_are_refused(sandbox, storage):
    repo, child = tracking_child(sandbox)
    before = seen(sandbox, repo), everything(repo)
    r = sandbox.cl9("init", child, "-t", "development", "--storage", storage, "--tasks", "beads", check=False)
    assert r.returncode == 1 and str(repo.resolve()) in r.stdout and "git rm -r --cached child" in r.stdout and "--storage none" in r.stdout
    assert (seen(sandbox, repo), everything(repo)) == before
    assert not (child / ".git").exists() and not sandbox.github.exists()


def test_tracked_files_gone_from_disk_leave_no_folder(sandbox):
    _, child = tracking_child(sandbox)
    (child / "notes.txt").unlink()
    child.rmdir()
    assert sandbox.cl9("init", child, "-t", "development", check=False).returncode == 1
    assert not child.exists()


def test_tracked_around_with_storage_none_and_in_doctor(sandbox):
    repo, child = tracking_child(sandbox)
    before = seen(sandbox, repo)
    sandbox.cl9("init", child, "-t", "development", "--tasks", "none", "--storage", "none")
    assert not (child / ".git").exists() and seen(sandbox, repo)[0] == before[0]
    manifest = child / ".cl9/project.toml"
    text = manifest.read_text()
    head, storage = text.split("[storage]")
    manifest.write_text(head + "[storage]" + storage.replace('"none"', '"git"', 1))
    before = seen(sandbox, repo), everything(repo)
    r = sandbox.cl9("doctor", cwd=child, check=False)
    assert r.returncode == 1 and "git rm -r --cached child" in r.stdout and "not a git repository" not in r.stdout
    r = sandbox.cl9("doctor", "--fix", cwd=child, check=False)
    assert r.returncode == 1 and "git rm -r --cached child" in r.stdout
    assert (seen(sandbox, repo), everything(repo)) == before
    sandbox.git(repo, "rm", "-r", "-q", "--cached", "child")
    sandbox.git(repo, "commit", "-q", "-m", "child is its own")
    sandbox.cl9("doctor", "--fix", cwd=child, check=False)
    assert (child / ".git").is_dir()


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
