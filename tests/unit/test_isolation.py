"""Isolation without root: what is refused, asked and built. The real thing runs in tests/e2e/test_unix_user.py."""

import pwd

import pytest
from click.testing import CliRunner

from cl9 import doctor, privileges
from cl9.cli import main
from cl9.manifest import AgentSpec, Manifest
from cl9.parts import PartError
from cl9.project import Project
from cl9.providers import account, process, unix_user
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
    assert "cl9 doctor --fix --yes" in p.isolation.diff()[0].text and p.isolation.diff()[0].severity == "error"


def test_an_unknown_provider_starts_and_changes_nothing(linux):
    m = spec()
    m.isolation = "jail"
    p = Project(linux, m)
    assert "isolation.provider" in "\n".join(m.problems())
    for act in (p.agent.command, p.isolation.fix):
        with pytest.raises(PartError, match="does not have"):
            act()


def test_the_commands_are_shown_and_need_a_terminal(linux, monkeypatch):
    ran = []
    monkeypatch.setattr(unix_user, "as_root", lambda c: ran.append(c) or 0)
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    r = CliRunner().invoke(main, ["doctor", str(linux), "--fix", "--yes"])
    assert r.exit_code == 1 and not ran and linux.exists()
    lines = [ln.split()[1] for ln in r.output.splitlines() if ln.startswith("  sudo ")]
    assert lines == ["groupadd", "useradd", "sh", "chmod", "setfacl", "mv", "setfacl", "chown"]
    assert f"--comment 'cl9 {UUID}' cl9-my-app" in r.output and "nothing changed: confirm on a terminal" in r.output
    old = linux / ".cl9/project.toml"  # what comes along without asking is named too
    text = old.read_text()
    old.write_text(text.replace("standard = 5", "standard = 3"))
    r = CliRunner().invoke(main, ["doctor", str(linux), "--fix", "--yes"])
    assert "without asking" in r.output and "migrations pending" in r.output and "standard = 3" in old.read_text()
    old.write_text(text)
    ran.clear()
    CliRunner().invoke(main, ["doctor", str(linux), "--fix"])  # without --yes nobody is asked
    assert not ran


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
    ran = []
    monkeypatch.setattr(unix_user, "as_root", lambda c: ran.append(c) or 1)  # fails at the first command
    agreed = lambda: doctor.agreed(Project.load(linux))
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    assert agreed() is None and not ran
    monkeypatch.setattr(privileges, "is_root", lambda: True)
    with pytest.raises(PartError, match="exit 1: groupadd"):
        agreed()
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    monkeypatch.setattr(doctor.sys, "stdin", type("T", (), {"isatty": lambda s: True})())
    monkeypatch.setattr(doctor.click, "confirm", lambda q: False)
    assert agreed() is None and len(ran) == 1
    monkeypatch.setattr(doctor.click, "confirm", lambda q: True)
    with pytest.raises(PartError, match="exit 1: groupadd"):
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
