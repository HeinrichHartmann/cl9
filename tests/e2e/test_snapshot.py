"""`cl9 snapshot` (ADR 0028) against the real restic and repositories in folders of the sandbox."""

import json
import os
import pty
import re
import select
import shutil
import subprocess
import time
import tomllib
from pathlib import Path

import pytest
from conftest import DEV_CL9, FAKE_SSH
from machines import Machine

from cl9 import env, resticignore


def restic_problem():
    """Why the restic that cl9 would call does not run, or nothing."""
    if not shutil.which(env.restic()):
        return "restic is not installed"
    r = subprocess.run([env.restic(), "version"], capture_output=True, text=True, check=False)
    if not r.returncode:
        return ""
    return f"restic on PATH does not run: {next(iter(r.stderr.strip().splitlines()), f'exit {r.returncode}')}"


PROBLEM = restic_problem()
pytestmark = [pytest.mark.real_restic, pytest.mark.skipif(bool(PROBLEM), reason=f"{PROBLEM}: `cl9 snapshot` is not run against it")]
PASSWORD = "correct-horse-battery-staple"


@pytest.fixture(autouse=True)
def cache(sandbox):
    for name in [n for n in sandbox.env if n.startswith(("RESTIC_", "AWS_", "SNAPSHOT_"))]:
        del sandbox.env[name]  # not the operator's
    sandbox.env["RESTIC_CACHE_DIR"] = str(sandbox.root / "restic-cache")  # not the operator's


def with_snapshot(sandbox, path, password=PASSWORD, more="", location=None):
    with (path / "cl9.toml").open("a") as f:
        f.write(f'\n[snapshot]\nprovider = "restic"\nlocation = "{location or sandbox.root / "backups"}"\n{more}')
    if password:
        sandbox.cl9("secrets", "set", "SNAPSHOT_RESTIC_PASSWORD", cwd=path, input=password)
    return path


def uuid_of(path):
    return tomllib.loads((path / "cl9.toml").read_text())["uuid"]


def tty(sandbox, cwd, args, answer=None, env=None):
    """`cl9 ARGS` on a terminal; each question (it ends with `]:`) or prompt is answered with `answer`. Exit code and output."""
    pid, fd = pty.fork()
    if not pid:
        os.chdir(cwd)
        os.execve(DEV_CL9, [str(DEV_CL9), *args], {**sandbox.env, **(env or {})})
    out, end, seen = b"", time.monotonic() + 120, 0
    while time.monotonic() < end:
        if not select.select([fd], [], [], 0.2)[0]:
            continue
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
        if answer is not None and (asked := len(re.findall(rb"\]: |not shown[^\n]*\): |password for repository: ", out))) > seen:
            time.sleep(0.1)
            os.write(fd, answer.encode() + b"\n")
            seen = asked
    os.close(fd)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), out.decode(errors="replace")


def first(sandbox, path):
    code, out = tty(sandbox, path, ["snapshot", "create"], "y")
    assert code == 0 and "the first snapshot" in out and "snapshot taken" in out and PASSWORD not in out, out
    return out


def ids(sandbox, path):
    return [ln.split()[0] for ln in sandbox.cl9("snapshot", "list", cwd=path).stdout.splitlines()]


