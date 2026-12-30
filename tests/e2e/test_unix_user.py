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
from conftest import DEV_CL9, FAKE_CLAUDE, HERE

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


SETUP = ("migrate", "isolation", "unix-user")


def by_sudo(sandbox, project, *args, **env):
    """`sudo cl9 ...` in the project's folder; a migration does not ask then."""
    keep = [f"{k}={v}" for k, v in sandbox.env.items() if k.startswith(("CL9_", "FAKE_"))] + [f"{k}={v}" for k, v in env.items()]
    return sandbox.run(["sudo", "-n", "env", "-C", project, *keep, DEV_CL9, *(args or SETUP)], check=False)


def in_terminal(sandbox, answer, cwd, *argv, asked=b"do it?"):
    pid, fd = pty.fork()
    if not pid:
        os.chdir(cwd)
        os.execve(argv[0], [*map(str, argv)], sandbox.env)
    out, end = b"", time.time() + 60
    while time.time() < end:
        if select.select([fd], [], [], 0.2)[0]:
            try:
                out += os.read(fd, 4096)
            except OSError:
                break
            if answer and asked in out:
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
    assert r.returncode == 1 and "cl9 migrate isolation unix-user" in r.stdout and old.exists()
    r = sandbox.cl9(*SETUP, cwd=old, check=False)
    assert r.returncode == 1 and "useradd" in r.stdout and old.exists()
    code, out = in_terminal(sandbox, b"n\n", old, DEV_CL9, *SETUP)
    assert code == 1 and "not agreed" in out and old.exists()

    # asked on a terminal, and under sudo
    code, out = in_terminal(sandbox, b"y\n", old, DEV_CL9, *SETUP)
    assert code == 0, out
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
    assert "nothing to do" in sandbox.cl9(*SETUP, cwd=new).stdout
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


def test_there_and_back(sandbox, make):
    old = make("cl9test-back")
    (old / "private.txt").write_text("mine\n")
    (old / "private.txt").chmod(0o600)
    os.symlink("/etc/passwd", old / "link")
    sandbox.cl9("secrets", "set", "BEFORE", cwd=old, input="from before")
    uuid = tomllib.loads((old / ".cl9/project.toml").read_text())["uuid"]
    r = by_sudo(sandbox, old)
    new, user = Path("/home/cl9-cl9test-back/cl9test-back"), "cl9-cl9test-back"
    assert r.returncode == 0 and new.is_dir(), r.stdout + r.stderr
    assert as_user(user, f"touch {new}/theirs && mkdir {new}/sub && touch {new}/sub/theirs").returncode == 0
    # its secrets are its own, and the operator's cl9 reads and writes them as that user
    sandbox.cl9("secrets", "set", "AFTER", cwd=new, input="two\nlines")
    assert sandbox.cl9("secrets", "list", cwd=new).stdout.split() == ["AFTER", "BEFORE"]
    assert sandbox.cl9("secrets", "get", "AFTER", cwd=new).stdout == "two\nlines"
    assert sandbox.cl9("run", "--", "sh", "-c", 'printf "%s|%s" "$BEFORE" "$AFTER"', cwd=new).stdout == "from before|two\nlines"
    assert as_user(user, f"stat -c '%U %a' {new}/secrets {new}/secrets/BEFORE {new}/secrets/AFTER").stdout.split("\n")[:3] == [
        f"{user} 700", f"{user} 600", f"{user} 600"]

    back = sandbox.projects / "returned"
    way = ("migrate", "isolation", "none", "--to", str(back))
    r = sandbox.cl9(*way, cwd=new, check=False)  # nothing without approval
    assert r.returncode == 1 and "chown" in r.stdout and f"{user} stays" in r.stdout and new.is_dir() and not back.exists()
    code, out = in_terminal(sandbox, b"y\n", new, DEV_CL9, *way)
    assert code == 0, out

    assert back.is_dir() and not new.exists() and pwd.getpwnam(user)
    assert {p.owner() for p in (back, back / "private.txt", back / "theirs", back / "sub/theirs")} == {ME}
    assert {p.stat().st_gid for p in (back, back / "private.txt", back / "sub/theirs")} == {pwd.getpwnam(ME).pw_gid}
    assert (back / "private.txt").stat().st_mode & 0o777 == 0o600 and Path("/etc/passwd").owner() == "root"
    assert [(back / "secrets" / n).stat().st_mode & 0o777 for n in ("", "BEFORE", "AFTER")] == [0o700, 0o600, 0o600]
    acl = subprocess.run(["getfacl", "-R", "-P", "-p", str(back)], check=True, capture_output=True, text=True).stdout
    assert user not in acl and "default:" not in acl, acl
    manifest = tomllib.loads((back / ".cl9/project.toml").read_text())
    assert manifest["isolation"]["provider"] == "none" and manifest["uuid"] == uuid
    index = (sandbox.cl9_home / "index.toml").read_text()
    assert str(back) in index and str(new) not in index and not (back / ".cl9/migration.json").exists()
    assert sandbox.cl9("run", "--", "id", "-un", cwd=back).stdout.strip() == ME

    # and there again, with the same user
    r = by_sudo(sandbox, back)
    assert r.returncode == 0 and "useradd" not in r.stdout, r.stdout + r.stderr
    there = f"/home/{user}/returned"  # the folder keeps the name it has now
    assert Path(there).is_dir() and there in (sandbox.cl9_home / "index.toml").read_text()


