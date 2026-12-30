"""`cl9 migrate location`: to another path, to another machine, from one and between two. Other machines are folders (fake ssh)."""

import json
import os
import re
import tomllib

import pytest
from click.testing import CliRunner
from machines import uuid

from cl9 import moving, privileges
from cl9.cli import main
from cl9.migration import RECORD, hindrance
from cl9.parts import PartError


@pytest.fixture
def here(sandbox, monkeypatch):
    """`cl9` runs in this process, so that the owner can agree."""
    for k, v in sandbox.env.items():
        if k.startswith(("CL9_", "FAKE_", "CLAUDE_")) or k == "DO_NOT_TRACK":
            monkeypatch.setenv(k, str(v))
    monkeypatch.setattr(privileges, "is_root", lambda: True)
    monkeypatch.chdir(sandbox.root)
    return sandbox


def cl9(*args, cwd=None):
    before = os.getcwd()
    if cwd:
        os.chdir(cwd)
    try:
        return CliRunner().invoke(main, [str(a) for a in args])
    finally:
        os.chdir(before if os.path.isdir(before) else "/")


def move(project, target, *more):
    return cl9("migrate", "location", target, *more, cwd=project)


def paths(home):
    return [e["path"] for e in tomllib.loads((home / "index.toml").read_text()).get("project", [])]


def memory(config, project):
    return config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(project)) / "memory"


def filled(sandbox, project):
    """Uncommitted work, tickets, links, modes, what can be built again, and notes of the agent."""
    (project / "work.txt").write_text("not committed")
    (project / "run.sh").write_text("#!/bin/sh\n")
    (project / "run.sh").chmod(0o755)
    (project / "locked").mkdir()
    (project / "locked/kept").write_text("x")
    (project / "locked").chmod(0o500)
    (project / "node_modules/dep").mkdir(parents=True)
    (project / "lib/__pycache__").mkdir(parents=True)
    (project / "inner").symlink_to("work.txt")
    (project / "outer").symlink_to("/etc/hostname")
    notes = memory(sandbox.root / "claude-config", project)
    notes.mkdir(parents=True)
    (notes / "MEMORY.md").write_text("remember 7")


def test_a_rename_on_the_same_disk(here):
    old = here.project("math", tasks_provider="beads")
    filled(here, old)
    new, id = here.projects / "algebra", uuid(old)
    r = move(old, new)
    assert r.exit_code == 0, r.output
    assert "renamed" in r.output and not old.exists() and uuid(new) == id and paths(here.cl9_home) == [str(new)]
    assert (new / "node_modules/dep").is_dir() and (new / "outer").is_symlink() and not (new / RECORD).exists()
    assert (memory(here.root / "claude-config", new) / "MEMORY.md").read_text() == "remember 7"
    assert str(new) in (new / ".claude/settings.local.json").read_text()
    assert "nothing to do" in move(new, new).output


def test_a_copy_when_it_cannot_be_renamed(here, monkeypatch):
    monkeypatch.setattr(moving, "_same_disk", lambda *a: False)
    old = here.project("math", tasks_provider="beads")
    filled(here, old)
    here.cl9("activate", cwd=old)
    new, id = here.projects / "algebra", uuid(old)
    r = move(old, new)
    assert r.exit_code == 0, r.output
    assert "left behind, can be built again: lib/__pycache__, node_modules" in r.output and "links that lead out of the folder: outer" in r.output
    assert uuid(new) == id and paths(here.cl9_home) == [str(new)] and not (new / RECORD).exists()
    assert (old / "work.txt").read_text() == "not committed" and json.loads((old / RECORD).read_text())["moved"]
    assert (new / "work.txt").read_text() == "not committed" and os.access(new / "run.sh", os.X_OK) and os.readlink(new / "inner") == "work.txt"
    assert (new / "locked").stat().st_mode & 0o777 == 0o500 and (new / "locked/kept").read_text() == "x"
    assert not (new / "node_modules").exists() and not os.path.lexists(new / "outer") and not (new / "lib/__pycache__").exists()
    assert (memory(here.root / "claude-config", new) / "MEMORY.md").read_text() == "remember 7"
    assert not (here.projects / ".algebra.cl9-moving").exists()

    # the old folder stays out of the registry, and its agent does not start
    assert cl9("doctor", "--fix", cwd=old).exit_code == 1 and paths(here.cl9_home) == [str(new)]
    r = cl9("agent", "start", cwd=old)
    assert r.exit_code == 1 and "has moved to" in r.output
    r = move(old, new)
    assert r.exit_code == 1 and "has moved to" in r.output
    (old / "locked").chmod(0o700)
    (new / "locked").chmod(0o700)


def test_nothing_without_a_yes_and_nothing_written_over(here, monkeypatch):
    old = here.project("math")
    (here.projects / "full").mkdir()
    r = move(old, here.projects / "full")
    assert r.exit_code == 1 and "already" in r.output and not (old / RECORD).exists()
    r = move(old, old / "inside")
    assert r.exit_code == 1 and "one inside the other" in r.output
    r = move(old, here.projects / "no/where")
    assert r.exit_code == 1 and "is not a folder" in r.output
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    r = move(old, here.projects / "algebra")
    assert r.exit_code == 1 and "moves from" in r.output and "not agreed" in r.output
    assert old.is_dir() and not (old / RECORD).exists() and not (here.projects / "algebra").exists()