def files(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


def test_first_run_second_run_list_check_restore(sandbox):
    p = sandbox.project("p")
    with_snapshot(sandbox, p)
    sandbox.cl9("secrets", "set", "OTHER", cwd=p, input="not-for-restic")
    for name in ("data.txt", "trash/x", "sub/trash/kept", "node_modules/m", "sub/.venv/v", ".cl9/local/scratch", "c/.cache", "dist/d",
                 "build/kept"):
        (p / name).parent.mkdir(parents=True, exist_ok=True)
        (p / name).write_text(name)
    (p / "c/CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55\n")
    for name in ("apps/web/node_modules/x", "scripts/build", "web/dist/kept"):
        (p / name).parent.mkdir(parents=True, exist_ok=True)
        (p / name).write_text(name)
    (p / ".resticignore").write_text("/nowhere\ntrash\n!build\n!web/dist\n!sub/trash\n")  # the last: as m0006's warning says
    (p / "build").mkdir(exist_ok=True)
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)  # excludes the cache folders, not those a `!` line keeps
    memory = Path(sandbox.env["CLAUDE_CONFIG_DIR"]) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(p)) / "memory"
    memory.mkdir(parents=True)
    (memory / "MEMORY.md").write_text("what I noted\n")

    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)  # nobody there to say yes
    assert r.returncode == 1 and "needs your yes" in r.stderr and not (sandbox.root / "backups" / uuid_of(p) / "config").exists()
    code, out = tty(sandbox, p, ["snapshot", "create"], "n")
    assert code == 1 and "nothing made" in out and not (sandbox.root / "backups" / uuid_of(p) / "config").exists(), out
    assert sandbox.cl9("snapshot", "list", cwd=p).stdout == ""
    assert "no snapshot yet" in sandbox.cl9("doctor", cwd=p, check=False).stdout

    sandbox.git(p, "branch", "dist")
    sandbox.git(p, "branch", "build/x")
    first(sandbox, p)
    assert not (p / ".cl9/snapshot").exists()
    (p / "data.txt").write_text("changed, not committed\n")
    r = sandbox.cl9("snapshot", "create", cwd=p)  # no question any more
    assert "snapshot taken" in r.stdout and "files: " in r.stdout and PASSWORD not in r.stdout + r.stderr
    assert len(ids(sandbox, p)) == 2
    assert "no errors were found" in sandbox.cl9("snapshot", "check", cwd=p).stdout
    assert not [ln for ln in sandbox.cl9("doctor", cwd=p, check=False).stdout.splitlines() if " snapshot " in ln]
    record = (p / ".cl9/local/snapshot.json").read_text()
    assert PASSWORD not in record and json.loads(record)["error"] == ""

    out = sandbox.root / "out"
    r = sandbox.cl9("snapshot", "restore", "--to", out, cwd=p)
    assert (out / "data.txt").read_text() == "changed, not committed\n"
    there = files(out)
    assert {".git/HEAD", "cl9.toml", ".cl9/restored/conversation/memory/MEMORY.md", ".cl9/restored/harness.json", "secrets/OTHER"} <= there
    gone = {"trash/x", ".cl9/local", ".cl9/snapshot", "c/.cache", "node_modules/m", "sub/.venv/v", "dist/d",
            "apps/web/node_modules/x"}
    assert not there & gone, there & gone
    # what is kept, a file that is merely called like a cache, and git's branches
    assert {"sub/trash/kept", "build/kept", "web/dist/kept", "scripts/build", ".git/refs/heads/dist", ".git/refs/heads/build/x"} <= there
    assert (out / "secrets/OTHER").read_text() == "not-for-restic" and (out / "secrets/OTHER").stat().st_mode & 0o777 == 0o600
    assert str(out / "secrets") in r.stdout and str(out / ".cl9/restored/conversation") in r.stdout and "not registered" in r.stdout
    assert str(out) not in sandbox.cl9("registry", "list").stdout
    old = sandbox.root / "old"
    sandbox.cl9("snapshot", "restore", ids(sandbox, p)[0], "--to", old, cwd=p)
    assert (old / "data.txt").read_text() == "data.txt"

    for taken in (out, p, p / "data.txt"):
        r = sandbox.cl9("snapshot", "restore", "--to", taken, cwd=p, check=False)
        assert r.returncode == 1 and ("not a new or empty folder" in r.stderr or "nested cl9 projects" in r.stderr), r.stderr
    assert (p / "data.txt").read_text() == "changed, not committed\n"

    assert len(sandbox.cl9("snapshot", "restic", "snapshots", "--json", cwd=p).stdout) > 2
    r = sandbox.cl9("snapshot", "restic", "nonsense", cwd=p, check=False)
    assert r.returncode == 1 and "unknown command" in r.stderr


@pytest.mark.parametrize("lines", ["node_modules\ndist\n!web/dist\n", "web/dist\nnode_modules/*\n/dist\n",
                                   "dist\n!dist\nweb/node_modules\n",
                                   "build/*\nnode_modules/*\ndist/*\n!web/dist\n", "trash\n!sub/trash\nbuild/*\n"])
def test_cl9_matches_as_restic_does(sandbox, lines):
    """What cl9 takes a `.resticignore` to leave out is what restic leaves out: drift between the two shows here."""
    p = sandbox.project("p")
    with_snapshot(sandbox, p)
    names = ["node_modules/1", "a/node_modules/2", "a/b/c/node_modules/3", "web/node_modules/4", "web/dist/5", "other/web/dist/6",
             "docs/dist/7", "dist/8", "a/keep.txt",
             "build/9", "a/build/10", "scripts/build", "trash/11", "sub/trash/12"]
    for name in names:
        (p / "tree" / name).parent.mkdir(parents=True, exist_ok=True)
        (p / "tree" / name).write_text(name)
    (p / ".resticignore").write_text(lines)
    excluded = resticignore.excluder(p)
    wanted = {n for n in names if not excluded(("tree", *n.split("/")))}
    code, out = tty(sandbox, p, ["snapshot", "create", "--force"], "y")
    assert code == 0, out
    sandbox.cl9("snapshot", "restore", "--to", sandbox.root / "out", cwd=p)
    there = sandbox.root / "out/tree"
    assert {f.relative_to(there).as_posix() for f in there.rglob("*") if f.is_file()} == wanted
    assert "a/keep.txt" in wanted and len(wanted) < len(names)
    assert "scripts/build" in wanted  # a file that `build/*` leaves


