"""`cl9 migrate location`: to another path, to another machine, from one and between two. Other machines are folders (fake ssh)."""

import json
import os
import re
import shutil
import tomllib

import pytest
from click.testing import CliRunner
from conftest import FAKE_CLAUDE, FAKE_NONO
from machines import Machine, uuid

from cl9 import migrate_location, moving, privileges, tree
from cl9.cli import main
from cl9.migration import RECORD, hindrance
from cl9.parts import PartError

pytestmark = pytest.mark.slow


@pytest.fixture
def here(sandbox, monkeypatch):
    """`cl9` runs in this process, so that the owner can agree."""
    sandbox.env["FAKE_HC_NONE"] = "1"  # the projects use Herdr, which has no terminal open
    for k, v in sandbox.env.items():
        if k.startswith(("CL9_", "FAKE_", "CLAUDE_")) or k == "DO_NOT_TRACK":
            monkeypatch.setenv(k, str(v))
    programs = sandbox.root / "programs"  # this machine has what the projects need, whatever the host of the tests has
    programs.mkdir()
    (programs / "claude").symlink_to(FAKE_CLAUDE)
    (programs / "cl9").symlink_to(sandbox.env["CL9_BIN"])
    monkeypatch.setenv("PATH", f"{programs}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(privileges, "is_root", lambda: True)
    monkeypatch.setattr(migrate_location, "PAUSES", ())  # a broken connection ends the run at once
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


def test_a_file_that_vanishes_after_every_listing(here, server, monkeypatch):
    """git's maintenance makes and removes its lock while the folder is read."""
    old = here.project("math")
    lock, real = old.resolve() / ".git/objects/maintenance.lock", tree.walk

    def walk(root, *a):
        here_now = root == old.resolve()
        if here_now:
            lock.write_text("")
        found = real(root, *a)
        if here_now:
            assert any(path == str(lock) for _, _, path in found.items)
            lock.unlink()
        return found

    monkeypatch.setattr(tree, "walk", walk)
    r = move(old, "ssh://server/~/Projects/math")
    assert r.exit_code == 0, r.output
    assert (server.home / "Projects/math/.git").is_dir() and not (server.home / "Projects/math/.git/objects/maintenance.lock").exists()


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
    assert r.exit_code == 0, r.output
    assert step != "finish" or not after or "nothing to do" in r.output, r.output  # all of it was done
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


# ---- other machines -----------------------------------------------------------------------------

@pytest.fixture
def server(here):
    return reached(here, "server")


def reached(sandbox, name):
    """A machine with what the projects need: the agent, beads and tmux."""
    machine = Machine(sandbox, name)
    for program, real in (("claude", FAKE_CLAUDE), ("tmux", shutil.which("tmux"))):
        (machine.home / ".local/bin" / program).symlink_to(real or "/bin/true")
    (machine.home / "Projects").mkdir()
    return machine


def registry(home):
    data = tomllib.loads((home / "index.toml").read_text())
    return [e["path"] for e in data.get("project", [])], [e["location"] for e in data.get("remote", [])]


def test_to_another_machine(here, server):
    old = here.project("math", tasks_provider="beads")
    filled(here, old)
    new, id = server.home / "Projects/math", uuid(old)
    r = move(old, "ssh://server/~/Projects/math")
    assert r.exit_code == 0, r.output
    assert "moves from" in r.output and "runs as you at the target" in r.output
    assert registry(server.cl9_home) == ([str(new)], []) and registry(here.cl9_home) == ([], [f"ssh://server{new}"])
    assert uuid(new) == id and (new / "work.txt").read_text() == "not committed" and startable(new) and not startable(old)
    assert (new / "run.sh").stat().st_mode & 0o777 == 0o755 and not (new / "node_modules").exists() and not os.path.lexists(new / "outer")
    assert (memory(server.home / ".claude", new) / "MEMORY.md").read_text() == "remember 7"
    assert not (new.parent / ".math.cl9-moving").exists()
    assert cl9("doctor", "--fix", cwd=old).exit_code == 1 and registry(here.cl9_home)[0] == []
    r = cl9("-p", "math", "migrate", "location", "ssh://server/~/Projects/math")
    assert r.exit_code == 0 and "nothing to do" in r.output, r.output
    (old / "locked").chmod(0o700)
    (new / "locked").chmod(0o700)


@pytest.mark.parametrize(("said", "harm"), [
    ("not installed: claude", lambda m: (m.home / ".local/bin/claude").unlink()),
    ("bd 0.9.0 there is older than 1.0.4 here", lambda m: (m.home / ".bd-version").write_text("0.9.0")),
    ("already: nothing there", lambda m: (m.home / "Projects/math").mkdir()),
    ("is not a folder", lambda m: (m.home / "Projects").rmdir()),
    ("no cl9 there", lambda m: m.bare()),
    ("not reached", lambda m: m.down()),
])
def test_a_machine_that_lacks_something_is_refused(here, server, said, harm):
    old = here.project("math", tasks_provider="beads")
    harm(server)
    r = move(old, "ssh://server/~/Projects/math")
    assert r.exit_code == 1 and said in r.output and not (old / RECORD).exists() and registry(here.cl9_home)[0] == [str(old)], r.output



def one_side(old, new):
    """Never two agents: at most one of the folders would start one."""
    assert not (startable(old) and startable(new))


@pytest.mark.parametrize("mode", ["cut", "drop"])
@pytest.mark.parametrize("step", ["look", "unpack", "staged", "check", "register"])
def test_the_connection_breaks_at_the_target(here, server, step, mode):
    old = here.project("math")
    (old / "work.txt").write_text("not committed")
    new = server.home / "Projects/math"
    server.mode(mode, f"_end {step} ")
    r = move(old, "ssh://server/~/Projects/math")
    assert r.exit_code == 1 and "run the same command again" in r.output, r.output
    one_side(old, new)
    assert (old / "work.txt").read_text() == "not committed"
    (here.ssh / f"server.{mode}").unlink()
    r = move(old, "ssh://server/~/Projects/math")
    assert r.exit_code == 0, r.output
    assert startable(new) and not startable(old) and registry(here.cl9_home) == ([], [f"ssh://server{new}"])
    assert registry(server.cl9_home) == ([str(new)], []) and not (new.parent / ".math.cl9-moving").exists()


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("step", ["hold", "pack", "release", "finish"])
def test_it_breaks_here(here, server, monkeypatch, step, after):
    old = here.project("math")
    new = server.home / "Projects/math"
    with monkeypatch.context() as m:
        real = moving.__dict__[step]  # only this end: the other machine runs its own cl9
        m.setattr(moving, step, lambda *a, **kw: broken(real, step, after, a, kw))
        assert move(old, "ssh://server/~/Projects/math").exit_code == 1
    one_side(old, new)
    r = cl9("-p", "math", "migrate", "location", "ssh://server/~/Projects/math")
    assert r.exit_code == 0, r.output
    assert startable(new) and not startable(old) and registry(here.cl9_home) == ([], [f"ssh://server{new}"])


def broken(real, step, after, args, kw):
    if after:
        real(*args, **kw)
    raise PartError(f"broken at {step}")


def test_an_agent_that_does_not_start_there_is_said(here, server, tmux):
    old = here.project("math")
    here.cl9("activate", cwd=old)
    f = old / ".cl9/project.toml"
    f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"'))
    here.cl9("doctor", "--fix", cwd=old, check=False)
    here.cl9("agent", "start", cwd=old)
    new = server.home / "Projects/math"
    server.mode("cut", "_end start ")
    r = move(old, "ssh://server/~/Projects/math", "--no-handover")
    assert r.exit_code == 0 and "the agent did not start" in r.output, r.output
    one_side(old, new)
    info = json.loads(server.cl9("info", "--json", cwd=new).stdout)
    assert info["master"]["state"] is None


def test_the_agent_runs_at_the_target_afterwards(here, server, tmux):
    old = here.project("math")
    here.cl9("activate", cwd=old)
    f = old / ".cl9/project.toml"
    f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"'))
    here.cl9("doctor", "--fix", cwd=old, check=False)
    here.cl9("agent", "start", cwd=old)
    r = move(old, "ssh://server/~/Projects/math", "--no-handover")
    assert r.exit_code == 0 and "its agent is started" in r.output, r.output
    info = json.loads(server.cl9("info", "--json", cwd=server.home / "Projects/math").stdout)
    assert info["master"]["state"] in ("idle", "working"), info


# ---- fetching, and between two others -----------------------------------------------------------

@pytest.fixture
def away(here, server):
    """A project on the server that the registry here knows."""
    project = server.project("math")
    (project / "work.txt").write_text("not committed")
    notes = memory(server.home / ".claude", project)
    notes.mkdir(parents=True)
    (notes / "MEMORY.md").write_text("remember 7")
    here.cl9("registry", "import", "ssh://server", "--yes")
    return project


def test_fetching(here, server, away):
    new, id = here.projects / "fetched", uuid(away)
    r = cl9("-p", "math", "migrate", "location", new)
    assert r.exit_code == 0, r.output
    assert "moves from ssh://server" in r.output and "runs as you at the target" in r.output
    assert registry(here.cl9_home) == ([str(new)], []) and registry(server.cl9_home) == ([], [])
    assert uuid(new) == id and (new / "work.txt").read_text() == "not committed" and startable(new) and not startable(away)
    assert (memory(here.root / "claude-config", new) / "MEMORY.md").read_text() == "remember 7"
    assert "on the machine where the move was typed" in server.cl9("doctor", "--json", cwd=away, check=False).stdout


@pytest.mark.parametrize("mode", ["cut", "drop"])
@pytest.mark.parametrize("step", ["facts", "hold", "pack", "listing", "release", "finish"])
def test_the_connection_breaks_at_the_source(here, server, away, step, mode):
    new = here.projects / "fetched"
    server.mode(mode, f"_end {step} ")
    r = cl9("-p", "math", "migrate", "location", new)
    assert r.exit_code == 1 and "run the same command again" in r.output, r.output
    one_side(away, new)
    (here.ssh / f"server.{mode}").unlink()
    r = cl9("-p", "math", "migrate", "location", new)
    assert r.exit_code == 0, r.output
    assert startable(new) and not startable(away) and registry(here.cl9_home) == ([str(new)], [])
    assert (new / "work.txt").read_text() == "not committed" and registry(server.cl9_home) == ([], [])


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
@pytest.mark.parametrize("step", ["look", "unpack", "staged", "check", "register"])
def test_fetching_breaks_here(here, server, away, monkeypatch, step, after):
    new = here.projects / "fetched"
    with monkeypatch.context() as m:
        break_once(m, moving, step, after)
        assert cl9("-p", "math", "migrate", "location", new).exit_code == 1
    one_side(away, new)
    r = cl9("-p", "math", "migrate", "location", new)
    assert r.exit_code == 0, r.output
    assert startable(new) and not startable(away) and registry(here.cl9_home) == ([str(new)], [])


def test_between_two_others(here, server, away):
    box = reached(here, "box")
    new, id = box.home / "Projects/math", uuid(away)
    r = cl9("-p", "math", "migrate", "location", "ssh://box/~/Projects/math")
    assert r.exit_code == 0, r.output
    assert registry(here.cl9_home) == ([], [f"ssh://box{new}"]) and registry(box.cl9_home) == ([str(new)], []) and registry(server.cl9_home) == ([], [])
    assert uuid(new) == id and (new / "work.txt").read_text() == "not committed" and startable(new) and not startable(away)
    assert (memory(box.home / ".claude", new) / "MEMORY.md").read_text() == "remember 7"


@pytest.mark.parametrize(("harm", "said"), [
    ("no handover", "the agent replied, but there is no .cl9/handover.md"),
    ("", "moves from"),
])
def test_the_agent_there_hands_over(here, server, away, tmux, monkeypatch, harm, said):
    f = away / ".cl9/project.toml"
    f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"'))
    server.cl9("doctor", "--fix", cwd=away, check=False)
    server.cl9("activate", cwd=away)
    server.cl9("agent", "start", cwd=away)
    monkeypatch.setenv("CL9_HANDOVER_WAIT", "20")
    new = here.projects / "fetched"
    if harm:  # the fake agent answers, and writes nothing
        r = cl9("-p", "math", "migrate", "location", new)
        assert r.exit_code == 1 and said in r.output and not (away / RECORD).exists(), r.output
    else:
        r = cl9("-p", "math", "migrate", "location", new, "--no-handover")
        assert r.exit_code == 0 and said in r.output, r.output
        assert json.loads(server.cl9("info", "--json", cwd=away).stdout)["master"]["state"] == "stopped"
        new_info = json.loads(here.cl9("info", "--json", cwd=new).stdout)
        assert new_info["master"]["state"] in ("idle", "working"), new_info


# ---- a machine that is not to be trusted --------------------------------------------------------

GOOD = {"name": "math", "uuid": "11111111-1111-1111-1111-111111111111", "spec": 'name = "math"\ntype = "project"\n', "problems": [], "size": 0,
        "entries": 1, "tasks": 0, "left": [], "links": [], "special": [], "needs": [], "tools": {}, "schedules": [], "notes": [],
        "agent": "", "own": False, "session": "", "moved": False, "unnoted": [], "ran": False, "copy": "", "finished": False, "terminals": [], "blind": ""}


@pytest.mark.parametrize("answer", [
    "not json", "[]", json.dumps({**GOOD, "size": "many"}), json.dumps({**GOOD, "uuid": "x" * 5000}), json.dumps({**GOOD, "left": "x"}),
    json.dumps({k: v for k, v in GOOD.items() if k != "moved"}), "[" * 100000,
])
def test_a_wrong_answer_is_refused(here, server, away, answer):
    server.mode("answer", answer)
    r = cl9("-p", "math", "migrate", "location", here.projects / "fetched")
    assert r.exit_code == 1 and "wrong answer" in r.output and not (here.projects / "fetched").exists(), r.output


def test_control_characters_do_not_reach_the_terminal(here, server, away, monkeypatch):
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    uid = uuid(away)
    server.mode("answer", json.dumps({**GOOD, "uuid": uid, "name": "ma\x1b[2Jth", "left": ["a\x1b]0;x\x07"]}))
    r = cl9("-p", "math", "migrate", "location", here.projects / "fetched")
    assert r.exit_code == 1 and "\x1b" not in r.output and "\x07" not in r.output, r.output


def test_another_project_than_the_registry_means(here, server, away):
    server.mode("answer", json.dumps(GOOD))  # with another uuid
    r = cl9("-p", "math", "migrate", "location", here.projects / "fetched")
    assert r.exit_code == 1 and "is another one" in r.output and not (here.projects / "fetched").exists(), r.output


# ---- what the plan says, and what stops it ------------------------------------------------------

def test_the_plan_names_a_schedule_and_secrets_travel_with_the_folder(here, server):
    old = here.project("math")
    here.cl9("secrets", "set", "TOKEN", cwd=old, input="value-of-it")
    (here.cl9_home / "cron.toml").write_text(f'[morning]\ncron = "0 7 * * *"\nto = "{uuid(old)}"\ntext = "hello"\n')
    r = move(old, "ssh://server/~/Projects/math")
    assert r.exit_code == 0 and "morning" in r.output and "value-of-it" not in r.output, r.output
    moved = server.home / "Projects/math/secrets"
    assert (moved / "TOKEN").read_text() == "value-of-it" and (moved / ".gitignore").read_text() == "*\n"
    assert [moved.stat().st_mode & 0o777, (moved / "TOKEN").stat().st_mode & 0o777] == [0o700, 0o600]


def test_worktrees_and_a_user_of_its_own_are_refused(here, server):
    old = here.project("math")
    here.git(old, "worktree", "add", "-q", here.root / "tree", "-b", "other")
    r = move(old, "ssh://server/~/Projects/math")
    assert r.exit_code == 1 and "git worktrees" in r.output and not (old / RECORD).exists(), r.output
    f = old / ".cl9/project.toml"
    f.write_text(f.read_text().replace('[isolation]\nprovider = "none"', '[isolation]\nprovider = "unix-user"'))
    r = move(old, "ssh://server/~/Projects/math")
    assert r.exit_code == 1 and "a Linux user of its own" in r.output and not (old / RECORD).exists(), r.output


def test_never_with_less_isolation(here, server, monkeypatch):
    monkeypatch.setenv("CL9_NONO", str(FAKE_NONO))  # both machines have nono, so it is the isolation that refuses
    old = here.project("math")
    f = old / ".cl9/project.toml"
    f.write_text(f.read_text().replace('[isolation]\nprovider = "none"', '[isolation]\nprovider = "nono"'))
    r = cl9("migrate", "location", "ssh://server/~/Projects/math", cwd=old)
    assert r.exit_code == 1 and "nothing is switched" in r.output and "no rules for nono were agreed" in r.output, r.output
    assert registry(here.cl9_home)[0] == [str(old)] and not (server.home / "Projects/math").exists()
