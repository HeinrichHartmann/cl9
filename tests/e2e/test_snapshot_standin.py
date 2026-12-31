"""`cl9 snapshot` with a stand-in for restic, so that it is checked where restic is not installed: what restic is given, what is
refused and what its exit codes lead to. Against restic itself: test_snapshot.py."""

import json
import os
import re
import shutil
import subprocess

import pytest
from conftest import HERE
from test_snapshot import PASSWORD, first, ids, tty, uuid_of, with_snapshot

from cl9 import resticignore, snapshot
from cl9.providers.restic import CLEAR, PUT, STAGE

pytestmark = pytest.mark.slow

LOCATION = "s3:https://storage.invalid/backups"


@pytest.fixture(autouse=True)
def standin(sandbox):
    sandbox.env.update(CL9_RESTIC=str(HERE / "bin" / "fake-restic"), FAKE_RESTIC_DIR=str(sandbox.root / "restic"))
    for name in [n for n in sandbox.env if n.startswith(("RESTIC_", "AWS_", "SNAPSHOT_"))]:
        del sandbox.env[name]  # not the operator's


def calls(sandbox):
    f = sandbox.root / "restic/calls"
    return [json.loads(ln) for ln in f.read_text().splitlines()] if f.exists() else []


def project(sandbox, **kw):
    p = sandbox.project("p")
    with_snapshot(sandbox, p, location=LOCATION, **kw)
    for name, value in (("AWS_ACCESS_KEY_ID", "the-key-id"), ("AWS_SECRET_ACCESS_KEY", "the-secret-key"), ("RESTIC_CACERT", "/ca")):
        sandbox.cl9("secrets", "set", f"SNAPSHOT_{name}", cwd=p, input=value)
    sandbox.cl9("secrets", "set", "OTHER", cwd=p, input="for-work-only")
    return p


def fail(sandbox, command, code):
    (sandbox.root / "restic").mkdir(exist_ok=True)
    (sandbox.root / "restic" / f"exit-{command}").write_text(str(code))


def test_what_restic_is_given(sandbox):
    p = project(sandbox)
    inherited = {"RESTIC_KEY_HINT": "of-somebody-else", "AWS_SESSION_TOKEN": "of-somebody-else", "RESTIC_REPOSITORY": "/elsewhere"}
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
        assert not set(env) & {"OTHER", "RESTIC_KEY_HINT", "AWS_SESSION_TOKEN"} and not [n for n in env if n.startswith("SNAPSHOT_")]
        assert not [v for v in (PASSWORD, "the-key-id", "the-secret-key") if v in " ".join(c["args"])]
    assert done[4]["env"]["RESTIC_REPOSITORY"] == f"{LOCATION}/{uuid_of(p)}"
    args = done[4]["args"]
    excluded = [args[i + 1] for i, a in enumerate(args) if a == "--exclude"]
    assert {f"{p}/{n}" for n in (".cl9/local", ".cl9/master.pid")} <= set(excluded) and f"{p}/secrets" not in excluded
    assert not [x for x in excluded if x.endswith(("node_modules", ".venv", "dist"))]  # caches say so themselves
    assert "--exclude-caches" in args and args[-1] == "."
    record = (p / ".cl9/local/snapshot.json").read_text()
    assert PASSWORD not in record + out and "the-secret-key" not in record + out