def test_a_folder_with_a_name_like_a_pattern(sandbox):
    p = sandbox.project("p[1]*")
    with_snapshot(sandbox, p)
    (p / "keep").write_text("k")
    first(sandbox, p)
    sandbox.cl9("snapshot", "restore", "--to", sandbox.root / "out", cwd=p)
    assert (sandbox.root / "out/keep").exists() and (sandbox.root / "out/secrets/SNAPSHOT_RESTIC_PASSWORD").exists()


def test_the_project_is_gone(sandbox):
    """Location with uuid and the password bring it back, with uncommitted work, tickets and the notes; another password fails."""
    p = sandbox.project("p", tasks_provider="beads")
    with_snapshot(sandbox, p)
    sandbox.run([sandbox.bd, "create", "remember this", "--json"], cwd=p)
    (p / "draft.txt").write_text("not committed\n")
    memory = Path(sandbox.env["CLAUDE_CONFIG_DIR"]) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(p)) / "memory"
    memory.mkdir(parents=True)
    (memory / "note.md").write_text("noted\n")
    first(sandbox, p)
    source = f"{sandbox.root}/backups/{uuid_of(p)}"
    shutil.move(p, sandbox.root / "gone")  # the project is no more
    shutil.rmtree(memory)

    out = sandbox.root / "back"
    args = ["snapshot", "restore", "--from", source, "--to", out]
    r = sandbox.cl9(*args, cwd=sandbox.root, check=False)
    assert r.returncode == 1 and "set RESTIC_PASSWORD_COMMAND or RESTIC_PASSWORD_FILE" in r.stderr and not out.exists()
    r = sandbox.cl9(*args, cwd=sandbox.root, env={"SNAPSHOT_RESTIC_PASSWORD": "wrong"}, check=False)
    assert r.returncode == 1 and "wrong password" in r.stderr.lower() and not (out / "draft.txt").exists(), r.stderr
    shutil.rmtree(out, ignore_errors=True)
    code, said = tty(sandbox, sandbox.root, [str(a) for a in args], PASSWORD)  # asked, and not shown
    assert code == 0 and PASSWORD not in said, said
    assert (out / "draft.txt").read_text() == "not committed\n" and (out / ".cl9/restored/conversation/memory/note.md").read_text() == "noted\n"
    assert "remember this" in (out / ".beads/issues.jsonl").read_text() and "the secrets are in" in said
    assert "remember this" in (out / ".cl9/restored/tickets.jsonl").read_text() and "tickets.jsonl" in said
    sandbox.cl9("snapshot", "restore", "--from", source, "--to", sandbox.root / "again", cwd=sandbox.root,
                env={"SNAPSHOT_RESTIC_PASSWORD": PASSWORD})
    assert (sandbox.root / "again/draft.txt").exists()


@pytest.mark.real_bd
def test_tickets_written_during_the_snapshot(sandbox):
    """A copy of beads' database taken during writes may not open (seen here), so the export has to bring all of it back."""
    sandbox.use_real_bd()
    p = sandbox.project("p", tasks_provider="beads")
    with_snapshot(sandbox, p)
    for i in range(5):
        sandbox.run(["bd", "create", f"before {i}"], cwd=p)
    first(sandbox, p)
    stop = sandbox.root / "stop"
    loop = 'i=0; while [ ! -e "$1" ]; do i=$((i+1)); bd create "during $i" >/dev/null; [ $((i % 3)) != 0 ] || bd gc --force --skip-decay >/dev/null; done'
    for n in range(3):
        stop.unlink(missing_ok=True)
        writer = subprocess.Popen(["sh", "-c", loop, "sh", str(stop)], cwd=p, env=sandbox.env)
        try:
            time.sleep(2)
            r = sandbox.cl9("snapshot", "create", cwd=p)
        finally:
            stop.touch()
            writer.wait(60)
        assert "snapshot taken" in r.stdout
        out = sandbox.root / f"out{n}"
        sandbox.cl9("snapshot", "restore", "--to", out, cwd=p)
        exported = [json.loads(ln) for ln in (out / ".cl9/restored/tickets.jsonl").read_text().splitlines()]
        assert sum(i["title"].startswith("before") for i in exported) == 5
        bd = ["bd", "list", "--all", "-n", "0", "--json"]
        if sandbox.run(bd, cwd=out, check=False).returncode:  # what README says to do then
            (out / ".beads/embeddeddolt").rename(out / ".beads/damaged")
            sandbox.run(["bd", "bootstrap", "--yes"], cwd=out)
            sandbox.run(["bd", "import", ".cl9/restored/tickets.jsonl"], cwd=out)
        there = json.loads(sandbox.run(bd, cwd=out).stdout)
        assert {i["title"] for i in there} >= {i["title"] for i in exported if i.get("title", "").startswith(("before", "during"))}


