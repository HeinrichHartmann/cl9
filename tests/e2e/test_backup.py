"""`cl9 backup` (ADR 0028) against the real restic and repositories in folders of the sandbox."""

import json
import os
import pty
import re
import select
import shutil
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path

import pytest
from conftest import DEV_CL9, FAKE_SSH
from machines import Machine



def find_restic():
    """A restic that runs, or "". One on PATH may be a mise shim with no version selected: then the one mise has installed."""
    for ask in (["restic", "version"], ["mise", "which", "restic", "--tool", "restic@latest"]):
        if not shutil.which(ask[0]):
            continue
        r = subprocess.run(ask, cwd=tempfile.gettempdir(), capture_output=True, text=True, check=False)
        if not r.returncode:
            return shutil.which("restic") if ask[0] == "restic" else r.stdout.strip()
    return ""


RESTIC = find_restic()
pytestmark = [pytest.mark.slow,
              pytest.mark.skipif(not RESTIC, reason="no restic that runs (not on PATH, none installed by mise): `cl9 backup` is not run against it")]
PASSWORD = "correct-horse-battery-staple"


@pytest.fixture(autouse=True)
def cache(sandbox):
    sandbox.env["CL9_RESTIC"] = RESTIC
    sandbox.env["RESTIC_CACHE_DIR"] = str(sandbox.root / "restic-cache")  # not the operator's


def with_backup(sandbox, path, password=PASSWORD, more="", location=None):
    with (path / ".cl9/project.toml").open("a") as f:
        f.write(f'\n[backup]\nprovider = "restic"\nlocation = "{location or sandbox.root / "backups"}"\n{more}')
    if password:
        sandbox.cl9("secrets", "set", "BACKUP_RESTIC_PASSWORD", cwd=path, input=password)
    return path


def uuid_of(path):
    return tomllib.loads((path / ".cl9/project.toml").read_text())["uuid"]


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
        if answer is not None and (asked := len(re.findall(rb"\]: |not shown[^\n]*\): ", out))) > seen:
            time.sleep(0.1)
            os.write(fd, answer.encode() + b"\n")
            seen = asked
    os.close(fd)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), out.decode(errors="replace")


def first(sandbox, path):
    code, out = tty(sandbox, path, ["backup", "create"], "y")
    assert code == 0 and "the first backup" in out and "backed up" in out and PASSWORD not in out, out
    return out


def ids(sandbox, path):
    return [ln.split()[0] for ln in sandbox.cl9("backup", "list", cwd=path).stdout.splitlines()]


def files(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


def test_first_run_second_run_list_check_restore(sandbox):
    p = sandbox.project("p")
    with_backup(sandbox, p, more='exclude = ["trash"]\n')
    sandbox.cl9("secrets", "set", "OTHER", cwd=p, input="not-for-restic")
    for name in ("data.txt", "trash/x", "sub/trash/kept", "node_modules/m", "sub/.venv/v", ".cl9/local/scratch", "c/.cache"):
        (p / name).parent.mkdir(parents=True, exist_ok=True)
        (p / name).write_text(name)
    (p / "c/CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55\n")
    memory = Path(sandbox.env["CLAUDE_CONFIG_DIR"]) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(p)) / "memory"
    memory.mkdir(parents=True)
    (memory / "MEMORY.md").write_text("what I noted\n")

    r = sandbox.cl9("backup", "create", cwd=p, check=False)  # nobody there to say yes
    assert r.returncode == 1 and "needs your yes" in r.stderr and not (sandbox.root / "backups" / uuid_of(p) / "config").exists()
    code, out = tty(sandbox, p, ["backup", "create"], "n")
    assert code == 1 and "nothing made" in out and not (sandbox.root / "backups" / uuid_of(p) / "config").exists(), out
    assert sandbox.cl9("backup", "list", cwd=p).stdout == ""
    assert "no backup yet" in sandbox.cl9("doctor", cwd=p, check=False).stdout

    first(sandbox, p)
    assert not (p / ".cl9/backup").exists()
    (p / "data.txt").write_text("changed, not committed\n")
    r = sandbox.cl9("backup", "create", cwd=p)  # no question any more
    assert "backed up" in r.stdout and PASSWORD not in r.stdout + r.stderr
    assert len(ids(sandbox, p)) == 2
    assert "no errors were found" in sandbox.cl9("backup", "check", cwd=p).stdout
    assert not [ln for ln in sandbox.cl9("doctor", cwd=p, check=False).stdout.splitlines() if " backup " in ln]
    record = (p / ".cl9/local/backup.json").read_text()
    assert PASSWORD not in record and json.loads(record)["error"] == ""

    out = sandbox.root / "out"
    r = sandbox.cl9("backup", "restore", "--to", out, cwd=p)
    assert (out / "data.txt").read_text() == "changed, not committed\n" and (out / "sub/trash/kept").exists()
    there = files(out)
    assert {".git/HEAD", ".cl9/project.toml", ".cl9/restored/notes/MEMORY.md", ".cl9/restored/secrets.txt"} <= there
    assert not there & {"secrets", "trash", "node_modules", "sub/.venv", ".cl9/local", ".cl9/backup", "c/.cache"}, there
    assert (out / ".cl9/restored/secrets.txt").read_text() == "BACKUP_RESTIC_PASSWORD\nOTHER\n"
    assert "cl9 secrets set OTHER" in r.stdout and str(out / ".cl9/restored/notes") in r.stdout and "not registered" in r.stdout
    assert str(out) not in sandbox.cl9("registry", "list").stdout
    old = sandbox.root / "old"
    sandbox.cl9("backup", "restore", ids(sandbox, p)[0], "--to", old, cwd=p)
    assert (old / "data.txt").read_text() == "data.txt"

    for taken in (out, p, p / "data.txt"):
        r = sandbox.cl9("backup", "restore", "--to", taken, cwd=p, check=False)
        assert r.returncode == 1 and "not a new or empty folder" in r.stderr, r.stderr
    assert (p / "data.txt").read_text() == "changed, not committed\n"

    assert len(sandbox.cl9("backup", "restic", "snapshots", "--json", cwd=p).stdout) > 2
    r = sandbox.cl9("backup", "restic", "nonsense", cwd=p, check=False)
    assert r.returncode == 1 and "unknown command" in r.stderr