def test_backup_of_a_project_with_its_own_user(sandbox, make):
    """restic, here the stand-in, runs as the project's user: it gets the secrets, and lock and record can be written."""
    old = make("cl9test-backup")
    shared = Path(sandbox.env["CL9_MISE"]).parent
    repos = shared / "restic"
    repos.mkdir()
    repos.chmod(0o777)  # the project's user writes there
    shutil.copy(HERE / "bin" / "fake-restic", shared / "fake-restic.py")
    (shared / "fake-restic.py").chmod(0o755)
    # sudo drops the environment, so the stand-in is told here where its repositories are
    (shared / "restic-standin").write_text(f'#!/bin/sh\nFAKE_RESTIC_DIR={repos} exec python3 {shared}/fake-restic.py "$@"\n')
    (shared / "restic-standin").chmod(0o755)
    sandbox.env["CL9_RESTIC"] = str(shared / "restic-standin")
    r = by_sudo(sandbox, old)
    new, user = Path("/home/cl9-cl9test-backup/cl9test-backup"), "cl9-cl9test-backup"
    assert r.returncode == 0 and new.is_dir(), r.stdout + r.stderr
    try:
        with (new / ".cl9/project.toml").open("a") as f:
            f.write('\n[backup]\nprovider = "restic"\nlocation = "/srv/nowhere"\n')
        sandbox.cl9("secrets", "set", "BACKUP_RESTIC_PASSWORD", cwd=new, input="the-password")
        sandbox.cl9("secrets", "set", "OTHER", cwd=new, input="for-work")
        assert as_user(user, f"mkdir -p ~/.claude/projects/{str(new).replace('/', '-')}/memory && "
                             f"echo noted > ~/.claude/projects/{str(new).replace('/', '-')}/memory/note.md").returncode == 0

        code, out = in_terminal(sandbox, b"y\n", new, DEV_CL9, "backup", "create", asked=b"back up?")
        assert code == 0 and "backed up" in out, out
        calls = [json.loads(ln) for ln in (repos / "calls").read_text().splitlines()]
        assert calls and all(c["env"]["RESTIC_PASSWORD"] == "the-password" and "OTHER" not in c["env"] for c in calls), calls
        sandbox.cl9("backup", "create", cwd=new)
        assert len(sandbox.cl9("backup", "list", cwd=new).stdout.splitlines()) == 2
        record = json.loads((new / ".cl9/local/backup.json").read_text())
        assert record["error"] == "" and record["done"]
        said = sandbox.cl9("doctor", new, check=False).stdout
        assert "no backup yet" not in said and "cannot back up" not in said, said
        # both may write them: the operator just did, and the project's user can
        assert as_user(user, f"test -w {new}/.cl9/local/backup.lock && test -w {new}/.cl9/local/backup.json && "
                             f"test ! -e {new}/.cl9/backup").returncode == 0

        target = f"/home/{user}/restored"
        r = sandbox.cl9("backup", "restore", "--to", target, cwd=new)
        assert "cl9 secrets set OTHER" in r.stdout, r.stdout + r.stderr
        there = as_user(user, f"stat -c '%U %a' {target} && cat {target}/.cl9/restored/notes/note.md {target}/.cl9/restored/secrets.txt")
        assert there.stdout.split("\n")[:2] == [f"{user} 700", "noted"] and "BACKUP_RESTIC_PASSWORD" in there.stdout, there.stdout + there.stderr

        mine = shared / "mine"  # the operator's: the project's user may look, not write
        mine.mkdir()
        mine.chmod(0o755)
        for to, says in ((mine, f"is not writable for {user}"), (mine / "new", f"{user} may not write there")):
            r = sandbox.cl9("backup", "restore", "--to", to, cwd=new, check=False)
            assert r.returncode == 1 and says in r.stderr and "new or empty" not in r.stderr, r.stdout + r.stderr
    finally:
        sudo("rm", "-rf", repos, check=False)  # what the project's user made there