def test_what_is_missing_is_named(sandbox):
    p = sandbox.project("p")
    with (p / "cl9.toml").open("a") as f:
        f.write('\n[snapshot]\nprovider = "restic"\nlocation = "s3:http://127.0.0.1:1/bucket"\n')
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY" in r.stderr, r.stderr
    assert "SNAPSHOT_" not in sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert not (p / ".cl9/local/snapshot.json").exists()
    text = (p / "cl9.toml").read_text()
    (p / "cl9.toml").write_text(text.replace("s3:http://127.0.0.1:1/bucket", "b2:bucket"))
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "full restic URL" in r.stderr
    assert "full restic URL" in sandbox.cl9("doctor", cwd=p, check=False).stdout


def test_the_password_from_outside(sandbox):
    """A project with no secret of its own: the caller's file and command open the repository."""
    p = sandbox.project("p")
    with_snapshot(sandbox, p, password="")
    (sandbox.root / "password").write_text(PASSWORD)
    sandbox.cl9("snapshot", "create", "--yes", cwd=p, env={"RESTIC_PASSWORD_FILE": str(sandbox.root / "password")})
    command = {"RESTIC_PASSWORD_COMMAND": f"cat {sandbox.root / 'password'}"}
    assert len(sandbox.cl9("snapshot", "list", cwd=p, env=command).stdout.splitlines()) == 1
    assert "no errors were found" in sandbox.cl9("snapshot", "check", cwd=p, env=command).stdout
    code, out = tty(sandbox, p, ["snapshot", "check"], PASSWORD)  # restic asks itself
    assert code == 0 and "no errors were found" in out, out


def test_a_wrong_password_and_no_repository_are_told_apart(sandbox):
    p = sandbox.project("p")
    with_snapshot(sandbox, p)
    first(sandbox, p)
    sandbox.cl9("secrets", "set", "SNAPSHOT_RESTIC_PASSWORD", cwd=p, input="another")
    code, out = tty(sandbox, p, ["snapshot", "create"], "y")
    assert code == 1 and "wrong password" in out and "no repository yet" not in out, out
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert "the last snapshot failed" in r.stdout and "wrong password" in r.stdout
    if os.geteuid():  # root may read it anyway. Not reached: the repository cannot be looked at
        closed = sandbox.root / "closed"
        closed.mkdir(mode=0)
        text = (p / "cl9.toml").read_text()
        (p / "cl9.toml").write_text(text.replace(str(sandbox.root / "backups"), str(closed)))
        code, out = tty(sandbox, p, ["snapshot", "create"], "y")
        closed.chmod(0o700)
        assert code == 1 and "restic failed" in out and "no repository yet" not in out and not list(closed.iterdir()), out


def test_drop(sandbox):
    p = sandbox.project("p")
    with_snapshot(sandbox, p)
    first(sandbox, p)
    for n in ("two", "three"):
        (p / n).write_bytes(os.urandom(100_000))
        sandbox.cl9("snapshot", "create", cwd=p)
    one, two, three = ids(sandbox, p)
    r = sandbox.cl9("snapshot", "drop", two, cwd=p, check=False)
    assert r.returncode == 1 and "terminal" in r.stderr
    for wrong in ("latest", "all", "", "zz"):
        code, out = tty(sandbox, p, ["snapshot", "drop", wrong], "y")
        assert code == 1 and "is no ID" in out, out
    absent = next(c for c in "0123456789abcdef" if not any(i.startswith(c * 8) for i in (one, two, three))) * 8
    code, out = tty(sandbox, p, ["snapshot", "drop", absent], "y")
    assert code == 1 and "no snapshot begins with" in out, out
    code, out = tty(sandbox, p, ["snapshot", "drop", two], "n")
    assert code != 0 and ids(sandbox, p) == [one, two, three], out
    code, out = tty(sandbox, p, ["snapshot", "drop", two[:6]], "y")
    assert code == 0 and "KiB" in out and "last snapshot" not in out and ids(sandbox, p) == [one, three], out
    for n, snapshot in enumerate((one, three)):
        sandbox.cl9("snapshot", "restore", snapshot, "--to", sandbox.root / f"out{n}", cwd=p)
    assert (sandbox.root / "out1/two").stat().st_size == 100_000
    sandbox.cl9("snapshot", "check", cwd=p)
    tty(sandbox, p, ["snapshot", "drop", one], "y")
    code, out = tty(sandbox, p, ["snapshot", "drop", three], "y")
    assert code == 0 and "last snapshot" in out and ids(sandbox, p) == [], out


