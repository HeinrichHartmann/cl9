"""Isolation by Unix users with the real sudo (ADR 0021). Creates and removes accounts, so it runs only where it is told to:
CL9_TEST_SUDO=1 on a throwaway Linux machine whose user may use sudo without a password (CI: `make e2e-sudo`)."""

import json
import os
import pty
import pwd
import select
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

import pytest
from conftest import DEV_CL9, FAKE_CLAUDE

pytestmark = [pytest.mark.real_sudo,
              pytest.mark.skipif(sys.platform != "linux" or os.environ.get("CL9_TEST_SUDO") != "1", reason="needs CL9_TEST_SUDO=1 on Linux")]
ME = pwd.getpwuid(os.geteuid()).pw_name


def sudo(*argv, check=True):
    return subprocess.run(["sudo", "-n", *map(str, argv)], check=check, capture_output=True, text=True)


def as_user(user, script):
    return subprocess.run(["sudo", "-n", "-H", "-u", user, "--", "sh", "-c", script], check=False, capture_output=True, text=True, cwd="/")


@pytest.fixture
def make(sandbox):
    """Projects named cl9test-*, with the provider set by hand as the owner would; their accounts are removed afterwards."""
    shared, users = Path(tempfile.mkdtemp(prefix="cl9-shared-")), []
    shared.chmod(0o755)
    shutil.copy(FAKE_CLAUDE, shared / "fake-claude")  # the test's own folder is closed to other users
    sandbox.env["CL9_CLAUDE"] = str(shared / "fake-claude")
    # a stand-in for mise: its tools are in the shared folder
    for name, text in {"mise": f'#!/bin/sh\n[ "$1" = exec ] || exit 0\nshift 2\nPATH={shared}:$PATH exec "$@"\n', "claude": "#!/bin/sh\n", "cl9": "#!/bin/sh\n"}.items():
        (shared / name).write_text(text)
        (shared / name).chmod(0o755)
    sandbox.env["CL9_MISE"] = str(shared / "mise")

    def one(name):
        users.append(f"cl9-{name}")
        p = sandbox.project(name)
        f = p / ".cl9/project.toml"
        text = f.read_text().replace('[isolation]\nprovider = "none"', '[isolation]\nprovider = "unix-user"').replace('manager = "herdr"', 'manager = "tmux"')
        f.write_text(text + '\n[labels]\nstatus = "active"\n')
        return p

    one.users = users
    yield one
    for u in users:
        sudo("pkill", "-9", "-u", u, check=False)
        sudo("userdel", "--remove", u, check=False)
    shutil.rmtree(shared)


def by_sudo(sandbox, project):
    keep = [f"{k}={v}" for k, v in sandbox.env.items() if k.startswith(("CL9_", "FAKE_"))]
    return sandbox.run(["sudo", "-n", "env", *keep, DEV_CL9, "doctor", project, "--fix", "--yes"], check=False)


def in_terminal(sandbox, answer, *argv):
    pid, fd = pty.fork()
    if not pid:
        os.execve(argv[0], [*map(str, argv)], sandbox.env)
    out, end = b"", time.time() + 60
    while time.time() < end:
        if select.select([fd], [], [], 0.2)[0]:
            try:
                out += os.read(fd, 4096)
            except OSError:
                break
            if answer and b"do it?" in out:
                os.write(fd, answer)
                answer = b""
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), out.decode()


