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

    def one(name):
        users.append(f"cl9-{name}")
        p = sandbox.project(name)
        f = p / ".cl9/project.toml"
        text = f.read_text().replace('[isolation]\nprovider = "none"', '[isolation]\nprovider = "unix-user"').replace('manager = "herdr"', 'manager = "tmux"')
        f.write_text(text + '\n[labels]\nstatus = "active"\n')
        return p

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
            if answer and b"run them with sudo?" in out:
                os.write(fd, answer)
                answer = b""
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), out.decode()


def test_from_a_folder_to_a_running_agent_of_its_own_user(sandbox, tmux, make):
    old, other = make("cl9test-one"), make("cl9test-two")
    (old / "private.txt").write_text("mine\n")
    (old / "private.txt").chmod(0o600)
    os.symlink("/etc/passwd", old / "link")

    # nothing without approval
    r = sandbox.cl9("start", cwd=old, check=False)
    assert r.returncode == 1 and "not isolated yet" in r.stderr
    r = sandbox.cl9("doctor", old, "--fix", "--yes", check=False)
    assert r.returncode == 1 and "useradd" in r.stdout and old.exists()
    code, out = in_terminal(sandbox, b"n\n", DEV_CL9, "doctor", old, "--fix", "--yes")
    assert code == 1 and "not approved" in out and old.exists()

    # asked on a terminal, and under sudo
    code, out = in_terminal(sandbox, b"y\n", DEV_CL9, "doctor", old, "--fix", "--yes")
    new = Path("/home/cl9-cl9test-one/project")
    assert new.is_dir(), out
    assert not old.exists()
    r = by_sudo(sandbox, other)
    assert Path("/home/cl9-cl9test-two/project").is_dir(), r.stdout + r.stderr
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
    assert "as root" not in r.stdout and "isolation" not in r.stdout and "uncommitted changes" in r.stdout, r.stdout
    assert "cl9-cl9test-one" in (new / ".cl9/AGENTS.md").read_text()

    # the agent runs as that user, is recognised, and can be written to
    sandbox.cl9("start", cwd=new)
    end = time.time() + 15
    info = lambda: json.loads(sandbox.cl9("info", "--json", cwd=new).stdout)["master"]
    while info()["state"] != "started":
        assert time.time() < end, (info(), [tmux.capture(p["id"]) for p in tmux.panes()])
        time.sleep(0.1)
    assert info()["terminal"].startswith("tmux:%")
    assert subprocess.run(["ps", "-o", "user:32=", "-p", str(info()["pid"])], check=True, capture_output=True, text=True).stdout.strip() == "cl9-cl9test-one"
    sandbox.cl9("send", "hello", cwd=new)
    tmux.wait_for_text(tmux.panes()[0]["id"], "fake-claude: ok")
    assert sandbox.cl9("run", "--", "id", "-un", cwd=new).stdout.strip() == "cl9-cl9test-one"

    # what the agent writes into its git config runs as the agent, not as the operator
    hook = "id -un > /tmp/cl9test-who; false"
    as_user("cl9-cl9test-one", f"cd {new} && git config core.fsmonitor '{hook}'")
    sandbox.cl9("doctor", new, check=False)
    who = Path("/tmp/cl9test-who")
    assert not who.exists() or who.read_text().strip() == "cl9-cl9test-one"
    sudo("rm", "-f", who)