def test_in_migration(sandbox):
    p = sandbox.project("p")
    with_snapshot(sandbox, p)
    (p / ".cl9/migration.json").write_text('{"what": "tasks", "target": "github"}')
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "in migration" in r.stderr


def test_on_another_machine_and_under_broadcast(sandbox):
    server = Machine(sandbox, "server")
    venus = server.project("venus")
    with_snapshot(sandbox, venus)
    sandbox.cl9("registry", "import", "ssh://server", "--yes")
    r = sandbox.cl9("broadcast", "-p", "venus", "--yes", "snapshot", "create", check=False)
    assert r.returncode == 1 and "needs your yes" in r.stdout + r.stderr
    # From a terminal cl9 first asks for the version there without BatchMode, so that ssh may ask; the fake takes that for a
    # mistake, so this one answers it
    probe = sandbox.root / "ssh-on-a-terminal"
    probe.write_text(f'#!/bin/sh\ncase "$*" in *"--local --version") echo "cl9, version 0"; exit 0 ;; esac\nexec {FAKE_SSH} "$@"\n')
    probe.chmod(0o755)
    on_a_terminal = {"CL9_SSH": str(probe)}
    code, out = tty(sandbox, sandbox.root, ["-p", "venus", "snapshot", "create"], "y", env=on_a_terminal)
    assert code == 0 and "snapshot taken" in out, out
    r = sandbox.cl9("broadcast", "-p", "venus", "snapshot", "list")
    assert re.search(r"venus\| [0-9a-f]{8} ", r.stdout), r.stdout
    assert "no errors" in sandbox.cl9("broadcast", "-p", "venus", "snapshot", "check").stdout
    code, out = tty(sandbox, sandbox.root, ["-p", "venus", "snapshot", "drop", ids(sandbox, venus)[0]], "y",
                    env=on_a_terminal)
    assert code == 0 and "last snapshot" in out, out
    r = sandbox.cl9("-p", "venus", "snapshot", "restore", "--from", "/x/y", "--to", "z", check=False)
    assert r.returncode != 0 and "no -p" in r.stderr


def test_links_and_modes(sandbox):
    p = sandbox.project("p")
    with_snapshot(sandbox, p)
    (p / "data/secrets").mkdir(parents=True)
    (p / "data/secrets/content").write_text("content")
    outside = sandbox.root / "outside"
    outside.mkdir()
    (p / ".cl9/restored").symlink_to(outside)
    p.chmod(0o700)
    first(sandbox, p)
    out = sandbox.root / "out"
    sandbox.cl9("snapshot", "restore", "--to", out, cwd=p)
    there = files(out)
    assert {"data/secrets/content", ".cl9/restored/harness.json"} <= there
    assert not (out / ".cl9/restored").is_symlink() and not list(outside.iterdir())
    assert out.stat().st_mode & 0o777 == 0o700


@pytest.mark.skipif(not os.geteuid(), reason="root reads every file")
def test_an_unreadable_file_makes_the_snapshot_incomplete(sandbox):
    p = sandbox.project("p")
    with_snapshot(sandbox, p)
    (p / "closed").write_text("x")
    first(sandbox, p)
    (p / "closed").chmod(0)
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    (p / "closed").chmod(0o644)
    assert r.returncode == 1 and "not whole" in r.stderr and "marked as incomplete" in r.stderr, r.stderr
    lines = sandbox.cl9("snapshot", "list", cwd=p).stdout.splitlines()
    assert ["incomplete" in ln for ln in lines] == [False, True], lines
    r = sandbox.cl9("snapshot", "restore", "--to", sandbox.root / "out", cwd=p)
    assert r.stderr.count("is incomplete") == 2
    r = sandbox.cl9("snapshot", "restore", "--from", f"{sandbox.root}/backups/{uuid_of(p)}", "--to", sandbox.root / "from",
                    cwd=sandbox.root, env={"SNAPSHOT_RESTIC_PASSWORD": PASSWORD})
    assert r.stderr.count("is incomplete") == 2