def test_an_interrupted_migration_goes_on(sandbox, make):
    """`chown`, the last command of the way there and the first of the way back, fails once."""
    old = make("cl9test-half")
    broken = Path(sandbox.env["CL9_MISE"]).parent / "broken"
    broken.mkdir()
    (broken / "chown").write_text("#!/bin/sh\nexit 1\n")
    (broken / "chown").chmod(0o755)
    path = f"{broken}:{sandbox.env['PATH']}"
    new = Path("/home/cl9-cl9test-half/cl9test-half")

    r = by_sudo(sandbox, old, PATH=path)
    assert r.returncode == 1 and "has been moved" in r.stderr and new.is_dir() and not old.exists(), r.stdout + r.stderr
    assert (new / ".cl9/migration.json").exists()
    r = sandbox.cl9("agent", "start", cwd=new, check=False)
    assert r.returncode == 1 and "unfinished" in r.stderr
    r = by_sudo(sandbox, new)
    assert r.returncode == 0 and new.owner() == "cl9-cl9test-half", r.stdout + r.stderr
    assert not (new / ".cl9/migration.json").exists() and str(new) in (sandbox.cl9_home / "index.toml").read_text()

    back = sandbox.projects / "half-returned"
    way = ("migrate", "isolation", "none", "--to", str(back))
    r = by_sudo(sandbox, new, *way, PATH=path)
    assert r.returncode == 1 and new.is_dir() and not back.exists(), r.stdout + r.stderr
    r = by_sudo(sandbox, new, *way)
    assert r.returncode == 0 and back.owner() == ME and not (back / ".cl9/migration.json").exists(), r.stdout + r.stderr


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
        assert r.returncode == 0 and not p.exists(), r.stdout + r.stderr
    first, second = Path("/home/cl9-cl9test-same/cl9test-same"), Path(f"/home/{user}/cl9test-twin")
    assert first.owner() == "cl9-cl9test-same" and second.owner() == user
    assert as_user(user, f"ls {first}").returncode != 0

    f = first / ".cl9/project.toml"
    f.write_text(f.read_text().replace('"cl9test-same"', '"cl9test-renamed"', 1))
    r = by_sudo(sandbox, first)
    assert "nothing to do" in r.stdout and "useradd" not in r.stdout and first.is_dir(), r.stdout + r.stderr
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
            r = cl9(*SETUP, cwd=f"/home/{op}/{name}")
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
