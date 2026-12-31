"""`cl9 migrate location`: never two agents, and nothing done that the plan did not say. The cases are those of a review."""

import io
import json
import os
import shutil
import sys
import threading
import time

import pytest
from machines import uuid
from test_migrate_location import (
    away,
    break_once,
    cl9,
    here,
    memory,
    move,
    reached,
    registry,
    server,
    startable,
)

from cl9 import migrate_location, moving, privileges
from cl9.migration import RECORD, Record, hindrance, locked
from cl9.parts import PartError
from cl9.providers import direnv, ssh

pytestmark = pytest.mark.slow

__all__ = ["away", "here", "server"]  # fixtures
THERE = "ssh://server/~/Projects/math"


def at_machine(machine, monkeypatch):
    """What is typed next in this process is typed on that machine."""
    monkeypatch.setenv("CL9_HOME", str(machine.cl9_home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(machine.home / ".claude"))


def copying(monkeypatch):
    monkeypatch.setattr(moving, "_same_disk", lambda *a: False)


def tmux_agent(sandbox, project):
    f = project / "cl9.toml"
    f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"'))
    sandbox.cl9("activate", cwd=project)
    sandbox.cl9("doctor", "--fix", cwd=project, check=False)
    return f


def agent_of(sandbox_or_machine, project):
    return json.loads(sandbox_or_machine.cl9("info", "--json", cwd=project).stdout)["master"]["state"]


# ---- which move ---------------------------------------------------------------------------------

def test_at_the_source_nothing_of_a_move_typed_elsewhere_goes_on(here, server, away, monkeypatch):
    """The same words name another place there."""
    new = here.projects / "fetched"
    server.mode("cut", "_end finish ")
    assert cl9("-p", "math", "migrate", "location", new).exit_code == 1
    (here.ssh / "server.cut").unlink()
    new.rename(here.projects / "the-laptop-disk")  # the server has its own disk
    with monkeypatch.context() as m:
        at_machine(server, m)
        said = cl9("doctor", cwd=away).output
        assert "run it again on the machine where it was typed" in said and f"migrate location {new}" not in said, said
        r = cl9("migrate", "location", new, cwd=away)
        assert r.exit_code == 1 and "has moved to" in r.output and not new.exists(), r.output
    assert not startable(away)


def test_before_the_switch_too(here, server, away, monkeypatch):
    new = here.projects / "fetched"
    server.mode("cut", "_end pack ")
    assert cl9("-p", "math", "migrate", "location", new).exit_code == 1
    (here.ssh / "server.cut").unlink()
    with monkeypatch.context() as m:
        at_machine(server, m)
        said = hindrance(away)
        assert "run it again on the machine where it was typed" in said and "migrate location /" not in said, said
        r = cl9("migrate", "location", new, cwd=away)
        assert r.exit_code == 1 and "another move of this project" in r.output and not new.exists(), r.output
    r = cl9("-p", "math", "migrate", "location", new)
    assert r.exit_code == 0 and startable(new) and not startable(away), r.output


def test_a_second_machine_is_refused(here, server, away, monkeypatch):
    """Two fetch the same project: the second one's words are the same, its move is not."""
    second = reached(here, "second")
    (second.cl9_home / "index.toml").write_text(f'[[remote]]\nuuid = "{uuid(away)}"\nlocation = "ssh://server{away}"\n')
    server.mode("cut", "_end pack ")
    assert cl9("-p", "math", "migrate", "location", here.projects / "fetched").exit_code == 1
    (here.ssh / "server.cut").unlink()
    with monkeypatch.context() as m:
        at_machine(second, m)
        for target in (here.projects / "fetched", second.home / "Projects/math"):
            r = cl9("-p", uuid(away), "migrate", "location", target)
            assert r.exit_code == 1 and "another move" in r.output and not target.exists(), r.output


def test_a_moved_source_is_never_copied_again(here, server):
    old = here.project("math")
    server.mode("cut", "_end register ")
    assert move(old, THERE).exit_code == 1
    (here.ssh / "server.cut").unlink()
    shutil.rmtree(server.home / "Projects/.math.cl9-moving")
    r = move(old, THERE)
    assert r.exit_code == 1 and "switched over already" in r.output and "not copied again" in r.output, r.output
    assert not (server.home / "Projects/math").exists() and not startable(old)


def test_a_copied_folder_does_not_take_over_the_original(here, server):
    original = here.project("math")
    copy = here.projects / "math-backup"
    shutil.copytree(original, copy, symlinks=True)
    r = move(copy, THERE)
    assert r.exit_code == 1 and "this folder is a copy" in r.output and registry(here.cl9_home) == ([str(original)], []), r.output
    assert not (copy / RECORD).exists() and not (server.home / "Projects/math").exists()


# ---- at once ------------------------------------------------------------------------------------

def test_one_run_at_a_time(here):
    old = here.project("math")
    with locked(here.cl9_home / "state" / f"moving-{uuid(old)}.lock") as mine:
        assert mine
        r = move(old, here.projects / "algebra")
    assert r.exit_code == 1 and "is running on this machine" in r.output and old.is_dir() and not (old / RECORD).exists(), r.output


def test_register_takes_only_the_copy_that_was_checked(here, monkeypatch):
    """A step of a broken run is still writing: what it makes is not what was compared."""
    copying(monkeypatch)
    old = here.project("math")
    (old / "zz.bin").write_bytes(os.urandom(3_000_000))
    new, id = here.projects / "algebra", uuid(old)
    stream = io.BytesIO()
    half, go, errors = threading.Event(), threading.Event(), []

    class Slow(io.RawIOBase):
        def __init__(self):
            self.at = 0

        def read(self, n=-1):
            if self.at > 1_000_000 and not go.is_set():
                half.set()
                go.wait(20)
            out = stream.getvalue()[self.at:self.at + n]
            self.at += len(out)
            return out

    def late(move_id):
        try:
            moving.unpack(str(new), id, str(new), move_id, 3_100_000, 500, Slow())
        except (PartError, OSError, RuntimeError) as e:
            errors.append(e)

    real = moving.check
    with monkeypatch.context() as m:
        def check(**kw):
            moving.pack(str(old), str(new), kw["move"], stream)
            thread.append(threading.Thread(target=late, args=(kw["move"],)))
            out = real(**kw)
            thread[0].start()
            assert half.wait(20)
            return out

        thread = []
        m.setattr(moving, "check", check)
        r = move(old, new)
        go.set()
        thread[0].join()
    assert r.exit_code == 1 and not new.exists(), r.output
    r = move(old, new)
    assert r.exit_code == 0 and startable(new) and (new / "zz.bin").stat().st_size == 3_000_000, r.output


def test_a_start_under_way_sees_the_mark(here, server, tmux, monkeypatch):
    old = here.project("math")
    tmux_agent(here, old)
    real, once = direnv.Direnv.ready, [1]

    def ready(self):
        if once:  # while the environment is made ready, the project moves
            once.pop()
            assert move(old, THERE).exit_code == 0
        real(self)

    monkeypatch.setattr(direnv.Direnv, "ready", ready)
    r = cl9("agent", "start", cwd=old)
    assert r.exit_code == 1 and "has moved to" in r.output, r.output
    assert agent_of(here, old) != "idle"


# ---- the plan is what is done -------------------------------------------------------------------

def test_an_agent_is_started_only_when_the_plan_said_so(here, server, away, tmux, monkeypatch):
    tmux_agent(server, away)
    server.cl9("agent", "start", cwd=away)
    real = migrate_location.End.call

    def call(self, verb, **args):
        out = real(self, verb, **args)
        return {**out, "agent": "", "ran": False} if verb == "facts" else out

    monkeypatch.setattr(migrate_location.End, "call", call)  # as if it had been started since
    r = cl9("-p", "math", "migrate", "location", here.projects / "fetched")
    assert r.exit_code == 1 and "started since the plan" in r.output and not (away / RECORD).exists(), r.output
    assert agent_of(server, away) in ("idle", "working")


def test_the_plan_says_that_it_ran(here, server, tmux):
    old = here.project("math")
    tmux_agent(here, old)
    here.cl9("agent", "start", cwd=old)
    server.mode("cut", "_end unpack ")
    assert move(old, THERE, "--no-handover").exit_code == 1
    (here.ssh / "server.cut").unlink()
    r = move(old, THERE)
    assert r.exit_code == 0 and "ran before this move began" in r.output and "its agent is started" in r.output, r.output


def test_a_rename_killed_before_the_start(here, tmux, monkeypatch):
    old = here.project("math")
    tmux_agent(here, old)
    here.cl9("agent", "start", cwd=old)
    new = here.projects / "algebra"
    with monkeypatch.context() as m:
        break_once(m, moving, "register", True)
        assert move(old, new, "--no-handover").exit_code == 1
    r = move(new, new)
    assert r.exit_code == 0 and "its agent is started" in r.output and agent_of(here, new) in ("idle", "working"), r.output


def test_the_plan_shows_what_will_run_there(here, server, monkeypatch):
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    old = here.project("math")
    f = old / "cl9.toml"
    f.write_text(f.read_text().replace("wrap = []", 'wrap = ["caffeinate", "-i"]').replace("args = []", 'args = ["--model", "x"]'))
    r = move(old, THERE)
    assert "isolation the default there; the agent: claude --model x; screen.wrap: caffeinate -i" in r.output, r.output


def test_another_manifest_in_the_copy_is_not_switched(here, server, away, monkeypatch):
    real = migrate_location.End.call

    def call(self, verb, **args):
        out = real(self, verb, **args)
        return {**out, "spec": out["spec"].replace("wrap = []", 'wrap = ["x"]')} if verb == "facts" else out

    monkeypatch.setattr(migrate_location.End, "call", call)
    new = here.projects / "fetched"
    r = cl9("-p", "math", "migrate", "location", new)
    assert r.exit_code == 1 and "the manifest in the copy" in r.output and not new.exists() and registry(here.cl9_home)[0] == [], r.output


def test_a_ticket_made_during_the_handover_comes_along(here, monkeypatch):
    copying(monkeypatch)
    old = here.project("math", tasks_provider="beads")
    (old / ".beads/list.json").write_text("[]")
    row = {"id": "math-1", "title": "left open", "status": "open", "priority": 2}
    real = moving.hold
    monkeypatch.setattr(moving, "hold", lambda **kw: ((old / ".beads/list.json").write_text(json.dumps([row])), real(**kw))[1])
    r = move(old, here.projects / "algebra")
    assert r.exit_code == 0, r.output


def changing(monkeypatch, old, times):
    """A file of the source changes between the check and the switch, this many times."""
    real, left = moving.release, list(range(times))

    def release(**kw):
        if left:
            (old / "work.txt").write_text(f"changed {left.pop()} later" + "!" * len(left))
        return real(**kw)

    monkeypatch.setattr(moving, "release", release)


def test_what_changed_after_the_check_is_copied_again(here, server, monkeypatch):
    old = here.project("math")
    (old / "work.txt").write_text("1")
    changing(monkeypatch, old, 1)
    r = move(old, THERE)
    assert r.exit_code == 0 and "work.txt; copying again" in r.output, r.output
    assert (server.home / "Projects/math/work.txt").read_text() == "changed 0 later"


def test_what_changes_every_time_is_unfinished_and_named(here, server, monkeypatch):
    old = here.project("math")
    (old / "work.txt").write_text("1")
    with monkeypatch.context() as m:
        changing(m, old, 9)
        r = move(old, THERE)
    assert r.exit_code == 1 and "unfinished: 3 times" in r.output and "work.txt" in r.output, r.output
    assert registry(here.cl9_home)[0] == [str(old)] and hindrance(old)
    assert move(old, THERE).exit_code == 0


@pytest.mark.parametrize("how", ["mode", "same size and time"])
def test_what_a_size_and_time_do_not_show(here, server, monkeypatch, how):
    old = here.project("math")
    f = old / "work.txt"
    f.write_text("AAAA")
    real, once = moving.release, [1]

    def release(**kw):
        if once:
            once.pop()
            st = f.stat()
            time.sleep(0.05)
            if how == "mode":
                f.chmod(0o600)
            else:
                f.write_text("BBBB")
                os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
        return real(**kw)

    monkeypatch.setattr(moving, "release", release)
    r = move(old, THERE)
    there = server.home / "Projects/math/work.txt"
    assert r.exit_code == 0 and "copying again" in r.output, r.output
    assert (there.read_text(), there.stat().st_mode & 0o777) == (f.read_text(), f.stat().st_mode & 0o777)


# ---- broken connections -------------------------------------------------------------------------

def breaking(monkeypatch, verb, times):
    """The connection ends before this step answers, this many times."""
    left = [1] * times
    def cut(real):
        def step(host, args, *a, **kw):
            if left and args[1] == verb:
                left.pop()
                raise ssh.BrokenOff("connection lost")
            return real(host, args, *a, **kw)
        return step

    for name in ("ask", "stream"):
        monkeypatch.setattr(ssh, name, cut(getattr(ssh, name)))


@pytest.mark.parametrize("verb", ["mark", "hold", "listing", "pack", "unpack", "release", "register", "start", "finish"])
def test_a_broken_connection_is_tried_again(here, server, away, monkeypatch, verb):
    monkeypatch.setattr(migrate_location, "PAUSES", (0, 0))
    new = here.projects / "fetched"
    source_step = verb in ("hold", "listing", "pack", "release", "finish")
    breaking(monkeypatch, verb, 2)
    r = cl9("-p", "math", "migrate", "location", new)
    assert r.exit_code == 0 and new.is_dir(), r.output
    assert "trying again" in r.output or not source_step  # the other steps are this machine's


def test_after_the_last_try_it_is_unfinished_and_resumed(here, server, monkeypatch):
    monkeypatch.setattr(migrate_location, "PAUSES", (0, 0))
    old = here.project("math")
    server.mode("cut", "_end unpack ")
    r = move(old, THERE)
    assert r.exit_code == 1 and r.output.count("trying again") == 2 and "run the same command again" in r.output, r.output
    (here.ssh / "server.cut").unlink()
    assert move(old, THERE).exit_code == 0


# ---- in migration -------------------------------------------------------------------------------

def test_both_ends_are_marked_first_and_cleaned_last(here, server, monkeypatch):
    old = here.project("math")
    real, seen = moving.hold, []

    def hold(**kw):
        wrapper = server.home / "Projects/.math.cl9-moving"
        seen.append(((wrapper / "tree" / RECORD).is_file(), sorted(os.listdir(wrapper / "tree"))))
        return real(**kw)

    monkeypatch.setattr(moving, "hold", hold)
    assert move(old, THERE).exit_code == 0
    assert seen == [(True, [".cl9"])]  # the target is marked before any data goes
    assert not (server.home / "Projects/math" / RECORD).exists() and not hindrance(server.home / "Projects/math")
    record = json.loads((old / RECORD).read_text())  # what is left says where it went, and is not "in migration"
    assert record["moved"] and record["done"]["finished"] and record["since"] and "in migration" not in cl9("list", cwd=old).output


def test_an_unfinished_move_is_seen(here, server):
    old = here.project("math")
    server.mode("cut", "_end register ")
    assert move(old, THERE).exit_code == 1
    command = f"cl9 -p math migrate location '{THERE}'"
    for args in (["list"], ["registry", "list"], ["global", "doctor"]):
        r = cl9(*args, cwd=here.root)
        assert "in migration since" in r.output and command in r.output, (args, r.output)
    r = cl9("doctor", cwd=old)
    assert "in migration since" in r.stderr and "goes on with it" in r.stdout, r.output
    r = cl9("info", "--json", cwd=old)
    assert "in migration" in r.stderr and json.loads(r.stdout), r.output  # one line beside the answer, not in it
    assert r.exit_code == 0 and r.stderr.count("in migration") == 1
    (here.ssh / "server.cut").unlink()
    wrapper = server.home / "Projects/.math.cl9-moving/tree"
    assert "where it was typed" in server.cl9("doctor", cwd=wrapper, check=False).stdout
    r = cl9("-p", "math", "migrate", "location", THERE)
    assert r.exit_code == 0 and "in migration" not in cl9("list").output, r.output


def test_a_project_elsewhere_is_listed_as_in_migration(here, server, away):
    server.mode("cut", "_end pack ")
    assert cl9("-p", "math", "migrate", "location", here.projects / "fetched").exit_code == 1
    (here.ssh / "server.cut").unlink()
    (here.cl9_home / "state/moving.json").unlink()  # what the other machine says by itself
    r = cl9("list")
    assert "in migration" in r.stdout and "where it was typed" in r.stderr, r.output


def test_leftovers_in_two_places_name_the_newer(here, server, monkeypatch):
    old = here.project("math")
    with monkeypatch.context() as m:
        break_once(m, moving, "finish", False)
        assert move(old, THERE).exit_code == 1
    (old / RECORD).unlink()  # by hand: both can start now
    here.cl9("doctor", "--fix", cwd=old, check=False)
    here.cl9("registry", "import", ".", "--yes", cwd=old)  # the owner takes it back: `doctor` registers nothing
    r = cl9("list")
    assert "is active at two locations" in r.output and f"the newer one is at {THERE}" in r.output, r.output


# ---- terminals nobody knows ---------------------------------------------------------------------

def test_a_terminal_without_a_known_agent_is_closed(here, server, tmux):
    old = here.project("math")
    tmux_agent(here, old)
    name = f"math-{uuid(old)[:4]}"
    here.run(["tmux", "-L", here.env["CL9_TMUX"], "new-session", "-d", "-s", name, "-c", str(old), "sleep", "600"])
    r = move(old, THERE)
    assert r.exit_code == 0 and f"no agent cl9 knows of are closed: {name}" in r.output, r.output
    assert name not in here.run(["tmux", "-L", here.env["CL9_TMUX"], "ls"], check=False).stdout


# ---- leftovers of broken runs -------------------------------------------------------------------

def test_a_leftover_hold_leaves_what_is_newer_alone(here, server, tmux, monkeypatch):
    old = here.project("math")
    tmux_agent(here, old)
    here.cl9("agent", "start", cwd=old)

    def late(project, *a):
        """Another run went on and switched while this one waited for its handover."""
        record = Record.load(project.path)
        record.moved, record.done["hold"] = True, "another"
        record.save(project.path)
        raise PartError("no reply")

    monkeypatch.setattr(moving, "hand_over", late)
    r = move(old, THERE)
    assert r.exit_code == 1 and Record.load(old).moved, r.output


def test_no_giving_up_says_what_is_left_to_do(here, server):
    old = here.project("math")
    server.mode("cut", "_end register ")
    assert move(old, THERE).exit_code == 1
    assert "remove .cl9/migration.json there" in give_up(cwd=old).output


def test_a_copy_of_a_project_elsewhere(here, server, away):
    copy = here.projects / "backup"
    shutil.copytree(away, copy, symlinks=True)
    r = move(copy, here.projects / "other")
    assert r.exit_code == 1 and "this folder is a copy" in r.output, r.output


def test_a_rename_whose_note_is_lost(here, monkeypatch):
    old, new = here.project("math"), here.projects / "algebra"
    with monkeypatch.context() as m:
        break_once(m, moving, "register", False)
        assert move(old, new).exit_code == 1
    (here.cl9_home / "state/moving.json").unlink()
    r = move(new, new)
    assert r.exit_code == 0 and startable(new), r.output


def test_a_source_deleted_before_the_end(here, server, monkeypatch):
    old = here.project("math")
    real = moving.finish
    monkeypatch.setattr(moving, "finish", lambda **kw: (shutil.rmtree(old), real(**kw))[1])
    r = move(old, THERE)
    assert r.exit_code == 0 and not old.exists(), r.output


# ---- cut off ------------------------------------------------------------------------------------

@pytest.mark.parametrize("last", ["migration.json", "mark.json", "cl9.toml"])
def test_a_cleanup_cut_off_is_finished_by_the_next_run(here, monkeypatch, last):
    copying(monkeypatch)
    old = here.project("math")
    new = here.projects / "algebra"
    with monkeypatch.context() as m:
        break_once(m, moving, "staged", False)
        move(old, new)
    (old / "later").write_text("y")  # so the copy is thrown away and made again
    with monkeypatch.context() as m:
        real = os.unlink

        def unlink(path, *a, **kw):
            real(path, *a, **kw)
            if str(path).endswith(last):
                raise KeyboardInterrupt

        m.setattr(os, "unlink", unlink)
        assert move(old, new).exit_code != 0
    r = move(old, new)
    assert r.exit_code == 0 and (new / "later").read_text() == "y" and startable(new), r.output


# ---- giving up ----------------------------------------------------------------------------------

def give_up(*args, **kw):
    return cl9(*args, "migrate", "location", "--give-up", **kw)


def test_giving_up_before_the_switch(here, server):
    old = here.project("math")
    server.mode("cut", "_end unpack ")
    assert move(old, THERE).exit_code == 1
    server.down()  # the target is gone for good
    assert "--give-up" in hindrance(old)
    r = give_up(cwd=old)
    assert r.exit_code == 0 and ".math.cl9-moving" in r.output and not (old / RECORD).exists() and startable(old), r.output
    r = give_up(cwd=old)
    assert r.exit_code == 1 and "no move to give up" in r.output


def test_giving_up_by_name_and_moving_again(here, server, away):
    new = here.projects / "fetched"
    server.mode("cut", "_end release ")
    assert cl9("-p", "math", "migrate", "location", new).exit_code == 1
    (here.ssh / "server.cut").unlink()
    r = give_up("-p", "math")
    assert r.exit_code == 0 and not (away / RECORD).exists() and startable(away), r.output
    r = cl9("-p", "math", "migrate", "location", new)  # a new move: what the old one left is not its own
    assert r.exit_code == 1 and ".fetched.cl9-moving" in r.output and startable(away), r.output
    shutil.rmtree(here.projects / ".fetched.cl9-moving")
    r = cl9("-p", "math", "migrate", "location", new)
    assert r.exit_code == 0 and startable(new) and not startable(away), r.output


def test_no_giving_up_after_the_switch(here, server):
    old = here.project("math")
    server.mode("cut", "_end register ")
    assert move(old, THERE).exit_code == 1
    r = give_up(cwd=old)
    assert r.exit_code == 1 and "switched over already" in r.output and not startable(old), r.output


@pytest.mark.parametrize("during", ["hold", "listing", "check"])
def test_a_run_that_was_given_up_stops(here, server, monkeypatch, during):
    old = here.project("math")
    real = migrate_location.End.call

    def call(self, verb, **args):
        out = real(self, verb, **args)
        if verb in (during, "staged" if during == "listing" else during) and (old / RECORD).exists():
            moving.give_up(str(old), "")
        return out

    monkeypatch.setattr(migrate_location.End, "call", call)
    r = move(old, THERE)
    assert r.exit_code == 1 and "given up" in r.output, r.output
    assert not (server.home / "Projects/math").exists() and startable(old) and registry(here.cl9_home)[0] == [str(old)]


# ---- what stays, and what is said ---------------------------------------------------------------

def test_links_among_the_notes_are_named(here, server):
    old = here.project("math")
    notes = memory(here.root / "claude-config", old)
    notes.mkdir(parents=True)
    (notes / "a.md").write_text("a")
    (notes / "b.md").symlink_to("a.md")
    r = move(old, THERE)
    assert r.exit_code == 0 and "among the agent's notes: b.md" in r.output, r.output


def test_found_before_the_yes(here, server):
    old = here.project("math")
    (old / "no").write_text("x")
    (old / "no").chmod(0)
    (old / ".git/objects/info/alternates").write_text(f"{here.root}\n")
    r = move(old, THERE)
    assert r.exit_code == 1 and "cannot be read: no" in r.output and "alternates" in r.output and not (old / RECORD).exists(), r.output


def test_no_control_characters_in_an_error(here, server, away, monkeypatch):
    def fail(self, verb, **args):
        raise PartError("a\x1b]0;owned\x07\nsecond line")

    monkeypatch.setattr(migrate_location.End, "call", fail)
    r = cl9("-p", "math", "migrate", "location", here.projects / "fetched")
    assert "a]0;owned\nsecond line" in r.output and "\x1b" not in r.output and "\x07" not in r.output, repr(r.output)


def test_endless_complaints_are_not_kept(here, server, away):
    evil = server.home / ".local/bin/cl9"
    evil.unlink()
    evil.write_text(f"""#!{sys.executable}
import os, sys
if "pack" in sys.argv:
    for _ in range(100):
        sys.stderr.write("x" * 1000000)
    sys.exit(1)
os.execv({here.env["CL9_BIN"]!r}, [{here.env["CL9_BIN"]!r}, *sys.argv[1:]])
""")
    evil.chmod(0o755)
    start = time.monotonic()
    r = cl9("-p", "math", "migrate", "location", here.projects / "fetched")
    assert r.exit_code == 1 and len(r.output) < 20000 and time.monotonic() - start < 60, r.output[-500:]
