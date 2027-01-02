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
from test_export import SESSION, encoded, entries, project, running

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
        f.write(f'\n[spec.snapshot]\nprovider = "restic"\nlocation = "{location or sandbox.root / "backups"}"\n{more}')
    if password:
        sandbox.cl9("secrets", "set", "SNAPSHOT_RESTIC_PASSWORD", cwd=path, input=password)
    return path


def uuid_of(path):
    return tomllib.loads((path / "cl9.toml").read_text())["metadata"]["uuid"]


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


def restored(sandbox, path, *args):
    """What a restore brings: the project is put back, and the folder from before is beside it."""
    return sandbox.cl9("snapshot", "restore", *args, cwd=path)


def aside(path):
    return sorted(path.parent.glob(f".{path.name}.cl9-before-*"))


def test_first_run_second_run_list_restore(sandbox):
    p = sandbox.project("p")
    with_snapshot(sandbox, p)
    sandbox.cl9("secrets", "set", "OTHER", cwd=p, input="not-for-restic")
    for name in ("data.txt", "trash/x", "sub/trash/kept", "node_modules/m", "sub/.venv/v", ".cl9/local/scratch", "c/.cache", "dist/d",
                 "build/kept", ".cl9/.migration.json.123.tmp"):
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
    assert not [ln for ln in sandbox.cl9("doctor", cwd=p, check=False).stdout.splitlines() if " snapshot " in ln]
    record = (p / ".cl9/local/snapshot.json").read_text()
    assert PASSWORD not in record and json.loads(record)["error"] == ""

    (p / "data.txt").write_text("after the last snapshot\n")
    r = restored(sandbox, p)
    out = p
    assert (out / "data.txt").read_text() == "changed, not committed\n"
    [before] = aside(p)
    assert (before / "data.txt").read_text() == "after the last snapshot\n" and (before / "node_modules/m").exists()
    there = files(out)
    assert {".git/HEAD", "cl9.toml", ".cl9/restored/conversation/memory/MEMORY.md", ".cl9/restored/harness.json", "secrets/OTHER"} <= there
    gone = {"trash/x", ".cl9/local", ".cl9/snapshot", "c/.cache", "node_modules/m", "sub/.venv/v", "dist/d",
            "apps/web/node_modules/x", ".cl9/.migration.json.123.tmp"}
    assert not there & gone, there & gone
    # what is kept, a file that is merely called like a cache, and git's branches
    assert {"sub/trash/kept", "build/kept", "web/dist/kept", "scripts/build", ".git/refs/heads/dist", ".git/refs/heads/build/x"} <= there
    assert (out / "secrets/OTHER").read_text() == "not-for-restic" and (out / "secrets/OTHER").stat().st_mode & 0o777 == 0o600
    assert str(out / "secrets") in r.stdout and str(out / ".cl9/restored/conversation") in r.stdout
    restored(sandbox, p, ids(sandbox, p)[0])
    assert (p / "data.txt").read_text() == "data.txt" and len(ids(sandbox, p)) == 2


@pytest.mark.parametrize("lines", ["node_modules\ndist\n!web/dist\n", "web/dist\nnode_modules/*\n/dist\n",
                                   "dist\n!dist\nweb/node_modules\n",
                                   "build/*\nnode_modules/*\ndist/*\n!web/dist\n", "trash\n!sub/trash\nbuild/*\n",
                                   "$PWD/tree/dist\n${PWD}/tree/trash/*\n$PWD/web/dist\n"])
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
    restored(sandbox, p)
    there = p / "tree"
    assert {f.relative_to(there).as_posix() for f in there.rglob("*") if f.is_file()} == wanted
    assert "a/keep.txt" in wanted and len(wanted) < len(names)
    assert "scripts/build" in wanted  # a file that `build/*` leaves