# ---- breaks -------------------------------------------------------------------------------------

STEPS = ("facts", "look", "hold", "pack", "unpack", "listing", "staged", "check", "release", "register", "finish")


def startable(folder):
    """Would an agent start there?"""
    return (folder / ".cl9/project.toml").is_file() and not hindrance(folder)


def break_once(monkeypatch, module, name, after):
    """The process ends before the step, or after it: then it was carried out and nobody knows."""
    real, left = getattr(module, name), [1]

    def step(*args, **kw):
        if left and not after:
            left.pop()
            raise PartError(f"broken before {name}")
        out = real(*args, **kw)
        if left:
            left.pop()
            raise PartError(f"broken after {name}")
        return out

    monkeypatch.setattr(module, name, step)


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("step", STEPS)
def test_a_copy_broken_anywhere(here, monkeypatch, step, after):
    monkeypatch.setattr(moving, "_same_disk", lambda *a: False)
    old = here.project("math")
    (old / "work.txt").write_text("not committed")
    new, id = here.projects / "algebra", uuid(old)
    with monkeypatch.context() as m:
        break_once(m, moving, step, after)
        r = move(old, new)
        assert r.exit_code == 1 and "broken" in r.output, r.output
    assert not (startable(old) and startable(new)) and (old / "work.txt").read_text() == "not committed"
    r = move(old, new)
    if step == "finish" and after:  # all of it was done
        assert r.exit_code == 1 and "has moved to" in r.output, r.output
    else:
        assert r.exit_code == 0, r.output
    assert startable(new) and not startable(old) and uuid(new) == id and paths(here.cl9_home) == [str(new)]
    assert (new / "work.txt").read_text() == "not committed" and not (here.projects / ".algebra.cl9-moving").exists()


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("step", ["hold", "rename", "register"])
def test_a_rename_broken_anywhere(here, monkeypatch, step, after):
    old = here.project("math")
    new = here.projects / "algebra"
    with monkeypatch.context() as m:
        break_once(m, moving, step, after)
        assert move(old, new).exit_code == 1
    assert not (startable(old) and startable(new))
    r = move(old if old.exists() else new, new)
    assert r.exit_code == 0, r.output
    assert startable(new) and not old.exists() and paths(here.cl9_home) == [str(new)]


@pytest.mark.parametrize("rename", [True, False], ids=["rename", "copy"])
def test_by_name_after_a_break_at_the_switch(here, monkeypatch, rename):
    """Between the two registry entries only cl9's own note says where the project came from."""
    if not rename:
        monkeypatch.setattr(moving, "_same_disk", lambda *a: False)
    old = here.project("math")
    new = here.projects / "algebra"
    with monkeypatch.context() as m:
        break_once(m, moving, "register", False)
        assert move(old, new).exit_code == 1
    r = cl9("-p", "math", "migrate", "location", new)
    assert r.exit_code == 0, r.output
    assert startable(new) and paths(here.cl9_home) == [str(new)]


def test_a_damaged_copy_is_not_switched(here, monkeypatch):
    monkeypatch.setattr(moving, "_same_disk", lambda *a: False)
    old = here.project("math")
    (old / "work.txt").write_text("not committed")
    (old / "run").write_text("")
    (old / "run").chmod(0o755)
    new = here.projects / "algebra"
    stage = here.projects / ".algebra.cl9-moving/tree"
    damage = {"missing: tree/work.txt": lambda: (stage / "work.txt").unlink(), "changed: tree/work.txt": lambda: (stage / "work.txt").write_text("x"),
              "added: tree/more": lambda: (stage / "more").write_text(""),
              "changed: tree/run": lambda: (stage / "run").chmod(0o600)}
    real = moving.unpack
    for said, harm in damage.items():
        with monkeypatch.context() as m:
            m.setattr(moving, "unpack", lambda harm=harm, **kw: (real(**kw), harm()))
            r = move(old, new)
            assert r.exit_code == 1 and said in r.output and not new.exists(), r.output
        assert paths(here.cl9_home) == [str(old)] and not startable(old)
    assert move(old, new).exit_code == 0 and (new / "work.txt").read_text() == "not committed"


def test_a_foreign_folder_of_that_name_stays(here, monkeypatch):
    monkeypatch.setattr(moving, "_same_disk", lambda *a: False)
    old = here.project("math")
    foreign = here.projects / ".algebra.cl9-moving"
    foreign.mkdir()
    (foreign / "mine").write_text("keep")
    r = move(old, here.projects / "algebra")
    assert r.exit_code == 1 and (foreign / "mine").read_text() == "keep" and not (old / RECORD).exists()


def test_the_running_agent_moves(here, tmux):
    old = here.project("math")
    here.cl9("activate", cwd=old)
    f = old / ".cl9/project.toml"
    f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"'))
    here.cl9("doctor", "--fix", cwd=old, check=False)
    here.cl9("agent", "start", cwd=old)
    new = here.projects / "algebra"
    r = move(old, new, "--no-handover")
    assert r.exit_code == 0 and "its agent is started" in r.output, r.output
    info = json.loads(here.cl9("info", "--json", cwd=new).stdout)
    assert info["master"]["state"] in ("idle", "working"), info
