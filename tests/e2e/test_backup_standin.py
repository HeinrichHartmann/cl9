"""`cl9 backup` with a stand-in for restic, so that it is checked where restic is not installed: what restic is given, what is
refused and what its exit codes lead to. Against restic itself: test_backup.py."""

import json
import os
import re
import shutil
import subprocess

import pytest
from conftest import HERE
from test_backup import PASSWORD, first, ids, tty, uuid_of, with_backup

from cl9.providers.restic import CLEAR, PUT, STAGE

pytestmark = pytest.mark.slow

LOCATION = "s3:https://storage.invalid/backups"


@pytest.fixture(autouse=True)
def standin(sandbox):
    sandbox.env.update(CL9_RESTIC=str(HERE / "bin" / "fake-restic"), FAKE_RESTIC_DIR=str(sandbox.root / "restic"))


def calls(sandbox):
    f = sandbox.root / "restic/calls"
    return [json.loads(ln) for ln in f.read_text().splitlines()] if f.exists() else []


def project(sandbox, **kw):
    p = sandbox.project("p")
    with_backup(sandbox, p, location=LOCATION, **kw)
    for name, value in (("AWS_ACCESS_KEY_ID", "the-key-id"), ("AWS_SECRET_ACCESS_KEY", "the-secret-key"), ("RESTIC_CACERT", "/ca")):
        sandbox.cl9("secrets", "set", f"BACKUP_{name}", cwd=p, input=value)
    sandbox.cl9("secrets", "set", "OTHER", cwd=p, input="for-work-only")
    return p


def fail(sandbox, command, code):
    (sandbox.root / "restic").mkdir(exist_ok=True)
    (sandbox.root / "restic" / f"exit-{command}").write_text(str(code))


def test_what_restic_is_given(sandbox):
    p = project(sandbox, more='exclude = ["trash/"]\n')
    inherited = {"RESTIC_PASSWORD_COMMAND": "echo nothing", "AWS_SESSION_TOKEN": "of-somebody-else", "RESTIC_REPOSITORY": "/elsewhere"}
    sandbox.env.update(inherited)
    out = first(sandbox, p)
    assert "4.2 KiB" in out
    done = calls(sandbox)
    assert [c["args"][:2] for c in done] == [["cat", "config"], ["--no-cache", "init"], ["backup", "--json"], ["init"], ["backup", "--json"]]
    assert "--dry-run" in done[2]["args"] and done[2]["env"]["RESTIC_REPOSITORY"] != done[4]["env"]["RESTIC_REPOSITORY"]
    for c in done:
        env = c["env"]
        assert env["RESTIC_PASSWORD"] == PASSWORD and env["AWS_ACCESS_KEY_ID"] == "the-key-id"
        assert env["AWS_SECRET_ACCESS_KEY"] == "the-secret-key" and env["RESTIC_CACERT"] == "/ca"
        assert not set(env) & {"OTHER", "RESTIC_PASSWORD_COMMAND", "AWS_SESSION_TOKEN"} and not [n for n in env if n.startswith("BACKUP_")]
        assert not [v for v in (PASSWORD, "the-key-id", "the-secret-key") if v in " ".join(c["args"])]
    assert done[4]["env"]["RESTIC_REPOSITORY"] == f"{LOCATION}/{uuid_of(p)}"
    args = done[4]["args"]
    excluded = [args[i + 1] for i, a in enumerate(args) if a == "--exclude"]
    assert {f"{p}/{n}" for n in ("secrets", ".cl9/local", "trash", "**/node_modules", "**/.venv", "**/__pycache__")} <= set(excluded)
    assert "--exclude-caches" in args and args[-1] == "."
    record = (p / ".cl9/local/backup.json").read_text()
    assert PASSWORD not in record + out and "the-secret-key" not in record + out