def test_a_folder_with_a_name_like_a_pattern(sandbox):
    p = sandbox.project("p[1]*")
    with_backup(sandbox, p)
    (p / "keep").write_text("k")
    first(sandbox, p)
    sandbox.cl9("backup", "restore", "--to", sandbox.root / "out", cwd=p)
    assert (sandbox.root / "out/keep").exists() and not (sandbox.root / "out/secrets").exists()


def test_the_project_is_gone(sandbox):
    """Location with uuid and the password bring it back, with uncommitted work, tickets and the notes; another password fails."""
    p = sandbox.project("p", tasks_provider="beads")
    with_backup(sandbox, p)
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
    args = ["backup", "restore", "--from", source, "--to", out]
    r = sandbox.cl9(*args, cwd=sandbox.root, check=False)
    assert r.returncode == 1 and "set BACKUP_RESTIC_PASSWORD" in r.stderr and not out.exists()
    r = sandbox.cl9(*args, cwd=sandbox.root, env={"BACKUP_RESTIC_PASSWORD": "wrong"}, check=False)
    assert r.returncode == 1 and "wrong password" in r.stderr.lower() and not (out / "draft.txt").exists(), r.stderr
    shutil.rmtree(out, ignore_errors=True)
    code, said = tty(sandbox, sandbox.root, [str(a) for a in args], PASSWORD)  # asked, and not shown
    assert code == 0 and PASSWORD not in said, said
    assert (out / "draft.txt").read_text() == "not committed\n" and (out / ".cl9/restored/notes/note.md").read_text() == "noted\n"
    assert "remember this" in (out / ".beads/issues.jsonl").read_text() and "BACKUP_RESTIC_PASSWORD" in said
    assert "remember this" in (out / ".cl9/restored/tickets.jsonl").read_text() and "tickets.jsonl" in said
    sandbox.cl9("backup", "restore", "--from", source, "--to", sandbox.root / "again", cwd=sandbox.root,
                env={"BACKUP_RESTIC_PASSWORD": PASSWORD})
    assert (sandbox.root / "again/draft.txt").exists()


@pytest.mark.real_bd
def test_tickets_written_during_the_backup(sandbox):
    """A copy of beads' database taken during writes may not open (seen here), so the export has to bring all of it back."""
    sandbox.use_real_bd()
    p = sandbox.project("p", tasks_provider="beads")
    with_backup(sandbox, p)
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
            r = sandbox.cl9("backup", "create", cwd=p)
        finally:
            stop.touch()
            writer.wait(60)
        assert "backed up" in r.stdout
        out = sandbox.root / f"out{n}"
        sandbox.cl9("backup", "restore", "--to", out, cwd=p)
        exported = [json.loads(ln) for ln in (out / ".cl9/restored/tickets.jsonl").read_text().splitlines()]
        assert sum(i["title"].startswith("before") for i in exported) == 5
        bd = ["bd", "list", "--all", "-n", "0", "--json"]
        if sandbox.run(bd, cwd=out, check=False).returncode:  # what README says to do then
            (out / ".beads/embeddeddolt").rename(out / ".beads/damaged")
            sandbox.run(["bd", "bootstrap", "--yes"], cwd=out)
            sandbox.run(["bd", "import", ".cl9/restored/tickets.jsonl"], cwd=out)
        there = json.loads(sandbox.run(bd, cwd=out).stdout)
        assert {i["title"] for i in there} >= {i["title"] for i in exported if i.get("title", "").startswith(("before", "during"))}