def test_from_a_folder_to_a_running_agent_of_its_own_user(sandbox, tmux, make):
    old, other = make("cl9test-one"), make("cl9test-two")
    (old / "private.txt").write_text("mine\n")
    (old / "private.txt").chmod(0o600)
    os.symlink("/etc/passwd", old / "link")

    # nothing without approval
    r = sandbox.cl9("agent", "start", cwd=old, check=False)
    assert r.returncode == 1 and "not isolated yet" in r.stderr
    r = sandbox.cl9("doctor", old, "--fix", "--yes", check=False)
    assert r.returncode == 1 and "useradd" in r.stdout and old.exists()
    code, out = in_terminal(sandbox, b"n\n", DEV_CL9, "doctor", old, "--fix", "--yes")
    assert code == 1 and "not agreed" in out and old.exists()

    # asked on a terminal, and under sudo
    code, out = in_terminal(sandbox, b"y\n", DEV_CL9, "doctor", old, "--fix", "--yes")
    new = Path("/home/cl9-cl9test-one/cl9test-one")
    assert new.is_dir(), out
    assert not old.exists()
    r = by_sudo(sandbox, other)
    assert Path("/home/cl9-cl9test-two/cl9test-two").is_dir(), r.stdout + r.stderr
    index = sandbox.cl9_home / "index.toml"
    assert str(new) in index.read_text() and str(old) not in index.read_text() and index.stat().st_uid == os.geteuid()

    # owned by its user, open to the operator, closed to the other project
    assert new.owner() == "cl9-cl9test-one" and (new / "private.txt").owner() == "cl9-cl9test-one"
    assert (new / "private.txt").read_text() == "mine\n" and Path("/etc/passwd").owner() == "root"
    assert as_user("cl9-cl9test-two", f"cat {new}/private.txt").returncode != 0
    assert as_user("cl9-cl9test-two", "ls /home/cl9-cl9test-one").returncode != 0
    assert as_user("cl9-cl9test-one", "sudo -n true").returncode != 0
    assert as_user("cl9-cl9test-one", f"echo x >> {new}/AGENTS.md && touch {new}/theirs").returncode == 0
    (new / "ours").write_text("x")
    assert as_user("cl9-cl9test-one", f"echo y >> {new}/ours").returncode == 0

    # a second time there is nothing to do, and doctor looks at git as the project's user
    r = sandbox.cl9("doctor", new, "--fix", "--yes", check=False)
    assert "needs your OK" not in r.stdout and "isolation" not in r.stdout and "uncommitted changes" in r.stdout, r.stdout
    assert "cl9-cl9test-one" in (new / ".cl9/AGENTS.md").read_text()

    # its home is ready for Claude
    state = json.loads(as_user("cl9-cl9test-one", "cat ~/.claude.json").stdout)
    assert state["hasCompletedOnboarding"] and state["projects"][str(new)]["hasTrustDialogAccepted"]
    assert as_user("cl9-cl9test-one", "test -e ~/.claude/skills/cl9/SKILL.md && test -O ~/.config/mise/conf.d/cl9.toml").returncode == 0

    # the folder of an earlier version moves once more
    sudo("mv", new, new.parent / "project")
    (sandbox.cl9_home / "index.toml").write_text(index.read_text().replace(str(new), str(new.parent / "project")))
    r = by_sudo(sandbox, new.parent / "project")
    assert r.returncode == 0 and new.is_dir() and not (new.parent / "project").exists(), r.stdout + r.stderr

    # the agent runs as that user, is recognised, and can be written to
    sandbox.cl9("agent", "start", cwd=new)
    end = time.time() + 15
    info = lambda: json.loads(sandbox.cl9("info", "--json", cwd=new).stdout)["master"]
    while info()["state"] != "idle":
        assert time.time() < end, (info(), [tmux.capture(p["id"]) for p in tmux.panes()])
        time.sleep(0.1)
    assert info()["terminal"].startswith("tmux:%")
    assert subprocess.run(["ps", "-o", "user:32=", "-p", str(info()["pid"])], check=True, capture_output=True, text=True).stdout.strip() == "cl9-cl9test-one"
    sandbox.cl9("send", "hello", cwd=new)
    tmux.wait_for_text(tmux.panes()[0]["id"], "fake-claude: ok")
    assert sandbox.cl9("run", "--", "id", "-un", cwd=new).stdout.strip() == "cl9-cl9test-one"
    assert sandbox.cl9("run", "--", "mktemp", cwd=new).stdout.startswith("/home/cl9-cl9test-one/.cache/tmp/")

    # what the agent writes into its git config runs as the agent, not as the operator
    hook = "id -un > /tmp/cl9test-who; false"
    as_user("cl9-cl9test-one", f"cd {new} && git config core.fsmonitor '{hook}'")
    sandbox.cl9("doctor", new, check=False)
    who = Path("/tmp/cl9test-who")
    assert not who.exists() or who.read_text().strip() == "cl9-cl9test-one"
    sudo("rm", "-f", who)