def test_list_restore_check_drop_and_passing_on(sandbox):
    p = project(sandbox)
    (p / "f").write_text("one")
    first(sandbox, p)
    (p / "f").write_text("two")
    sandbox.cl9("backup", "create", cwd=p)
    one, two = ids(sandbox, p)
    whole = json.loads(sandbox.cl9("backup", "restic", "snapshots", "--json", cwd=p).stdout)[0]["id"]
    assert "4.2 KiB" in sandbox.cl9("backup", "list", cwd=p).stdout
    assert "no errors" in sandbox.cl9("backup", "check", cwd=p).stdout
    assert calls(sandbox)[-1]["args"] == ["check", "--read-data-subset=5%"]
    out = sandbox.root / "out"
    r = sandbox.cl9("backup", "restore", one, "--to", out, cwd=p)
    assert (out / "f").read_text() == "one" and "cl9 secrets set OTHER" in r.stdout
    assert (out / ".cl9/restored/secrets.txt").exists() and not (out / ".cl9/backup").exists() and not (p / ".cl9/backup").exists()
    r = sandbox.cl9("backup", "restore", "--to", out, cwd=p, check=False)
    assert r.returncode == 1 and "not a new or empty folder" in r.stderr

    r = sandbox.cl9("backup", "drop", one, cwd=p, check=False)
    assert r.returncode == 1 and "terminal" in r.stderr and not [c for c in calls(sandbox) if "forget" in c["args"]]
    code, said = tty(sandbox, p, ["backup", "drop", one], "y")
    assert code == 0 and ids(sandbox, p) == [two], said
    assert [c["args"] for c in calls(sandbox) if "forget" in c["args"]] == [["forget", "--prune", whole]] and len(whole) == 64

    sandbox.cl9("backup", "restic", "forget", "--keep-monthly", "24", "--prune", "-h", cwd=p, check=False)
    assert calls(sandbox)[-1]["args"] == ["forget", "--keep-monthly", "24", "--prune", "-h"]
    fail(sandbox, "stats", 7)
    assert sandbox.cl9("backup", "restic", "stats", cwd=p, check=False).returncode == 7


@pytest.mark.parametrize(("code", "says"), [(12, "wrong password"), (1, "restic failed (exit 1)"), (11, "restic failed (exit 11)")])
def test_a_repository_is_made_only_when_there_is_none(sandbox, code, says):
    p = project(sandbox)
    fail(sandbox, "cat", code)
    rc, out = tty(sandbox, p, ["backup", "create"], "y")
    assert rc == 1 and says in out and "no repository yet" not in out, out
    assert [c["args"][0] for c in calls(sandbox)] == ["cat"]
    assert says in sandbox.cl9("doctor", cwd=p, check=False).stdout


@pytest.mark.parametrize(("version", "says"), [(":", "restic does not run: "),
                                               ("echo restic 0.18.0; exit 0", "restic failed (exit 1): ")])
def test_the_reason_is_shown_when_other_lines_follow(sandbox, version, says):
    p = project(sandbox)
    shim = sandbox.root / "restic-shim"
    shim.write_text(f'#!/bin/sh\n[ "$1" != version ] || {{ {version}; }}\n'
                    "printf '%s\\n' 'ERROR No version is set for shim: restic' 'ERROR Version: 1' 'Run with --verbose' >&2\nexit 1\n")
    shim.chmod(0o755)
    r = sandbox.cl9("backup", "list", cwd=p, env={"CL9_RESTIC": str(shim)}, check=False)
    assert r.returncode == 1 and says in r.stderr and "No version is set for shim: restic" in r.stderr, r.stderr