def test_a_folder_with_a_name_like_a_pattern(sandbox):
    p = sandbox.project("p[1]*")
    with_snapshot(sandbox, p)
    (p / "keep").write_text("k")
    first(sandbox, p)
    (p / "keep").unlink()
    restored(sandbox, p)
    assert (p / "keep").exists() and (p / "secrets/SNAPSHOT_RESTIC_PASSWORD").exists()


def test_tickets_uncommitted_work_and_notes_come_back(sandbox):
    p = sandbox.project("p", tasks_provider="beads")
    with_snapshot(sandbox, p)
    sandbox.run([sandbox.bd, "create", "remember this", "--json"], cwd=p)
    (p / "draft.txt").write_text("not committed\n")
    memory = Path(sandbox.env["CLAUDE_CONFIG_DIR"]) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(p)) / "memory"
    memory.mkdir(parents=True)
    (memory / "note.md").write_text("noted\n")
    first(sandbox, p)
    (p / "draft.txt").unlink()
    said = restored(sandbox, p).stdout
    assert (p / "draft.txt").read_text() == "not committed\n" and (p / ".cl9/restored/conversation/memory/note.md").read_text() == "noted\n"
    assert "remember this" in (p / ".beads/issues.jsonl").read_text() and "the secrets are in" in said
    assert "remember this" in (p / ".cl9/restored/tickets.jsonl").read_text() and "tickets.jsonl" in said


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
        restored(sandbox, p)
        out = p
        exported = [json.loads(ln) for ln in (out / ".cl9/restored/tickets.jsonl").read_text().splitlines()]
        assert sum(i["title"].startswith("before") for i in exported) == 5
        bd = ["bd", "list", "--all", "-n", "0", "--json"]
        if sandbox.run(bd, cwd=out, check=False).returncode:  # what README says to do then
            (out / ".beads/embeddeddolt").rename(out / ".beads/damaged")
            sandbox.run(["bd", "bootstrap", "--yes"], cwd=out)
            sandbox.run(["bd", "import", ".cl9/restored/tickets.jsonl"], cwd=out)
        there = json.loads(sandbox.run(bd, cwd=out).stdout)
        assert {i["title"] for i in there} >= {i["title"] for i in exported if i.get("title", "").startswith(("before", "during"))}


def test_what_is_wrong_is_named(sandbox):
    p = sandbox.project("p")
    with (p / "cl9.toml").open("a") as f:
        f.write('\n[spec.snapshot]\nprovider = "restic"\nlocation = "b2:bucket"\n')
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "full restic URL" in r.stderr
    assert "full restic URL" in sandbox.cl9("doctor", cwd=p, check=False).stdout


def test_the_password_from_outside(sandbox):
    """A project with no secret of its own: the caller's file and command open the repository, and without either restic's
    own words are shown."""
    p = sandbox.project("p")
    with_snapshot(sandbox, p, password="")
    (sandbox.root / "password").write_text(PASSWORD)
    r = sandbox.cl9("snapshot", "create", "--yes", cwd=p, check=False)
    assert r.returncode == 1 and "an empty password" in r.stderr and "RESTIC_PASSWORD_COMMAND" in r.stderr, r.stderr
    sandbox.cl9("snapshot", "create", "--yes", cwd=p, env={"RESTIC_PASSWORD_FILE": str(sandbox.root / "password")})
    command = {"RESTIC_PASSWORD_COMMAND": f"cat {sandbox.root / 'password'}"}
    assert len(sandbox.cl9("snapshot", "list", cwd=p, env=command).stdout.splitlines()) == 1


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
        restored(sandbox, p, snapshot)
    assert (p / "two").stat().st_size == 100_000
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
    code, out = tty(sandbox, sandbox.root, ["-p", "venus", "snapshot", "drop", ids(sandbox, venus)[0]], "y",
                    env=on_a_terminal)
    assert code == 0 and "last snapshot" in out, out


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
    restored(sandbox, p)
    out = p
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
    assert restored(sandbox, p).stderr.count("is incomplete") == 2