def test_list_restore_check_drop_and_passing_on(sandbox):
    p = project(sandbox)
    (p / "f").write_text("one")
    first(sandbox, p)
    (p / "f").write_text("two")
    sandbox.cl9("snapshot", "create", cwd=p)
    one, two = ids(sandbox, p)
    whole = json.loads(sandbox.cl9("snapshot", "restic", "snapshots", "--json", cwd=p).stdout)[0]["id"]
    assert "4.2 KiB" in sandbox.cl9("snapshot", "list", cwd=p).stdout
    assert "no errors" in sandbox.cl9("snapshot", "check", cwd=p).stdout
    assert calls(sandbox)[-1]["args"] == ["check", "--read-data-subset=5%"]
    out = sandbox.root / "out"
    r = sandbox.cl9("snapshot", "restore", one, "--to", out, cwd=p)
    assert (out / "f").read_text() == "one" and f"the secrets are in {out / 'secrets'}" in r.stdout
    assert (out / "secrets/OTHER").read_text() == "for-work-only" and not (out / ".cl9/snapshot").exists() and not (p / ".cl9/snapshot").exists()
    r = sandbox.cl9("snapshot", "restore", "--to", out, cwd=p, check=False)
    assert r.returncode == 1 and "not a new or empty folder" in r.stderr

    r = sandbox.cl9("snapshot", "drop", one, cwd=p, check=False)
    assert r.returncode == 1 and "terminal" in r.stderr and not [c for c in calls(sandbox) if "forget" in c["args"]]
    code, said = tty(sandbox, p, ["snapshot", "drop", one], "y")
    assert code == 0 and ids(sandbox, p) == [two], said
    assert [c["args"] for c in calls(sandbox) if "forget" in c["args"]] == [["forget", "--prune", whole]] and len(whole) == 64

    sandbox.cl9("snapshot", "restic", "forget", "--keep-monthly", "24", "--prune", "-h", cwd=p, check=False)
    assert calls(sandbox)[-1]["args"] == ["forget", "--keep-monthly", "24", "--prune", "-h"]
    fail(sandbox, "stats", 7)
    assert sandbox.cl9("snapshot", "restic", "stats", cwd=p, check=False).returncode == 7


@pytest.mark.parametrize(("code", "says"), [(12, "wrong password"), (1, "restic failed (exit 1)"), (11, "restic failed (exit 11)")])
def test_a_repository_is_made_only_when_there_is_none(sandbox, code, says):
    p = project(sandbox)
    fail(sandbox, "cat", code)
    rc, out = tty(sandbox, p, ["snapshot", "create"], "y")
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
    r = sandbox.cl9("snapshot", "list", cwd=p, env={"CL9_RESTIC": str(shim)}, check=False)
    assert r.returncode == 1 and says in r.stderr and "No version is set for shim: restic" in r.stderr, r.stderr


