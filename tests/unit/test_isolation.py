"""Isolation without root: what is refused, asked and built. The real thing runs in tests/e2e/test_unix_user.py."""

import os
import pwd
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from cl9 import doctor, index, privileges
from cl9.cli import main
from cl9.manifest import AgentSpec, Manifest
from cl9.migration import RECORD, Record
from cl9.parts import AGREED, PartError
from cl9.project import Project
from cl9.providers import account, process, unix_user
from cl9.providers.claude import ClaudeCode
from cl9.state import State

UUID = "11111111-1111-1111-1111-111111111111"


def spec(**more):
    return Manifest(name="My App", type="research", uuid=UUID, agent=AgentSpec(args=["--dangerously-skip-permissions"]), isolation="unix-user", **more)


def entry(name="cl9-my-app", uid=4242, gecos=f"cl9 {UUID},room 1"):
    return pwd.struct_passwd((name, "x", uid, uid, gecos, f"/home/{name}", "/bin/bash"))


@pytest.fixture
def linux(monkeypatch, tmp_path):
    """Linux with all programs, no cl9 account, homes in a temporary folder."""
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "cl9"))
    monkeypatch.delenv("CL9_CLAUDE", raising=False)
    monkeypatch.setattr(unix_user.sys, "platform", "linux")
    monkeypatch.setattr(unix_user, "HOMES", tmp_path / "home")
    monkeypatch.setattr(unix_user.shutil, "which", lambda *a, **k: "/bin/x")
    monkeypatch.setattr(unix_user, "capture", lambda *a, **k: process.subprocess.CompletedProcess(a, 1, "", ""))
    p = tmp_path / "My App"
    (p / ".cl9").mkdir(parents=True)
    spec().save(p)
    State("S").save(p)
    return p


def test_nothing_starts_before_it_is_isolated(linux):
    p = Project.load(linux)
    with pytest.raises(PartError, match="not isolated yet"):
        p.agent.command()
    assert "cl9 migrate isolation unix-user" in p.isolation.diff()[0].text and p.isolation.diff()[0].severity == "error"


def test_an_unknown_provider_starts_and_changes_nothing(linux):
    m = spec()
    m.isolation = "jail"
    p = Project(linux, m)
    assert "isolation.provider" in "\n".join(m.problems())
    for act in (p.agent.command, p.isolation.fix):
        with pytest.raises(PartError, match="does not have"):
            act()


def migrate(*args):
    return CliRunner().invoke(main, ["migrate", "isolation", *args])


def words(output):
    return [ln.split()[1] for ln in output.splitlines() if ln.startswith("  sudo ")]


def test_the_commands_are_shown_and_need_a_terminal(linux, monkeypatch):
    ran = []
    monkeypatch.setattr(unix_user, "as_root", lambda c: ran.append(c) or 0)
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    monkeypatch.chdir(linux)
    before = (linux / "cl9.toml").read_text()
    r = migrate("unix-user")
    assert r.exit_code == 1 and not ran and linux.exists()
    assert words(r.output) == ["groupadd", "useradd", "sh", "chmod", "setfacl", "mv", "setfacl", "chown"]
    assert f"--comment 'cl9 {UUID}' cl9-my-app" in r.output and "nothing changed: confirm on a terminal" in r.output
    assert (linux / "cl9.toml").read_text() == before and not (linux / RECORD).exists()


@pytest.mark.parametrize("declared", ["unix-user", "none"])
def test_doctor_moves_nothing(linux, monkeypatch, declared):
    monkeypatch.setattr(unix_user, "as_root", lambda c: pytest.fail("ran as root"))
    monkeypatch.setattr(privileges, "is_root", lambda: True)  # not even then
    m = spec()
    m.isolation = declared
    m.save(linux)
    r = CliRunner().invoke(main, ["doctor", str(linux), "--fix", "--yes"])
    assert linux.exists() and "needs your OK" not in r.output
    if declared == "unix-user":  # declared by hand, and not set up
        assert r.exit_code == 1 and "cl9 migrate isolation unix-user" in r.output