def test_what_is_missing_is_named_at_once(sandbox):
    p = sandbox.project("p")
    with (p / ".cl9/project.toml").open("a") as f:
        f.write('\n[backup]\nprovider = "restic"\nlocation = "s3:http://127.0.0.1:1/bucket"\n')
    wanted = [f"cl9 -p p secrets set BACKUP_{n}" for n in ("RESTIC_PASSWORD", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")]
    for args in (("backup", "create"), ("doctor",)):
        r = sandbox.cl9(*args, cwd=p, check=False)
        assert r.returncode == 1 and all(w in r.stdout + r.stderr for w in wanted), r.stdout + r.stderr
    assert not (p / ".cl9/local/backup.json").exists()
    text = (p / ".cl9/project.toml").read_text()
    (p / ".cl9/project.toml").write_text(text.replace('[secrets]\nprovider = "envdir"', '[secrets]\nprovider = "none"')
                                         .replace("s3:http://127.0.0.1:1/bucket", "b2:bucket"))
    r = sandbox.cl9("backup", "create", cwd=p, env={"BACKUP_RESTIC_PASSWORD": "x"}, check=False)
    assert r.returncode == 1 and 'provider = "envdir"' in r.stderr and "full restic URL" in r.stderr and "BACKUP_RESTIC_PASSWORD" in r.stderr
    assert "full restic URL" in sandbox.cl9("doctor", cwd=p, check=False).stdout


def test_a_wrong_password_and_no_repository_are_told_apart(sandbox):
    p = sandbox.project("p")
    with_backup(sandbox, p)
    first(sandbox, p)
    sandbox.cl9("secrets", "set", "BACKUP_RESTIC_PASSWORD", cwd=p, input="another")
    code, out = tty(sandbox, p, ["backup", "create"], "y")
    assert code == 1 and "wrong password" in out and "no repository yet" not in out, out
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert "the last backup failed" in r.stdout and "wrong password" in r.stdout
    if os.geteuid():  # root may read it anyway. Not reached: the repository cannot be looked at
        closed = sandbox.root / "closed"
        closed.mkdir(mode=0)
        text = (p / ".cl9/project.toml").read_text()
        (p / ".cl9/project.toml").write_text(text.replace(str(sandbox.root / "backups"), str(closed)))
        code, out = tty(sandbox, p, ["backup", "create"], "y")
        closed.chmod(0o700)
        assert code == 1 and "restic failed" in out and "no repository yet" not in out and not list(closed.iterdir()), out


def test_drop(sandbox):
    p = sandbox.project("p")
    with_backup(sandbox, p)
    first(sandbox, p)
    for n in ("two", "three"):
        (p / n).write_bytes(os.urandom(100_000))
        sandbox.cl9("backup", "create", cwd=p)
    one, two, three = ids(sandbox, p)
    r = sandbox.cl9("backup", "drop", two, cwd=p, check=False)
    assert r.returncode == 1 and "terminal" in r.stderr
    for wrong in ("latest", "all", "", "zz"):
        code, out = tty(sandbox, p, ["backup", "drop", wrong], "y")
        assert code == 1 and "is no ID" in out, out
    absent = next(c for c in "0123456789abcdef" if not any(i.startswith(c * 8) for i in (one, two, three))) * 8
    code, out = tty(sandbox, p, ["backup", "drop", absent], "y")
    assert code == 1 and "no snapshot begins with" in out, out
    code, out = tty(sandbox, p, ["backup", "drop", two], "n")
    assert code != 0 and ids(sandbox, p) == [one, two, three], out
    code, out = tty(sandbox, p, ["backup", "drop", two[:6]], "y")
    assert code == 0 and "KiB" in out and "last snapshot" not in out and ids(sandbox, p) == [one, three], out
    for n, snapshot in enumerate((one, three)):
        sandbox.cl9("backup", "restore", snapshot, "--to", sandbox.root / f"out{n}", cwd=p)
    assert (sandbox.root / "out1/two").stat().st_size == 100_000
    sandbox.cl9("backup", "check", cwd=p)
    tty(sandbox, p, ["backup", "drop", one], "y")
    code, out = tty(sandbox, p, ["backup", "drop", three], "y")
    assert code == 0 and "last snapshot" in out and ids(sandbox, p) == [], out


def test_in_migration(sandbox):
    p = sandbox.project("p")
    with_backup(sandbox, p)
    (p / ".cl9/migration.json").write_text('{"what": "tasks", "target": "github"}')
    r = sandbox.cl9("backup", "create", cwd=p, check=False)
    assert r.returncode == 1 and "in migration" in r.stderr


def test_on_another_machine_and_under_broadcast(sandbox):
    server = Machine(sandbox, "server")
    venus = server.project("venus")
    with_backup(sandbox, venus)
    sandbox.cl9("registry", "import", "ssh://server", "--yes")
    r = sandbox.cl9("broadcast", "-p", "venus", "--yes", "backup", "create", check=False)
    assert r.returncode == 1 and "needs your yes" in r.stdout + r.stderr
    # From a terminal cl9 first asks for the version there without BatchMode, so that ssh may ask; the fake takes that for a
    # mistake, so this one answers it
    probe = sandbox.root / "ssh-on-a-terminal"
    probe.write_text(f'#!/bin/sh\ncase "$*" in *"--local --version") echo "cl9, version 0"; exit 0 ;; esac\nexec {FAKE_SSH} "$@"\n')
    probe.chmod(0o755)
    on_a_terminal = {"CL9_SSH": str(probe)}
    code, out = tty(sandbox, sandbox.root, ["-p", "venus", "backup", "create"], "y", env=on_a_terminal)
    assert code == 0 and "backed up" in out, out
    r = sandbox.cl9("broadcast", "-p", "venus", "backup", "list")
    assert re.search(r"venus\| [0-9a-f]{8} ", r.stdout), r.stdout
    assert "no errors" in sandbox.cl9("broadcast", "-p", "venus", "backup", "check").stdout
    code, out = tty(sandbox, sandbox.root, ["-p", "venus", "backup", "drop", ids(sandbox, venus)[0]], "y",
                    env=on_a_terminal)
    assert code == 0 and "last snapshot" in out, out
    r = sandbox.cl9("-p", "venus", "backup", "restore", "--from", "/x/y", "--to", "z", check=False)
    assert r.returncode != 0 and "no -p" in r.stderr


def test_links_modes_and_projects_inside(sandbox):
    p = sandbox.project("p")
    with_backup(sandbox, p)
    (p / "sub/inner").mkdir(parents=True)
    sandbox.cl9("init", p / "sub/inner", "-t", "development", "--tasks", "none")
    (p / "sub/inner/secrets/KEY").write_text("of-the-inner-project")
    (p / "sub/inner/.cl9/local/state").write_text("local")
    (p / "data/secrets").mkdir(parents=True)
    (p / "data/secrets/content").write_text("content")
    outside = sandbox.root / "outside"
    outside.mkdir()
    (p / ".cl9/restored").symlink_to(outside)
    p.chmod(0o700)
    first(sandbox, p)
    out = sandbox.root / "out"
    sandbox.cl9("backup", "restore", "--to", out, cwd=p)
    there = files(out)
    assert {"data/secrets/content", "sub/inner/.cl9/project.toml", ".cl9/restored/secrets.txt"} <= there
    assert not there & {"sub/inner/secrets", "sub/inner/.cl9/local"}, there
    assert not (out / ".cl9/restored").is_symlink() and not list(outside.iterdir())
    assert out.stat().st_mode & 0o777 == 0o700


@pytest.mark.skipif(not os.geteuid(), reason="root reads every file")
def test_an_unreadable_file_makes_the_snapshot_incomplete(sandbox):
    p = sandbox.project("p")
    with_backup(sandbox, p)
    (p / "closed").write_text("x")
    first(sandbox, p)
    (p / "closed").chmod(0)
    r = sandbox.cl9("backup", "create", cwd=p, check=False)
    (p / "closed").chmod(0o644)
    assert r.returncode == 1 and "not whole" in r.stderr and "marked as incomplete" in r.stderr, r.stderr
    lines = sandbox.cl9("backup", "list", cwd=p).stdout.splitlines()
    assert ["incomplete" in ln for ln in lines] == [False, True], lines
    r = sandbox.cl9("backup", "restore", "--to", sandbox.root / "out", cwd=p)
    assert r.stderr.count("is incomplete") == 2
    r = sandbox.cl9("backup", "restore", "--from", f"{sandbox.root}/backups/{uuid_of(p)}", "--to", sandbox.root / "from",
                    cwd=sandbox.root, env={"BACKUP_RESTIC_PASSWORD": PASSWORD})
    assert r.stderr.count("is incomplete") == 2