def test_an_incomplete_snapshot_counts_as_failed(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    done = json.loads((p / ".cl9/local/snapshot.json").read_text())["done"]
    fail(sandbox, "backup", 3)
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "not whole" in r.stderr
    record = json.loads((p / ".cl9/local/snapshot.json").read_text())
    assert record["done"] == done and "not whole" in record["error"]
    assert "the last snapshot failed" in sandbox.cl9("doctor", cwd=p, check=False).stdout


def test_doctor_never_asks_the_repository(sandbox):
    p = project(sandbox)
    assert "no snapshot yet" in sandbox.cl9("doctor", cwd=p, check=False).stdout
    (p / ".cl9/local/snapshot.json").write_text('{"time": "2020-01-01T00:00:00+00:00", "error": "", "done": "2020-01-01T00:00:00+00:00"}')
    assert "older than 8 days" in sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert not calls(sandbox)


def test_the_first_run_without_a_terminal(sandbox):
    p = project(sandbox)
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "needs your yes" in r.stderr
    assert ["init"] not in [c["args"] for c in calls(sandbox)] and not (p / ".cl9/local/snapshot.json").exists()


ENV = {"AWS_ACCESS_KEY_ID": "callers-id", "AWS_SECRET_ACCESS_KEY": "callers-key", "RESTIC_PASSWORD": "callers-password"}


def bare(sandbox):
    """A project that holds no credentials."""
    p = sandbox.project("p")
    return with_snapshot(sandbox, p, password="", location=LOCATION)


def test_the_callers_environment_is_passed_through_and_nothing_else_of_it(sandbox):
    p = bare(sandbox)
    other = {"AWS_SESSION_TOKEN": "t", "AWS_PROFILE": "x", "RESTIC_REPOSITORY": "/elsewhere", "RESTIC_KEY_HINT": "h", "RESTIC_COMPRESSION": "max"}
    r = sandbox.cl9("snapshot", "create", "--yes", cwd=p, env={**ENV, **other})
    assert "snapshot taken" in r.stdout and not [v for v in ENV.values() if v in r.stdout + r.stderr]
    for c in calls(sandbox):
        assert {k: c["env"].get(k) for k in ENV} == ENV and not set(c["env"]) & (set(other) - {"RESTIC_REPOSITORY"}), c["env"]
        assert c["env"]["RESTIC_REPOSITORY"] != "/elsewhere" and not [v for v in ENV.values() if v in " ".join(c["args"])]


@pytest.mark.parametrize("name", ["RESTIC_PASSWORD_FILE", "RESTIC_PASSWORD_COMMAND"])
def test_the_callers_password_replaces_the_projects(sandbox, name):
    p = project(sandbox)
    r = sandbox.cl9("snapshot", "list", cwd=p, env={name: "/the/callers", "AWS_ACCESS_KEY_ID": "callers-id"})
    env = calls(sandbox)[-1]["env"]
    assert r.returncode == 0 and env[name] == "/the/callers" and "RESTIC_PASSWORD" not in env
    assert env["AWS_ACCESS_KEY_ID"] == "callers-id" and env["AWS_SECRET_ACCESS_KEY"] == "the-secret-key"  # each on its own


def test_the_projects_secrets_are_the_fallback(sandbox):
    p = project(sandbox)
    sandbox.cl9("snapshot", "list", cwd=p, env={"AWS_ACCESS_KEY_ID": ""})
    env = calls(sandbox)[-1]["env"]
    assert env["RESTIC_PASSWORD"] == PASSWORD and env["AWS_ACCESS_KEY_ID"] == "the-key-id"


@pytest.mark.parametrize("command", [("create",), ("create", "--yes"), ("list",), ("check",), ("restore", "--to", "../out"), ("restic", "snapshots")])
def test_no_password_and_no_terminal(sandbox, command):
    p = bare(sandbox)
    r = sandbox.cl9("snapshot", *command, cwd=p, env={k: v for k, v in ENV.items() if k.startswith("AWS")}, check=False)
    assert r.returncode == 1 and "RESTIC_PASSWORD_COMMAND or RESTIC_PASSWORD_FILE" in r.stderr and not calls(sandbox), r.stderr


def test_without_a_password_it_is_asked_for_and_twice_for_a_new_repository(sandbox):
    p = bare(sandbox)
    keys = {k: v for k, v in ENV.items() if k.startswith("AWS")}
    code, out = tty(sandbox, p, ["snapshot", "create", "--yes"], "typed-password", env=keys)
    assert code == 0 and "snapshot taken" in out and "again" in out and "typed-password" not in out, out
    assert calls(sandbox)[-1]["env"]["RESTIC_PASSWORD"] == "typed-password"


def test_doctor_asks_for_no_secret(sandbox):
    p = bare(sandbox)
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert "come from whoever runs" in r.stdout and "SNAPSHOT_" not in r.stdout and "cannot take a snapshot" not in r.stdout, r.stdout


def test_what_is_missing_without_the_program(sandbox):
    p = sandbox.project("p")
    with_snapshot(sandbox, p, password="", location=LOCATION)
    r = sandbox.cl9("snapshot", "create", cwd=p, env={"CL9_RESTIC": "restic-not-there"}, check=False)
    assert r.returncode == 1 and "`restic-not-there` is not installed" in r.stderr


def test_a_manifest_without_the_section(sandbox):
    p = sandbox.project("p")
    before = (p / "cl9.toml").read_text()
    said = sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert "[snapshot]" not in before and not [ln for ln in said.splitlines() if " snapshot " in ln]
    assert "Snapshots:" not in (p / ".cl9/AGENTS.md").read_text()
    r = sandbox.cl9("snapshot", "list", cwd=p, check=False)
    assert r.returncode == 1 and "has no snapshots" in r.stderr
    sandbox.cl9("activate", cwd=p)
    assert "[snapshot]" not in (p / "cl9.toml").read_text()


def test_from_without_the_project(sandbox):
    p = project(sandbox)
    (p / "f").write_text("kept")
    first(sandbox, p)
    source = f"{LOCATION}/{uuid_of(p)}"
    out = sandbox.root / "out"
    given = {"SNAPSHOT_RESTIC_PASSWORD": PASSWORD, "SNAPSHOT_AWS_ACCESS_KEY_ID": "a"}
    r = sandbox.cl9("snapshot", "restore", "--from", source, "--to", out, cwd=sandbox.root, env=given, check=False)
    assert r.returncode == 1 and "set AWS_SECRET_ACCESS_KEY in the environment" in r.stderr
    for wrong in ("b2:bucket/x", f"{LOCATION}/not-a-uuid", uuid_of(p)):
        r = sandbox.cl9("snapshot", "restore", "--from", wrong, "--to", out, cwd=sandbox.root, env=given, check=False)
        assert r.returncode == 1 and not out.exists(), wrong
    sandbox.cl9("snapshot", "restore", "--from", source, "--to", out, cwd=sandbox.root, env={**given, "SNAPSHOT_AWS_SECRET_ACCESS_KEY": "b"})
    assert (out / "f").read_text() == "kept"
    assert calls(sandbox)[-1]["env"]["AWS_SECRET_ACCESS_KEY"] == "b"


def stored(sandbox):
    """The folder the stand-in keeps the one snapshot in."""
    [folder] = [d for d in (sandbox.root / "restic").glob("*/*") if d.is_dir()]
    return folder


def outside(sandbox):
    """A folder that nothing may be written into or removed from, with what an attack would hit."""
    o = sandbox.root / "outside"
    for name in ("snapshot/theirs", "along/keep", "restored/keep"):
        (o / name).parent.mkdir(parents=True, exist_ok=True)
        (o / name).write_text("theirs")
    return o


def snapshot_of(path):
    return sorted((p.relative_to(path).as_posix(), p.read_text() if p.is_file() else "") for p in path.rglob("*"))


@pytest.mark.parametrize("link", [".cl9", ".cl9/snapshot", ".cl9/restored"])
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
    r = sandbox.cl9("snapshot", "restore", "--to", out, cwd=p, check=False)
    assert snapshot_of(o) == before
    if link == ".cl9/restored":  # the link itself is replaced by what the backup brought
        assert r.returncode == 0 and not (out / link).is_symlink() and (out / link / "harness.json").is_file(), r.stderr
    else:
        assert r.returncode == 1 and "is a link or no folder" in r.stderr and (out / link).is_symlink(), r.stderr


def test_what_is_told_after_a_restore_follows_no_link(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    o = outside(sandbox)
    (o / "secret-of-somebody").write_text("not-to-be-shown\n")
    shutil.rmtree(stored(sandbox) / ".cl9/snapshot")  # nothing to move: the snapshot's own `restored` stays
    (stored(sandbox) / ".cl9/restored").mkdir()
    (stored(sandbox) / ".cl9/restored/harness.json").symlink_to(o / "secret-of-somebody")
    (stored(sandbox) / ".cl9/restored/tickets.jsonl").symlink_to(o / "secret-of-somebody")
    r = sandbox.cl9("snapshot", "restore", "--to", sandbox.root / "out", cwd=p)
    assert "not-to-be-shown" not in r.stdout + r.stderr and "tickets" not in r.stdout and "made with" not in r.stdout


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
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "is a link" in r.stderr and snapshot_of(o) == before, r.stderr
    assert not calls(sandbox)
    for script in (CLEAR, PUT, STAGE):  # also for a link that comes after cl9 has looked
        r = subprocess.run(["sh", "-c", script, "sh", str(p), "name", "--", "true"], input="x", capture_output=True, text=True, check=False)
        assert r.returncode == 1 and "is a link" in r.stderr and snapshot_of(o) == before, r.stderr


def test_links_at_the_lock_and_the_record(sandbox):
    p = project(sandbox)
    o = outside(sandbox)
    theirs = o / "along/keep"
    (p / ".cl9/local/snapshot.lock").symlink_to(o / "not-there")
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "snapshot.lock is a link" in r.stderr and not (o / "not-there").exists()
    (p / ".cl9/local/snapshot.lock").unlink()
    theirs.write_text('{"time": "t", "error": "", "done": "2020-01-01T00:00:00+00:00"}')
    record = p / ".cl9/local/snapshot.json"
    record.symlink_to(theirs)
    assert "no snapshot yet" in sandbox.cl9("doctor", cwd=p, check=False).stdout  # not read through it
    first(sandbox, p)
    assert not record.is_symlink() and theirs.read_text().startswith('{"time": "t"')


def test_an_incomplete_snapshot_is_marked(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    (sandbox.root / "restic/incomplete").touch()
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "not whole" in r.stderr and "marked as incomplete" in r.stderr, r.stderr
    assert [c["args"][:3] for c in calls(sandbox) if c["args"][0] == "tag"] == [["tag", "--add", "incomplete"]]
    lines = sandbox.cl9("snapshot", "list", cwd=p).stdout.splitlines()
    assert ["incomplete" in ln for ln in lines] == [False, True]
    r = sandbox.cl9("snapshot", "restore", "--to", sandbox.root / "out", cwd=p)
    assert r.stderr.count("is incomplete") == 2 and "is not all of the project" in r.stderr
    given = {"SNAPSHOT_RESTIC_PASSWORD": PASSWORD, "SNAPSHOT_AWS_ACCESS_KEY_ID": "a", "SNAPSHOT_AWS_SECRET_ACCESS_KEY": "b"}
    r = sandbox.cl9("snapshot", "restore", "--from", f"{LOCATION}/{uuid_of(p)}", "--to", sandbox.root / "from", cwd=sandbox.root, env=given)
    assert r.stderr.count("is incomplete") == 2
    r = sandbox.cl9("snapshot", "restore", lines[0].split()[0], "--to", sandbox.root / "whole", cwd=p)
    assert "incomplete" not in r.stderr


def test_a_run_that_loses_what_comes_along_fails(sandbox):
    """What a shell that a killed cl9 left behind does to the next run."""
    p = project(sandbox)
    first(sandbox, p)
    (sandbox.root / "restic/vanish").touch()
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "was removed during the run" in r.stderr, r.stderr
    assert "incomplete" in sandbox.cl9("snapshot", "list", cwd=p).stdout.splitlines()[-1]
    assert "the last snapshot failed" in sandbox.cl9("doctor", cwd=p, check=False).stdout


def test_the_mode_of_a_new_target_and_of_an_old_one(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    (sandbox.root / "there").mkdir(mode=0o750)
    (sandbox.root / "there").chmod(0o750)
    for name, mode in (("new", 0o700), ("there", 0o750)):
        sandbox.cl9("snapshot", "restore", "--to", sandbox.root / name, cwd=p)
        assert (sandbox.root / name).stat().st_mode & 0o777 == mode, name


@pytest.mark.skipif(not os.geteuid(), reason="root may write anywhere")
def test_a_target_that_is_not_writable(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    closed = sandbox.root / "closed"
    closed.mkdir()
    closed.chmod(0o555)
    for target, says in ((closed, "is not writable for"), (closed / "new", "may not write there")):
        r = sandbox.cl9("snapshot", "restore", "--to", target, cwd=p, check=False)
        assert r.returncode == 1 and says in r.stderr and "new or empty" not in r.stderr, r.stderr
    closed.chmod(0o755)


def claude_folder(sandbox, p):
    return sandbox.root / "claude-config/projects" / re.sub(r"[^A-Za-z0-9]", "-", str(p))


def test_secrets_and_the_conversation_are_stored_and_come_back(sandbox):
    p = project(sandbox)
    session = "0f8b6c1e-1111-2222-3333-444455556666"
    (p / ".cl9/state.json").write_text(json.dumps({"agent": {"session": session}}))
    at, history = claude_folder(sandbox, p), sandbox.root / "claude-config/file-history"
    wanted = {f"{session}.jsonl": at / f"{session}.jsonl", f"{session}/subagents/a.jsonl": at / session / "subagents/a.jsonl",
              "memory/MEMORY.md": at / "memory/MEMORY.md", f"file-history/{session}/x@v1": history / session / "x@v1"}
    for name, file in [*wanted.items(), ("other", at / "another.jsonl"), ("other", history / "another/x@v1")]:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(name)
    out = first(sandbox, p)
    assert "warning" not in out
    kept = stored(sandbox)
    assert (kept / "secrets/OTHER").read_text() == "for-work-only" and (kept / "secrets/SNAPSHOT_RESTIC_PASSWORD").read_text() == PASSWORD
    there = {f.relative_to(kept / ".cl9/snapshot/conversation").as_posix() for f in (kept / ".cl9/snapshot/conversation").rglob("*") if f.is_file()}
    assert there == set(wanted)
    assert json.loads((kept / ".cl9/snapshot/harness.json").read_text()) == {"name": "claude", "version": "2.1.358", "session": session, "missing": ""}
    assert not (p / ".cl9/snapshot").exists()

    for f in (kept / "secrets").iterdir():  # whatever the modes were
        f.chmod(0o644)
    (kept / "secrets").chmod(0o755)
    back = sandbox.root / "back"
    given = {"SNAPSHOT_RESTIC_PASSWORD": PASSWORD, "SNAPSHOT_AWS_ACCESS_KEY_ID": "a", "SNAPSHOT_AWS_SECRET_ACCESS_KEY": "b"}
    r = sandbox.cl9("snapshot", "restore", "--from", f"{LOCATION}/{uuid_of(p)}", "--to", back, cwd=sandbox.root, env=given)
    assert "made with claude 2.1.358" in r.stdout and str(back / ".cl9/restored/conversation") in r.stdout
    assert str(back / "secrets") in r.stdout and "for-work-only" not in r.stdout + r.stderr
    for name in wanted:
        assert (back / ".cl9/restored/conversation" / name).read_text() == name
    assert (back / "secrets/OTHER").read_text() == "for-work-only"
    assert (back / "secrets").stat().st_mode & 0o777 == 0o700
    assert {f.stat().st_mode & 0o777 for f in (back / "secrets").iterdir()} == {0o600}


def test_a_secrets_folder_that_is_not_cl9s_keeps_its_modes(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    (stored(sandbox) / "secrets/.gitignore").unlink()
    (stored(sandbox) / "secrets/OTHER").chmod(0o755)
    sandbox.cl9("snapshot", "restore", "--to", sandbox.root / "out", cwd=p)
    assert (sandbox.root / "out/secrets/OTHER").stat().st_mode & 0o777 == 0o755


def cache_folders(p):
    """Also nested, as in a repository of several packages."""
    for name in ("node_modules/m/index.js", "apps/web/node_modules/x/y", "packages/ui/node_modules/z", "dist/site.html",
                 "apps/web/dist/a.js", ".venv/bin/python", "build/kept.py", "scripts/build"):
        (p / name).parent.mkdir(parents=True, exist_ok=True)
        (p / name).write_text("x")
    (p / ".resticignore").write_text("# mine\n.venv\n# written by hand\n!build\n")


UNDECIDED = ("cache folders that .resticignore says nothing about: apps/web/dist, apps/web/node_modules, dist, node_modules, "
             "packages/ui/node_modules")
FIXED = "# mine\n.venv\ndist/*\nnode_modules/*\n# written by hand\n!build\n"


def backups(sandbox):
    return [c["args"] for c in calls(sandbox) if c["args"][:1] == ["backup"]]


def test_doctor_warns_and_fix_appends_whatever_git_says(sandbox):
    p = project(sandbox)
    cache_folders(p)
    sandbox.git(p, "add", "-f", "dist")
    sandbox.git(p, "commit", "-q", "-m", "a built site")
    before = (p / ".resticignore").read_text()
    said = sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert f"{UNDECIDED}:" in said and (p / ".resticignore").read_text() == before, said
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert (p / ".resticignore").read_text() == FIXED  # one line for every depth, before what is kept
    assert "says nothing about" not in sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert not list(p.rglob("CACHEDIR.TAG"))


def test_a_project_without_snapshots_is_asked_nothing(sandbox):
    p = sandbox.project("p")
    (p / "dist").mkdir()
    assert "says nothing about" not in sandbox.cl9("doctor", cwd=p, check=False).stdout
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert not (p / ".resticignore").exists()
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and "cache folders" not in r.stderr, r.stderr


def test_the_file_is_made_when_there_is_none(sandbox):
    p = project(sandbox)
    (p / "dist").mkdir()
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    lines = (p / ".resticignore").read_text().splitlines()
    assert lines[0].startswith("#") and lines[1:] == ["dist/*"]


def test_an_undecided_cache_folder_stops_before_restic_runs(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    cache_folders(p)
    before = len(calls(sandbox))
    r = sandbox.cl9("snapshot", "create", cwd=p, check=False)
    assert r.returncode == 1 and UNDECIDED in r.stderr and len(calls(sandbox)) == before, r.stderr
    assert "`cl9 doctor --fix` excludes them; a `!name` line in .resticignore keeps one" in r.stderr


def test_force_takes_them_and_leaves_the_file(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    cache_folders(p)
    before = (p / ".resticignore").read_text()
    r = sandbox.cl9("snapshot", "create", "--force", cwd=p)
    assert f"warning: {UNDECIDED}; they go into the snapshot" in r.stderr and "left out as caches: .venv\n" in r.stdout
    assert (p / ".resticignore").read_text() == before


def test_the_file_is_given_to_restic_and_the_figures_are_shown(sandbox):
    p = project(sandbox)
    first(sandbox, p)
    assert "--exclude-file" not in backups(sandbox)[-1]  # there is no such file yet
    cache_folders(p)
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    r = sandbox.cl9("snapshot", "create", cwd=p)
    assert "warning" not in r.stderr and "files: 3 new, 1 changed; added 2.0 KiB; total 4.2 KiB" in r.stdout
    assert "left out as caches: .venv, apps/web/dist, apps/web/node_modules, dist, node_modules, packages/ui/node_modules" in r.stdout
    args = backups(sandbox)[-1]
    assert [args[i + 1] for i, a in enumerate(args) if a == "--exclude-file"] == [".resticignore", ".cl9/local/along/git-whole"]
    assert "--exclude-caches" in args


@pytest.mark.parametrize(("lines", "found"), [
    ("dist", "excluded"), ("dist/*", "excluded"), ("web", "excluded"), ("web/dist", "excluded"), ("web/dist/**", "excluded"),
    ("**/dist/*", "excluded"), ("d?st", "excluded"), ("!dist", "kept"), ("!web/dist", "kept"), ("dist\n!web/dist", "kept"),
    ("dist\n!dist", "kept"), ("!dist\ndist", "excluded"), ("# dist: kept on purpose", None), ("docs/dist", None), ("/dist", None),
    ("!docs/dist", None)])
def test_what_counts_as_considered(tmp_path, lines, found):
    (tmp_path / "web/dist").mkdir(parents=True)
    (tmp_path / ".resticignore").write_text(lines + "\n")
    assert resticignore.scan(tmp_path) == resticignore.Caches(["web/dist"] if found is None else [], ["web/dist"] if found == "excluded" else [])


@pytest.mark.parametrize(("lines", "out"), [
    ("node_modules", ["node_modules", "a/node_modules", "a/b/c/node_modules"]),
    ("web/node_modules", []),
    ("b/c", ["a/b/c/node_modules"]),
    ("/node_modules", []),
    ("node_modules\n!node_modules", []),
    ("node_modules\n!a/node_modules", ["node_modules", "a/b/c/node_modules"])])
def test_patterns_match_as_restics_do(tmp_path, lines, out):
    (tmp_path / ".resticignore").write_text(lines + "\n")
    excluded = resticignore.excluder(tmp_path)
    folders = ["node_modules", "a/node_modules", "a/b/c/node_modules"]
    assert [f for f in folders if excluded((*f.split("/"), "index.js"))] == out


def test_a_path_matches_wherever_it_ends(tmp_path):
    (tmp_path / ".resticignore").write_text("web/dist\n")
    excluded = resticignore.excluder(tmp_path)
    assert excluded(("web", "dist", "a")) and excluded(("other", "web", "dist")) and not excluded(("web", "other", "dist"))


def test_links_are_not_followed(tmp_path):
    (tmp_path / "web/dist").mkdir(parents=True)
    (tmp_path / "build").symlink_to(tmp_path / "web")
    assert resticignore.scan(tmp_path).unconsidered == ["web/dist"]


@pytest.mark.skipif(not os.geteuid(), reason="root may read anything")
def test_a_restore_closed_to_whoever_runs_cl9_is_said(tmp_path, capsys):
    """As with a project that has a user of its own: DIR is that user's alone."""
    closed = tmp_path / "closed"
    closed.mkdir(mode=0)
    try:
        snapshot._say_rest(closed)
    finally:
        closed.chmod(0o700)
    assert "is closed to you" in capsys.readouterr().out


def test_a_conversation_that_is_not_there_is_named(sandbox):
    p = project(sandbox)
    (p / ".cl9/state.json").write_text('{"agent": {"session": "gone-session"}}')
    out = first(sandbox, p)
    assert "the conversation is not in it" in out and "gone-session.jsonl" in out
    r = sandbox.cl9("snapshot", "restore", "--to", sandbox.root / "out", cwd=p)
    assert "the conversation is not in it" in r.stdout
    (p / ".cl9/state.json").write_text('{"agent": {"session": "../../outside"}}')
    r = sandbox.cl9("snapshot", "create", cwd=p)
    assert "no name of a conversation" in r.stderr
    assert not list((sandbox.root / "restic").glob("*/*/.cl9/snapshot/conversation/*.jsonl"))


def test_a_folder_of_the_conversation_that_is_a_link_is_not_copied(sandbox):
    p = project(sandbox)
    session = "0f8b6c1e-1111-2222-3333-444455556666"
    (p / ".cl9/state.json").write_text(json.dumps({"agent": {"session": session}}))
    at = claude_folder(sandbox, p)
    at.mkdir(parents=True)
    (at / f"{session}.jsonl").write_text("said")
    elsewhere = sandbox.root / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "private").write_text("private")
    (at / "memory").symlink_to(elsewhere)
    said = first(sandbox, p)
    assert f"warning: {at / 'memory'} is a link" in said, said
    copied = stored(sandbox) / ".cl9/snapshot/conversation"
    assert (copied / f"{session}.jsonl").exists() and not (copied / "memory").exists()


def test_opencode_says_that_it_cannot_take_its_conversation(sandbox):
    p = project(sandbox)
    text = (p / "cl9.toml").read_text()
    assert 'provider = "claude"' in text
    (p / "cl9.toml").write_text(text.replace('provider = "claude"', 'provider = "opencode"'))
    stand_in = sandbox.root / "bin"
    stand_in.mkdir()
    (stand_in / "opencode").write_text("#!/bin/sh\necho 1.2.3\n")
    (stand_in / "opencode").chmod(0o755)
    sandbox.env["PATH"] = f"{stand_in}{os.pathsep}{os.environ['PATH']}"
    out = first(sandbox, p)
    assert "cl9 cannot take the conversation of opencode" in out
    said = json.loads((stored(sandbox) / ".cl9/snapshot/harness.json").read_text())
    assert (said["name"], said["version"]) == ("opencode", "1.2.3") and not (stored(sandbox) / ".cl9/snapshot/conversation").exists()


def test_a_read_only_folder_in_the_notes(sandbox):
    p = project(sandbox)
    notes = sandbox.root / "claude-config/projects" / re.sub(r"[^A-Za-z0-9]", "-", str(p)) / "memory"
    (notes / "kept").mkdir(parents=True)
    (notes / "kept/a.md").write_text("noted")
    (notes / "kept").chmod(0o500)
    first(sandbox, p)
    assert not (p / ".cl9/snapshot").exists()
    sandbox.cl9("snapshot", "create", cwd=p)
    assert not (p / ".cl9/snapshot").exists()
    for name in ("out", "again"):  # also into a folder whose snapshot holds one
        sandbox.cl9("snapshot", "restore", "--to", sandbox.root / name, cwd=p)
        assert (sandbox.root / name / ".cl9/restored/conversation/memory/kept/a.md").read_text() == "noted"
    (notes / "kept").chmod(0o700)