@pytest.fixture
def host(linux, monkeypatch):
    """Root's commands as far as cl9 can see them: the account, the folder's place and owner. `fails`: the program that does not work."""
    host = SimpleNamespace(accounts={}, owners={}, ran=[], fails="")

    def as_root(c, input=None):
        host.ran.append(c)
        if c[0] == host.fails:
            return 1
        if c[0] == "useradd":
            host.accounts[c[-1]] = entry(c[-1])
            Path(c[c.index("--home-dir") + 1]).mkdir(parents=True)
        elif c[0] == "mv":
            was, to = Path(c[-2]), Path(c[-1])
            was.rename(to)
            if was in host.owners:
                host.owners[to] = host.owners.pop(was)
        elif c[0] == "chown":
            who = host.accounts.get(c[-2].split(":")[0])
            host.owners[Path(c[-1])] = who
        return 0

    monkeypatch.setattr(unix_user, "as_root", as_root)
    monkeypatch.setattr(privileges, "is_root", lambda: True)
    monkeypatch.setattr(account, "named", lambda n: host.accounts.get(n))
    monkeypatch.setattr(account, "marked", lambda m: next((w for w in host.accounts.values() if account.full_name(w) == m), None))
    monkeypatch.setattr(account, "owner", lambda f: host.owners.get(f))
    monkeypatch.setattr(account, "other", lambda f: "")  # programs run as we do
    monkeypatch.setattr(unix_user.UnixUser, "_missing", lambda self: [])
    monkeypatch.setattr(Project, "fix", lambda self: None)
    monkeypatch.chdir(linux)
    return host


@pytest.mark.parametrize("declared", ["unix-user", "none", "nono"])
def test_there_and_back(linux, host, tmp_path, declared):
    m = spec()
    m.isolation = declared
    m.save(linux)
    if declared == "nono":
        (linux / AGREED).write_text("{}")
    idx = index.load()  # as `init` does
    idx.register(UUID, linux)
    idx.save()
    new = unix_user.HOMES / "cl9-my-app/My App"
    r = migrate("unix-user")
    assert r.exit_code == 0, r.output
    project = Project.load(new)
    assert not linux.exists() and project.spec.isolation == "unix-user" and project.state.session == ""
    assert [e.path for e in index.load().projects] == [str(new)]
    assert not (new / RECORD).exists() and not (new / AGREED).exists()
    host.ran.clear()
    os.chdir(new)
    assert "nothing to do" in migrate("unix-user").output and not host.ran

    r = migrate("none")
    assert r.exit_code == 1 and "say where to" in r.output
    back = tmp_path / "back"
    back.mkdir()  # there, but empty
    r = migrate("none", "--to", str(back))
    assert r.exit_code == 0, r.output
    assert "cl9-my-app stays" in r.output and words(r.output) == ["chown", "setfacl", "mv"] == [c[0] for c in host.ran]
    assert "u:cl9-my-app" in host.ran[1][-2] and host.ran[0][-2] == f"{(me := pwd.getpwuid(os.geteuid())).pw_name}:{me.pw_gid}"
    project = Project.load(back)
    assert not new.exists() and project.spec.isolation == "none" and project.spec.uuid == UUID
    assert [e.path for e in index.load().projects] == [str(back)] and "cl9-my-app" in host.accounts
    os.chdir(back)
    assert "nothing to do" in migrate("none", "--to", str(tmp_path / "other")).output


@pytest.mark.parametrize("fails", ["groupadd", "useradd", "chmod", "setfacl", "mv", "chown"])
def test_setting_up_goes_on_after_any_failure(linux, host, fails):
    m = spec()
    m.isolation = "none"
    m.save(linux)
    index_file = index.load()
    index_file.register(UUID, linux)
    index_file.save()
    new, host.fails = unix_user.HOMES / "cl9-my-app/My App", fails
    r = migrate("unix-user")
    assert r.exit_code == 1 and f"exit 1: {fails}" in r.output, r.output
    where = linux if linux.exists() else new
    assert Manifest.load(where).isolation == "unix-user" and (where / RECORD).exists()  # never less than declared
    with pytest.raises(PartError, match="not isolated yet"):
        Project.load(where).agent.command()
    assert ("has been moved" in r.output) == (where == new)
    os.chdir(where)
    host.fails = ""
    r = migrate("unix-user")
    assert r.exit_code == 0, r.output
    assert not (new / RECORD).exists() and [e.path for e in index.load().projects] == [str(new)]