def test_export_and_import(sandbox):
    p = sandbox.project("p")
    with_snapshot(sandbox, p, password="")
    (p / "draft.txt").write_text("not committed\n")
    ident, key = uuid_of(p), {"RESTIC_PASSWORD": PASSWORD}
    sandbox.cl9("export", "--yes", "--delete", cwd=p, env=key)
    there = sandbox.root / "there"
    r = sandbox.cl9("import", f"{sandbox.root / 'backups'}/{ident}", "--to", there, env=key)
    assert "imported to" in r.stdout and (there / "draft.txt").read_text() == "not committed\n" and not p.exists()


def operators(sandbox):
    """The password as the operator gives it: `import` has only the store."""
    sandbox.env["RESTIC_PASSWORD"] = PASSWORD
    return str(sandbox.root / "backups")


def tags(sandbox, path, store):
    r = sandbox.run([env.restic(), "-r", f"{store}/{uuid_of(path)}", "snapshots", "--json"])
    return [s.get("tags") or [] for s in json.loads(r.stdout)]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_export_delete_keeps_the_folder_when_a_file_cannot_be_read(sandbox):
    p = project(sandbox)
    store = operators(sandbox)
    (p / "locked").write_text("only here\n")
    (p / "locked").chmod(0)
    r = sandbox.cl9("export", "--to", store, "--delete", "--yes", cwd=p, check=False)
    assert r.returncode == 1 and "not whole" in r.stderr, r.stdout + r.stderr
    assert (p / "locked").exists() and not (p / ".cl9/exported.json").exists() and entries(sandbox) == [(str(p), True)]
    assert tags(sandbox, p, store) == [["incomplete"]]


def test_export_and_import_with_the_exported_tag(sandbox, tmux):
    p = project(sandbox)
    store = operators(sandbox)
    address = f"{store}/{uuid_of(p)}"
    sandbox.cl9("export", "--to", store, "--yes", cwd=p)
    assert tags(sandbox, p, store) == [["exported"]]
    listed = json.loads(sandbox.run([env.restic(), "-r", address, "snapshots", "--json"]).stdout)
    assert json.loads((p / ".cl9/exported.json").read_text())["snapshot"] == listed[0]["id"]  # tagging gives another id
    there = sandbox.root / "there"
    sandbox.cl9("import", address, "--to", there)
    assert (there / "work.txt").read_text() == "not committed\n" and not (there / ".cl9/exported.json").exists()
    assert (encoded(sandbox, there) / f"{SESSION}.jsonl").read_text() == '{"said":"remember me"}\n'
    sandbox.cl9("agent", "start", cwd=there)
    assert f"--resume {SESSION}" in running(sandbox, there)
    sandbox.cl9("agent", "stop", cwd=there)
    sandbox.cl9("export", "--to", store, "--delete", "--yes", cwd=there)
    assert not there.exists() and tags(sandbox, p, store) == [[], ["exported"]]  # the import took the first
    r = sandbox.cl9("import", ".", "--yes", cwd=p, check=False)  # the first folder is behind now
    assert r.returncode == 1 and "newer snapshot" in r.stderr, r.stderr


def test_an_export_is_claimed_once(sandbox, tmux):
    p = project(sandbox)
    store = operators(sandbox)
    address = f"{store}/{uuid_of(p)}"
    sandbox.cl9("export", "--to", store, "--yes", cwd=p)
    sandbox.cl9("import", address, "--to", sandbox.root / "there")
    assert tags(sandbox, p, store) == [[]]
    sandbox.cl9("registry", "forget", uuid_of(p))  # as on another machine
    r = sandbox.cl9("import", address, "--to", sandbox.root / "twice", check=False)
    assert r.returncode == 1 and "imported already" in r.stderr and not (sandbox.root / "twice").exists(), r.stderr
    r = sandbox.cl9("import", ".", "--yes", cwd=p, check=False)
    assert r.returncode == 1 and "imported already" in r.stderr, r.stderr