def test_names_are_not_identities(sandbox, tmux, make):
    """Two projects of the same name get a user each, and a new name changes nothing (ADR 0026)."""
    one, two = make("cl9test-same"), make("cl9test-twin")
    f = two / ".cl9/project.toml"
    f.write_text(f.read_text().replace('"cl9test-twin"', '"cl9test-same"', 1))
    uuid = tomllib.loads(f.read_text())["uuid"]
    user = f"cl9-cl9test-same-{uuid[:4]}"
    make.users.append(user)
    for p in (one, two):
        r = by_sudo(sandbox, p)
        assert not p.exists(), r.stdout + r.stderr
    first, second = Path("/home/cl9-cl9test-same/cl9test-same"), Path(f"/home/{user}/cl9test-twin")
    assert first.owner() == "cl9-cl9test-same" and second.owner() == user
    assert as_user(user, f"ls {first}").returncode != 0

    f = first / ".cl9/project.toml"
    f.write_text(f.read_text().replace('"cl9test-same"', '"cl9test-renamed"', 1))
    r = by_sudo(sandbox, first)
    assert "needs your OK" not in r.stdout and "useradd" not in r.stdout and first.is_dir(), r.stdout + r.stderr
    assert sandbox.cl9("run", "--", "id", "-un", cwd=first).stdout.strip() == "cl9-cl9test-same"


def test_an_operator_who_may_not_use_sudo_without_a_password(make, tmp_path):
    """The rule is offered, works for the project users only, and is not offered again."""
    op, users = "cl9testop", ["cl9-ruled", "cl9-ruled-too"]
    home = Path.home()
    sudo("useradd", "--create-home", op)
    uid = pwd.getpwnam(op).pw_uid
    sudo("setfacl", "-m", f"u:{op}:rx", home)  # to reach this cl9
    # what `sudo cl9` is for that account, which cannot call sudo itself
    cl9 = lambda *a, cwd=f"/home/{op}": subprocess.run(["sudo", "-n", "env", "-C", cwd, f"SUDO_UID={uid}", str(DEV_CL9), *a], check=False,
                                                       capture_output=True, text=True)
    can = lambda who: as_user(op, f"sudo -n -u {who} true").returncode == 0
    try:
        for name in ("ruled", "ruled-too"):
            assert as_user(op, f"mkdir ~/{name} && cd ~/{name} && git init -q").returncode == 0
            r = cl9("init", ".", "-t", "project", "--tasks", "none", "-n", name, cwd=f"/home/{op}/{name}")
            assert Path(f"/home/{op}").is_dir() and r.returncode == 0, r.stdout + r.stderr
            sudo("sed", "-i", '/^.isolation/,$s/"none"/"unix-user"/', f"/home/{op}/{name}/.cl9/project.toml")
            r = cl9("doctor", "--fix", "--yes", cwd=f"/home/{op}/{name}")
            assert (f"{op} ALL=(%cl9-agents) NOPASSWD:SETENV: ALL" in r.stdout) == (name == "ruled"), r.stdout + r.stderr
            assert can(f"cl9-{name}") and not can("root") and not can(ME)
            r = cl9("doctor", "--fix", "--yes", cwd=f"/home/cl9-{name}/{name}")
            assert "needs your OK" not in r.stdout and "sudo wants" not in r.stdout, r.stdout + r.stderr
        sudo("rm", f"/etc/sudoers.d/cl9-{uid}")
        r = cl9("doctor", cwd="/home/cl9-ruled/ruled")
        assert "sudo wants a password" in r.stdout, r.stdout + r.stderr
        r = cl9("doctor", "--fix", "--yes", cwd="/home/cl9-ruled/ruled")  # only the rule: the project stays as it is
        assert "sudoers.d" in r.stdout and "useradd" not in r.stdout and "stays where it was" not in r.stdout and can("cl9-ruled")
        assert sudo("stat", "-c", "%a %U", f"/etc/sudoers.d/cl9-{uid}").stdout.strip() == "440 root"
    finally:
        sudo("setfacl", "-x", f"u:{op}", home, check=False)
        sudo("rm", "-f", f"/etc/sudoers.d/cl9-{uid}", check=False)
        for u in (*users, op):
            sudo("pkill", "-9", "-u", u, check=False)
            sudo("userdel", "--remove", u, check=False)