@pytest.mark.parametrize("fails", ["chown", "setfacl", "mv"])
def test_the_way_back_goes_on_after_any_failure(linux, host, tmp_path, fails):
    assert migrate("unix-user").exit_code == 0
    new, back = unix_user.HOMES / "cl9-my-app/My App", tmp_path / "back"
    os.chdir(new)
    host.fails = fails
    r = migrate("none", "--to", str(back))
    assert r.exit_code == 1 and Manifest.load(new).isolation == "unix-user"
    assert f"cl9 migrate isolation none --to {back}" in Record.load(new).text()
    assert "goes to" in migrate("none", "--to", str(tmp_path / "else")).output
    host.fails = ""
    r = migrate("none", "--to", str(back))
    assert r.exit_code == 0, r.output
    assert Manifest.load(back).isolation == "none" and not (back / RECORD).exists()


def test_a_failure_between_the_move_and_the_switch(linux, host, tmp_path, monkeypatch):
    idx = index.load()  # as `init` does
    idx.register(UUID, linux)
    idx.save()
    assert migrate("unix-user").exit_code == 0
    new, back = unix_user.HOMES / "cl9-my-app/My App", tmp_path / "back"
    os.chdir(new)

    def full(self):
        raise OSError("the disk is full")

    with monkeypatch.context() as mp:
        mp.setattr(index.Index, "save", full)
        r = migrate("none", "--to", str(back))
    assert r.exit_code == 1 and "has been moved" in r.output, r.output
    os.chdir(back)
    r = migrate("none", "--to", str(back))
    assert r.exit_code == 0, r.output
    assert [e.path for e in index.load().projects] == [str(back)]


def test_where_the_way_back_may_not_go(linux, host, tmp_path, monkeypatch):
    assert migrate("unix-user").exit_code == 0
    new = unix_user.HOMES / "cl9-my-app/My App"
    os.chdir(new)
    host.ran.clear()
    (tmp_path / "full").mkdir()
    (tmp_path / "full/file").touch()
    for to, why in ((tmp_path / "full", "not empty"), (tmp_path / "no/such", "not a folder of yours"), (new / "in", "in the user's home"),
                    (new.parent / "beside", "in the user's home")):
        r = migrate("none", "--to", str(to))
        assert r.exit_code == 1 and why in r.output, r.output
    assert not host.ran and not (new / RECORD).exists()


def test_the_memory_follows_a_move_that_was_interrupted(linux, monkeypatch):
    index_file = index.load()
    index_file.register(UUID, linux)
    index_file.save()
    new = linux.rename(linux.parent / "moved")
    seen = []
    monkeypatch.setattr(ClaudeCode, "home", lambda self, home: seen.append(home.before) or [])
    Project.load(new).isolation._missing()
    assert seen == [linux]


def test_a_project_that_must_not_move(linux, monkeypatch):
    monkeypatch.setattr(unix_user, "as_root", lambda c: pytest.fail("ran as root"))
    settle = lambda: Project.load(linux).isolation.pending()
    (linux / ".git/worktrees/x").mkdir(parents=True)
    with pytest.raises(PartError, match="worktrees"):
        settle()
    (linux / ".git/worktrees/x").rmdir()
    new = unix_user.HOMES / "cl9-my-app/My App"
    new.mkdir(parents=True)
    (new / "file").touch()
    with pytest.raises(PartError, match="not empty"):
        settle()


def test_an_account_of_somebody_else_is_never_taken(linux, monkeypatch):
    """The name is taken: by another project of the same name, or by whoever. This one gets a user of its own."""
    taken = {"cl9-my-app": entry(gecos="cl9 another")}
    monkeypatch.setattr(account, "named", taken.get)
    shown = Project.load(linux).isolation.pending()
    assert any(s.endswith(f"--comment 'cl9 {UUID}' cl9-my-app-1111") for s in shown) and not any(s.endswith("cl9-my-app") for s in shown)
    taken["cl9-my-app-1111"] = entry("cl9-my-app-1111", gecos="cl9 another")
    with pytest.raises(PartError, match="is not this project's"):
        Project.load(linux).isolation.pending()


def test_a_long_name_that_is_taken_still_fits(linux, monkeypatch):
    m = spec()
    m.name = "a" * 28
    monkeypatch.setattr(account, "named", lambda n: entry(n, gecos="cl9 another") if n == f"cl9-{m.name}" else None)
    assert Project(linux, m).isolation._user == f"cl9-{'a' * 23}-1111"