def test_an_incomplete_backup_counts_as_failed(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    done = json.loads((p / ".cl9/local/backup.json").read_text())["done"]
    fail(sandbox, "backup", 3)
    r = sandbox.cl9("backup", "create", cwd=p, check=False)
    assert r.returncode == 1 and "not whole" in r.stderr
    record = json.loads((p / ".cl9/local/backup.json").read_text())
    assert record["done"] == done and "not whole" in record["error"]
    assert "the last backup failed" in sandbox.cl9("doctor", cwd=p, check=False).stdout


def test_doctor_never_asks_the_repository(sandbox):
    p = project(sandbox)
    assert "no backup yet" in sandbox.cl9("doctor", cwd=p, check=False).stdout
    (p / ".cl9/local/backup.json").write_text('{"time": "2020-01-01T00:00:00+00:00", "error": "", "done": "2020-01-01T00:00:00+00:00"}')
    assert "older than 8 days" in sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert not calls(sandbox)


def test_the_first_run_without_a_terminal(sandbox):
    p = project(sandbox)
    r = sandbox.cl9("backup", "create", cwd=p, check=False)
    assert r.returncode == 1 and "needs your yes" in r.stderr
    assert ["init"] not in [c["args"] for c in calls(sandbox)] and not (p / ".cl9/local/backup.json").exists()


def test_what_is_missing_without_the_program(sandbox):
    p = sandbox.project("p")
    with_backup(sandbox, p, password="", location=LOCATION)
    r = sandbox.cl9("backup", "create", cwd=p, env={"CL9_RESTIC": "restic-not-there"}, check=False)
    assert r.returncode == 1 and "`restic-not-there` is not installed" in r.stderr
    assert all(f"cl9 -p p secrets set BACKUP_{n}" in r.stderr for n in ("RESTIC_PASSWORD", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"))


def test_a_manifest_without_the_section(sandbox):
    p = sandbox.project("p")
    before = (p / ".cl9/project.toml").read_text()
    said = sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert "[backup]" not in before and not [ln for ln in said.splitlines() if " backup " in ln]
    assert "Backup:" not in (p / ".cl9/AGENTS.md").read_text()
    r = sandbox.cl9("backup", "list", cwd=p, check=False)
    assert r.returncode == 1 and "not backed up" in r.stderr
    sandbox.cl9("activate", cwd=p)
    assert "[backup]" not in (p / ".cl9/project.toml").read_text()


def test_from_without_the_project(sandbox):
    p = project(sandbox)
    (p / "f").write_text("kept")
    first(sandbox, p)
    source = f"{LOCATION}/{uuid_of(p)}"
    out = sandbox.root / "out"
    given = {"BACKUP_RESTIC_PASSWORD": PASSWORD, "BACKUP_AWS_ACCESS_KEY_ID": "a"}
    r = sandbox.cl9("backup", "restore", "--from", source, "--to", out, cwd=sandbox.root, env=given, check=False)
    assert r.returncode == 1 and "set BACKUP_AWS_SECRET_ACCESS_KEY in the environment" in r.stderr
    for wrong in ("b2:bucket/x", f"{LOCATION}/not-a-uuid", uuid_of(p)):
        r = sandbox.cl9("backup", "restore", "--from", wrong, "--to", out, cwd=sandbox.root, env=given, check=False)
        assert r.returncode == 1 and not out.exists(), wrong
    sandbox.cl9("backup", "restore", "--from", source, "--to", out, cwd=sandbox.root, env={**given, "BACKUP_AWS_SECRET_ACCESS_KEY": "b"})
    assert (out / "f").read_text() == "kept"
    assert calls(sandbox)[-1]["env"]["AWS_SECRET_ACCESS_KEY"] == "b"


def stored(sandbox):
    """The folder the stand-in keeps the one snapshot in."""
    [folder] = [d for d in (sandbox.root / "restic").glob("*/*") if d.is_dir()]
    return folder


def outside(sandbox):
    """A folder that nothing may be written into or removed from, with what an attack would hit."""
    o = sandbox.root / "outside"
    for name in ("backup/theirs", "along/keep", "restored/keep"):
        (o / name).parent.mkdir(parents=True, exist_ok=True)
        (o / name).write_text("theirs")
    return o


def snapshot_of(path):
    return sorted((p.relative_to(path).as_posix(), p.read_text() if p.is_file() else "") for p in path.rglob("*"))


@pytest.mark.parametrize("link", [".cl9", ".cl9/backup", ".cl9/restored"])
def test_restore_writes_through_no_link_of_the_snapshot(sandbox, link):
    p = project(sandbox)
    first(sandbox, p)
    o = outside(sandbox)
    before = snapshot_of(o)
    at = stored(sandbox) / link
    if at.exists():
        shutil.rmtree(at)
    at.symlink_to(o if link == ".cl9" else o / "restored")
    out = sandbox.root / "out"
    r = sandbox.cl9("backup", "restore", "--to", out, cwd=p, check=False)
    assert snapshot_of(o) == before
    if link == ".cl9/restored":  # the link itself is replaced by what the backup brought
        assert r.returncode == 0 and not (out / link).is_symlink() and (out / link / "secrets.txt").is_file(), r.stderr
    else:
        assert r.returncode == 1 and "is a link or no folder" in r.stderr and (out / link).is_symlink(), r.stderr


def test_what_is_told_after_a_restore_follows_no_link(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    o = outside(sandbox)
    (o / "secret-of-somebody").write_text("not-to-be-shown\n")
    shutil.rmtree(stored(sandbox) / ".cl9/backup")  # nothing to move: the snapshot's own `restored` stays
    (stored(sandbox) / ".cl9/restored").mkdir()
    (stored(sandbox) / ".cl9/restored/secrets.txt").symlink_to(o / "secret-of-somebody")
    (stored(sandbox) / ".cl9/restored/tickets.jsonl").symlink_to(o / "secret-of-somebody")
    r = sandbox.cl9("backup", "restore", "--to", sandbox.root / "out", cwd=p)
    assert "not-to-be-shown" not in r.stdout + r.stderr and "tickets" not in r.stdout


@pytest.mark.parametrize("link", [".cl9", ".cl9/local"])
def test_create_writes_through_no_link(sandbox, link):
    p = project(sandbox)
    o = outside(sandbox)
    moved = o / "moved"
    (p / link).rename(moved)
    (p / link).symlink_to(moved)
    local = moved / "local" if link == ".cl9" else moved
    (local / "along").mkdir(parents=True)
    (local / "along/keep").write_text("theirs")
    before = snapshot_of(o)
    r = sandbox.cl9("backup", "create", cwd=p, check=False)
    assert r.returncode == 1 and "is a link" in r.stderr and snapshot_of(o) == before, r.stderr
    assert not calls(sandbox)
    for script in (CLEAR, PUT, STAGE):  # also for a link that comes after cl9 has looked
        r = subprocess.run(["sh", "-c", script, "sh", str(p), "name", "--", "true"], input="x", capture_output=True, text=True, check=False)
        assert r.returncode == 1 and "is a link" in r.stderr and snapshot_of(o) == before, r.stderr


def test_links_at_the_lock_and_the_record(sandbox):
    p = project(sandbox)
    o = outside(sandbox)
    theirs = o / "along/keep"
    (p / ".cl9/local/backup.lock").symlink_to(o / "not-there")
    r = sandbox.cl9("backup", "create", cwd=p, check=False)
    assert r.returncode == 1 and "backup.lock is a link" in r.stderr and not (o / "not-there").exists()
    (p / ".cl9/local/backup.lock").unlink()
    theirs.write_text('{"time": "t", "error": "", "done": "2020-01-01T00:00:00+00:00"}')
    record = p / ".cl9/local/backup.json"
    record.symlink_to(theirs)
    assert "no backup yet" in sandbox.cl9("doctor", cwd=p, check=False).stdout  # not read through it
    first(sandbox, p)
    assert not record.is_symlink() and theirs.read_text().startswith('{"time": "t"')


def test_projects_inside_keep_their_secrets(sandbox):
    p = project(sandbox)
    for inner in ("sub[1]/inner", "plain"):
        (p / inner).mkdir(parents=True)
        sandbox.cl9("init", p / inner, "-t", "development", "--tasks", "none")
    f = p / "plain/.cl9/project.toml"
    f.write_text(f.read_text().replace('[secrets]\nprovider = "envdir"', '[secrets]\nprovider = "none"'))
    first(sandbox, p)
    args = calls(sandbox)[-1]["args"]
    excluded = {args[i + 1].removeprefix(f"{p}/") for i, a in enumerate(args) if a == "--exclude"}
    assert {r"sub\[1]/inner/secrets", r"sub\[1]/inner/.cl9/local", "plain/.cl9/local"} <= excluded
    assert "plain/secrets" not in excluded and "**/secrets" not in excluded  # an ordinary folder of that name is content


def test_an_incomplete_snapshot_is_marked(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    (sandbox.root / "restic/incomplete").touch()
    r = sandbox.cl9("backup", "create", cwd=p, check=False)
    assert r.returncode == 1 and "not whole" in r.stderr and "marked as incomplete" in r.stderr, r.stderr
    assert [c["args"][:3] for c in calls(sandbox) if c["args"][0] == "tag"] == [["tag", "--add", "incomplete"]]
    lines = sandbox.cl9("backup", "list", cwd=p).stdout.splitlines()
    assert ["incomplete" in ln for ln in lines] == [False, True]
    r = sandbox.cl9("backup", "restore", "--to", sandbox.root / "out", cwd=p)
    assert r.stderr.count("is incomplete") == 2 and "is not all of the project" in r.stderr
    given = {"BACKUP_RESTIC_PASSWORD": PASSWORD, "BACKUP_AWS_ACCESS_KEY_ID": "a", "BACKUP_AWS_SECRET_ACCESS_KEY": "b"}
    r = sandbox.cl9("backup", "restore", "--from", f"{LOCATION}/{uuid_of(p)}", "--to", sandbox.root / "from", cwd=sandbox.root, env=given)
    assert r.stderr.count("is incomplete") == 2
    r = sandbox.cl9("backup", "restore", lines[0].split()[0], "--to", sandbox.root / "whole", cwd=p)
    assert "incomplete" not in r.stderr


def test_a_run_that_loses_what_comes_along_fails(sandbox):
    """What a shell that a killed cl9 left behind does to the next run."""
    p = project(sandbox)
    first(sandbox, p)
    (sandbox.root / "restic/vanish").touch()
    r = sandbox.cl9("backup", "create", cwd=p, check=False)
    assert r.returncode == 1 and "was removed during the run" in r.stderr, r.stderr
    assert "incomplete" in sandbox.cl9("backup", "list", cwd=p).stdout.splitlines()[-1]
    assert "the last backup failed" in sandbox.cl9("doctor", cwd=p, check=False).stdout


def test_the_mode_of_a_new_target_and_of_an_old_one(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    (sandbox.root / "there").mkdir(mode=0o750)
    (sandbox.root / "there").chmod(0o750)
    for name, mode in (("new", 0o700), ("there", 0o750)):
        sandbox.cl9("backup", "restore", "--to", sandbox.root / name, cwd=p)
        assert (sandbox.root / name).stat().st_mode & 0o777 == mode, name


@pytest.mark.skipif(not os.geteuid(), reason="root may write anywhere")
def test_a_target_that_is_not_writable(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    closed = sandbox.root / "closed"
    closed.mkdir()
    closed.chmod(0o555)
    for target, says in ((closed, "is not writable for"), (closed / "new", "may not write there")):
        r = sandbox.cl9("backup", "restore", "--to", target, cwd=p, check=False)
        assert r.returncode == 1 and says in r.stderr and "new or empty" not in r.stderr, r.stderr
    closed.chmod(0o755)


def test_a_read_only_folder_in_the_notes(sandbox):
    p = project(sandbox)
    notes = sandbox.root / "claude-config/projects" / re.sub(r"[^A-Za-z0-9]", "-", str(p)) / "memory"
    (notes / "kept").mkdir(parents=True)
    (notes / "kept/a.md").write_text("noted")
    (notes / "kept").chmod(0o500)
    first(sandbox, p)
    assert not (p / ".cl9/backup").exists()
    sandbox.cl9("backup", "create", cwd=p)
    assert not (p / ".cl9/backup").exists()
    for name in ("out", "again"):  # also into a folder whose snapshot holds one
        sandbox.cl9("backup", "restore", "--to", sandbox.root / name, cwd=p)
        assert (sandbox.root / name / ".cl9/restored/notes/kept/a.md").read_text() == "noted"
    (notes / "kept").chmod(0o700)
