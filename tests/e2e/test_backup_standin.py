"""`cl9 backup` with a stand-in for restic, so that it is checked where restic is not installed: what restic is given, what is
refused and what its exit codes lead to. Against restic itself: test_backup.py."""

import json

import pytest
from conftest import HERE
from test_backup import PASSWORD, first, ids, tty, uuid_of, with_backup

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


def test_doctor_never_asks_restic(sandbox):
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