def test_settled_project(linux, monkeypatch):
    home = unix_user.HOMES / "cl9-my-app"
    home.mkdir(parents=True)
    new = linux.rename(home / "My App")
    monkeypatch.setattr(account, "owner", lambda f: entry())
    monkeypatch.setattr(account.pwd, "getpwall", lambda: [entry("cl9-other", 4243, "cl9 other"), entry("me", 1000, f"cl9 {UUID}"), entry()])
    monkeypatch.setattr(unix_user, "capture", lambda *a, **k: process.subprocess.CompletedProcess(a, 0, "", ""))  # sudo lets us
    p = Project.load(new)
    line = p.agent.command()
    assert line[:1] == ["sudo"] and line[line.index("-u") + 1] == "cl9-my-app" and "TMUX_PANE" in " ".join(line)
    assert line[-8:] == [str(new), "mise", "exec", "--", "claude", "--resume", "S", "--dangerously-skip-permissions"]
    monkeypatch.setattr(unix_user.UnixUser, "_missing", lambda self: [])
    assert p.isolation.pending() == [] and p.isolation.apply() == new
    # the project may get another name; its user keeps the old one
    m = spec()
    m.name = "Another"
    renamed = Project(new, m)
    assert renamed.agent.command()[:-1] == line[:-1] and renamed.isolation.pending() == [] and renamed.isolation.diff() == []
    # the manifest is the agent's to edit: neither no isolation nor the uuid of another project gets it out
    for change, why in (({"isolation": "none"}, "belongs to the user"), ({"uuid": "x"}, "not isolated yet"), ({"uuid": "other"}, "not isolated yet")):
        m = spec()
        for k, v in change.items():
            setattr(m, k, v)
        with pytest.raises(PartError, match=why):
            Project(new, m).agent.command()
    # and cl9 does not write through its links
    (new / ".claude").symlink_to(home.parent)
    for act in (p.agent.command, p.isolation.fix):
        with pytest.raises(PartError, match="leads out of the project"):
            act()


def test_programs_run_as_the_projects_user_without_our_environment(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(account, "other", lambda f: "cl9-x")
    monkeypatch.setattr(process.subprocess, "run", lambda argv, **k: seen.append((argv, k)) or process.subprocess.CompletedProcess(argv, 124, "", ""))
    with pytest.raises(process.Timeout):
        process.capture(["git", "status"], cwd=tmp_path, env={"SECRET": "1"}, timeout=5)
    argv, k = seen[0]
    assert argv[:2] == ["sudo", "-n"] and argv[-6:] == ["timeout", "-k", "2", "5", "git", "status"] and "env" not in k


def test_only_a_terminal_or_root_can_agree(linux, monkeypatch):
    assert CliRunner().invoke(main, ["doctor", "--yes", str(linux)]).exit_code == 2
    home = unix_user.HOMES / "cl9-my-app"
    home.mkdir(parents=True)
    new = linux.rename(home / "My App")
    monkeypatch.setattr(account, "owner", lambda f: entry())
    monkeypatch.setattr(account.pwd, "getpwall", lambda: [entry()])
    monkeypatch.setattr(unix_user.UnixUser, "_rule", lambda self: "me ALL=x")
    ran = []
    monkeypatch.setattr(unix_user, "as_root", lambda c: ran.append(c) or 1)  # fails
    agreed = lambda: doctor.agreed(Project.load(new))
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    assert agreed() is False and not ran
    monkeypatch.setattr(privileges, "is_root", lambda: True)
    with pytest.raises(PartError, match="exit 1: sh -c"):
        agreed()
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    monkeypatch.setattr(doctor.sys, "stdin", type("T", (), {"isatty": lambda s: True})())
    monkeypatch.setattr(doctor.click, "confirm", lambda q: False)
    assert agreed() is False and len(ran) == 1
    monkeypatch.setattr(doctor.click, "confirm", lambda q: True)
    with pytest.raises(PartError, match="exit 1: sh -c"):
        agreed()


def test_the_rule_is_for_whoever_runs_cl9_and_only_when_needed(linux, monkeypatch):
    me = pwd.struct_passwd(("some.body", "x", 1234, 1234, "", "/home/some.body", "/bin/sh"))
    monkeypatch.setattr(unix_user.pwd, "getpwuid", lambda uid: me)
    isolation = Project.load(linux).isolation
    commands = isolation.pending()
    assert [c for c in commands if "/etc/sudoers.d/cl9-1234 'some.body ALL=(%cl9-agents) NOPASSWD:SETENV: ALL'" in c]
    monkeypatch.setattr(unix_user, "capture", lambda *a, **k: process.subprocess.CompletedProcess(a, 0, "", ""))  # sudo asks for nothing
    commands = isolation.pending()
    assert commands and "sudoers" not in "".join(commands)
