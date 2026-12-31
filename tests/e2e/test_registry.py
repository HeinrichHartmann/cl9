"""The registry across machines (ADR 0025, openspec specs/registry): `registry import`, `list`, `-p`, `init`, `global doctor`."""

import json
import os
import shutil
import subprocess
import tomllib

import pytest
from machines import Machine, calls, forget_calls, uuid
from test_send import show, start
from test_start import wait_for

pytestmark = pytest.mark.slow

OLD = "2020-01-01T00:00:00+00:00"


@pytest.fixture
def server(sandbox):
    return Machine(sandbox, "server")


def index(home):
    return tomllib.loads((home / "index.toml").read_text())


def seen(sandbox):
    f = sandbox.cl9_home / "state/seen.json"
    return json.loads(f.read_text()) if f.exists() else {}


def entries(sandbox):
    found = index(sandbox.cl9_home).get("remote", [])
    assert all(set(r) == {"uuid", "name", "location", "found", "observed"} for r in found)
    return [(r["name"], r["location"]) for r in found]


def age(sandbox):
    """Put every last seen back, to see what is updated."""
    (sandbox.cl9_home / "state/seen.json").write_text(json.dumps(
        {u: {**row, "seen": OLD} for u, row in seen(sandbox).items()}))


def times(sandbox):
    idx = index(sandbox.cl9_home)
    names = {r["uuid"]: r["name"] for r in [*idx.get("project", []), *idx.get("remote", [])]}
    return {names[u]: row["seen"] for u, row in seen(sandbox).items()}


def imports(sandbox, *locations, **kw):
    return sandbox.cl9("registry", "import", *locations, "--yes", **kw)


def rows(sandbox, *args, **kw):
    return json.loads(sandbox.cl9(*args, "list", "--json", **kw).stdout)


def places(sandbox, **kw):
    return [(r["project"], r["machine"], r["reached"]) for r in rows(sandbox, **kw)]


# ---- import -------------------------------------------------------------------------------------

def test_a_folder_and_a_pattern_the_shell_expands(sandbox, tmp_path):
    mars = sandbox.project("mars")
    venus = sandbox.project("venus")
    for name in ("a", "b", "c"):
        (sandbox.projects / name).mkdir()
    (sandbox.projects / "file.txt").write_text("")
    (sandbox.cl9_home / "index.toml").write_text("")
    r = imports(sandbox, *sorted(sandbox.projects.iterdir()))
    assert "passed over 3 folder(s)" in r.stdout and "added 2" in r.stdout, r.stdout
    assert sorted(p["path"] for p in index(sandbox.cl9_home)["project"]) == [str(mars), str(venus)]
    assert "nothing new" in imports(sandbox, f"{sandbox.projects}/*").stdout  # a quoted pattern
    assert "nothing new" in imports(sandbox, mars).stdout
    assert not calls(sandbox)


def test_import_asks_and_changes_nothing_in_the_project(sandbox):
    mars = sandbox.project("mars")
    manifest = (mars / "cl9.toml").read_text()
    (sandbox.cl9_home / "index.toml").write_text("")
    r = sandbox.cl9("registry", "import", mars, check=False)
    assert r.returncode == 1 and "pass --yes" in r.stderr and "mars" in r.stdout
    assert not index(sandbox.cl9_home).get("project")
    imports(sandbox, mars)
    assert (mars / "cl9.toml").read_text() == manifest
    mars.rename(sandbox.projects / "moved")
    r = sandbox.cl9("registry", "import", sandbox.projects / "moved", check=False)
    assert r.returncode == 1 and "(new location)" in r.stdout and [p["path"] for p in index(sandbox.cl9_home)["project"]] == [str(mars)]
    assert "changed 1" in imports(sandbox, sandbox.projects / "moved").stdout
    assert [p["path"] for p in index(sandbox.cl9_home)["project"]] == [str(sandbox.projects / "moved")]


@pytest.mark.parametrize("what", ["folder", "nothing"])
def test_not_a_project(sandbox, what):
    path = sandbox.projects / "x"
    if what == "folder":
        path.mkdir()
    r = imports(sandbox, path, check=False)
    assert r.returncode == 1 and "is not a cl9 project" in r.stderr, r.stderr


def test_a_copy_is_two_places(sandbox):
    mars = sandbox.project("mars")
    shutil.copytree(mars, sandbox.projects / "copy")
    r = imports(sandbox, sandbox.projects / "copy")  # added, and said: the owner knows which is the project
    assert str(mars) in r.stderr and "two locations" in r.stderr
    assert [p["path"] for p in index(sandbox.cl9_home)["project"]] == [str(mars), str(sandbox.projects / "copy")]


def test_a_machine_twice(sandbox, server):
    venus = server.project("venus")
    there = (server.cl9_home / "index.toml").read_text()
    r = imports(sandbox, "ssh://server")
    assert "added 1" in r.stdout
    assert entries(sandbox) == [("venus", f"ssh://server{venus}")]
    assert (server.cl9_home / "index.toml").read_text() == there
    server.project("io")
    r = imports(sandbox, "ssh://server")
    assert "added 1" in r.stdout and "io" in r.stdout and "venus" not in r.stdout
    assert "nothing new" in imports(sandbox, "ssh://server").stdout


def test_folders_and_patterns_on_another_machine(sandbox, server):
    math = server.home / "Projects/math"
    math.parent.mkdir()
    server.project("math-src")
    (sandbox.projects / "math-src").rename(math)
    server.cl9("doctor", "--fix", cwd=math)
    (math.parent / "not-one").mkdir()
    r = imports(sandbox, "ssh://me@server:2222/~/Projects/*")
    assert "passed over 1" in r.stdout and "added 1" in r.stdout, r.stdout + r.stderr
    assert entries(sandbox) == [("math-src", f"ssh://me@server:2222{math}")]  # `~` is resolved there
    assert calls(sandbox)[-1]["host"] == "me@server"
    r = imports(sandbox, "ssh://server/~/Projects/not-one", check=False)
    assert r.returncode == 1 and "is not a cl9 project" in r.stderr


@pytest.mark.parametrize(("how", "says"), [("down", "not reached"), ("bare", "no cl9")])
def test_no_answer(sandbox, server, how, says):
    mars = sandbox.project("mars")
    server.project("venus")
    (sandbox.cl9_home / "index.toml").write_text("")
    getattr(server, how)()
    r = imports(sandbox, "ssh://server", mars, check=False)
    assert r.returncode == 1 and says in r.stderr, r.stderr
    assert not entries(sandbox) and len(index(sandbox.cl9_home)["project"]) == 1  # the others are added


def test_wrong_locations(sandbox):
    for wrong in ("ssh://", "ssh://-oProxyCommand=id/x", "ssh://server:port/x"):
        r = imports(sandbox, wrong, check=False)
        assert r.returncode == 2 and "not a location" in r.stderr, wrong
    assert not calls(sandbox)


def test_a_folder_that_cannot_be_read_is_not_gone(sandbox, server):
    mars = sandbox.project("mars")
    copy = server.home / "mars"
    shutil.copytree(mars, copy, symlinks=True)
    mars.chmod(0)
    try:
        r = imports(sandbox, f"ssh://server{copy}")
    finally:
        mars.chmod(0o755)
    assert "added 1" in r.stdout and "folder cannot be read" in r.stderr and "two locations" in r.stderr, r.stdout + r.stderr
    assert [p["path"] for p in index(sandbox.cl9_home)["project"]] == [str(mars)]  # nothing is taken from it


def test_a_secret_is_never_typed_visibly(sandbox, server):
    """With a terminal to type in and the output in a pipe, the other machine has no terminal to switch the echo off."""
    venus = server.project("venus")
    imports(sandbox, f"ssh://server{venus}")
    forget_calls(sandbox)
    ours, theirs = os.openpty()
    try:
        r = subprocess.run([sandbox.env["CL9_BIN"], "-p", "venus", "secrets", "set", "TOKEN"], env=sandbox.env, stdin=theirs, capture_output=True, text=True,
                           check=False)
    finally:
        os.close(ours)
        os.close(theirs)
    assert r.returncode == 2 and "would show on the screen" in r.stderr and not calls(sandbox), r.stderr


def test_two_places_on_two_machines(sandbox, server):
    venus = server.project("venus")
    manifest = (venus / "cl9.toml").read_text()
    moon = Machine(sandbox, "moon")
    (moon.cl9_home / "index.toml").write_text((server.cl9_home / "index.toml").read_text())
    imports(sandbox, "ssh://server")
    r = sandbox.cl9("registry", "import", "ssh://moon", check=False)  # not agreed to: nothing is added
    assert r.returncode == 1 and f"ssh://server{venus}" in r.stderr and f"ssh://moon{venus}" in r.stdout, r.stdout + r.stderr
    server.down()
    r = sandbox.cl9("registry", "import", "ssh://moon", check=False)
    assert "not reached" in r.stderr
    server.up()
    shutil.rmtree(venus)  # one folder for both fake machines: the other has it elsewhere
    there = moon.project("venus2")
    (there / "cl9.toml").write_text(manifest)
    r = imports(sandbox, f"ssh://moon{there}")
    assert "changed 1" in r.stdout, r.stdout + r.stderr
    assert entries(sandbox) == [("venus", f"ssh://moon{there}")]


# ---- init ---------------------------------------------------------------------------------------

def test_init_on_a_server(sandbox, server):
    r = sandbox.cl9("init", "ssh://server/~/math", "-t", "research", "--tasks", "none")
    math = server.home / "math"
    assert f"added ssh://server{math}" in r.stdout, r.stdout + r.stderr
    assert entries(sandbox) == [("math", f"ssh://server{math}")]
    assert [p["uuid"] for p in index(server.cl9_home)["project"]] == [uuid(math)]
    assert [(p["uuid"], p["path"]) for p in rows(sandbox)] == [(uuid(math), str(math))]
    assert "math" in server.cl9("list").stdout


def test_init_that_cannot_be(sandbox, server):
    for location in ("ssh://server", "ssh://server/~/a/b"):
        r = sandbox.cl9("init", location, "-t", "research", check=False)
        assert r.returncode == 2, (location, r.stderr)
    assert not (server.home / "a").exists() and not (sandbox.cl9_home / "index.toml").exists()
    r = sandbox.cl9("--local", "init", "ssh://server/~/math", "-t", "research", check=False)
    assert r.returncode == 2


def test_init_makes_the_last_folder(sandbox):
    new = sandbox.projects / "new"
    r = sandbox.cl9("init", new, "-t", "research", "--tasks", "none", "--dry-run")
    assert "would be made" in r.stdout and not new.exists()
    sandbox.cl9("init", new, "-t", "research", "--tasks", "none")
    assert tomllib.loads((new / "cl9.toml").read_text())["name"] == "new"
    assert sandbox.cl9("init", sandbox.projects / "no/such", "-t", "research", check=False).returncode == 2


# ---- one list -----------------------------------------------------------------------------------

def test_without_entries_elsewhere_nothing_is_new(sandbox):
    sandbox.project("mars")
    assert set(rows(sandbox)[0]) == {"project", "uuid", "agent", "outdated", "path"}
    assert "NODE" not in sandbox.cl9("list").stdout
    assert "mars" in sandbox.cl9("-p", "mars", "info").stdout
    assert sandbox.cl9("global", "doctor").returncode == 0
    assert not calls(sandbox)


def test_one_list(sandbox, server):
    mars = sandbox.project("mars")
    before = sandbox.cl9("list", "--json").stdout
    venus = server.project("venus")
    imports(sandbox, "ssh://server")
    assert sandbox.cl9("--local", "list", "--json").stdout == before
    assert "NODE" not in sandbox.cl9("--local", "list").stdout
    assert [(r["project"], r["machine"], r["reached"], r["problem"], bool(r["seen"]), r["uuid"], r["path"]) for r in rows(sandbox)] == [
        ("mars", "local", True, "", True, uuid(mars), str(mars)), ("venus", "server", True, "", True, uuid(venus), str(venus))]
    out = sandbox.cl9("list").stdout.splitlines()
    assert out[0].split() == ["PROJECT", "UUID", "NODE", "AGENT", "PATH"] and out[2].split()[2] == "server"
    before = (sandbox.cl9_home / "index.toml").read_text()
    server.project("io")
    for args in (["list"], ["registry", "refresh"]):
        r = sandbox.cl9(*args)
        assert "io " not in r.stdout + r.stderr and [n for n, _ in entries(sandbox)] == ["venus"], args
    assert calls(sandbox)[-1]["command"].endswith(f"cl9 --local _look --json -- {venus}")  # only what is in the registry


def test_two_machines_that_know_each_other(sandbox, server):
    sandbox.project("mars")
    server.project("venus")
    imports(sandbox, "ssh://server")
    laptop = sandbox.ssh / "laptop"  # this machine, as the server reaches it
    home = sandbox.root / "laptop"
    (home / ".local/bin").mkdir(parents=True)
    (home / ".local/bin/cl9").symlink_to(sandbox.env["CL9_BIN"])
    (home / ".cl9").symlink_to(sandbox.cl9_home)
    laptop.write_text(str(home))
    server.cl9("registry", "import", "ssh://laptop", "--yes")
    assert [(n, m) for n, m, _ in places(sandbox)] == [("mars", "local"), ("venus", "server")]
    forget_calls(sandbox)
    sandbox.cl9("list")
    assert [c["host"] for c in calls(sandbox)] == ["server"]  # it asks nobody


def test_not_reached(sandbox, server):
    sandbox.project("mars")
    server.project("venus")
    moon = Machine(sandbox, "moon")
    moon.project("io")
    imports(sandbox, "ssh://server", "ssh://moon")
    server.down()
    assert places(sandbox) == [("io", "moon", True), ("mars", "local", True), ("venus", "server", False)]
    r = sandbox.cl9("list")
    assert "server (not reached since 2" in r.stdout and "Connection refused" in r.stderr
    server.up()
    server.mode("slow")
    got = rows(sandbox, env={"CL9_SSH_TIMEOUT": "3"})
    assert [(p["project"], p["reached"], bool(p["seen"])) for p in got] == [("io", True, True), ("mars", True, True), ("venus", False, True)]


def test_what_a_machine_answers_is_data(sandbox, server):
    venus = server.project("venus")
    imports(sandbox, "ssh://server")
    moon = Machine(sandbox, "moon")
    moon.project("io")
    imports(sandbox, "ssh://moon")
    before = entries(sandbox)
    row = {"asked": str(venus), "path": str(venus), "project": "evil\x1b[31m\nname", "uuid": uuid(venus), "agent": "\x07idle",
           "outdated": False, "problem": "", "more": "a later version's field"}
    for wrong in ("not json", "{}", '[{"project": 1}]', json.dumps([{**row, "uuid": "-x"}]),
                  json.dumps([{**row, "path": "relative"}]), "[" * 100000):
        server.mode("answer", wrong)
        r = sandbox.cl9("list")
        assert "server: wrong answer" in r.stderr and "io" in r.stdout, wrong[:40]
        assert entries(sandbox) == before
    server.mode("answer", json.dumps([row]))
    sandbox.cl9("registry", "refresh")
    got = next(r for r in rows(sandbox) if r["machine"] == "server")
    assert (got["project"], got["agent"]) == ("evil[31mname", "idle")
    assert ("evil[31mname", f"ssh://server{venus}") in entries(sandbox)


# ---- a command for one project anywhere ---------------------------------------------------------

ODD = ["a 'b' $HOME; *", "", '"q"', "two\nlines", "--", "-p", "--local", "`id`", "$(id)", "ü \\ é", "~"]


def test_exit_code_output_and_arguments_are_unchanged(sandbox, server):
    venus = server.project("venus")
    imports(sandbox, "ssh://server")
    words = ["run", "--", "printf", "[%s]\\n", *ODD]
    assert sandbox.cl9("-p", "venus", *words).stdout == "".join(f"[{w}]\n" for w in ODD)
    words = ["run", "printf", "[%s]\\n", "x", "--", "y", "--", "z"]  # as there, whatever click makes of them
    assert sandbox.cl9("-p", uuid(venus)[:4], *words).stdout == server.cl9("-p", "venus", *words).stdout
    r = sandbox.cl9("-p", "venus", "run", "--", "sh", "-c", "echo out; echo err >&2; exit 7", check=False)
    assert (r.returncode, r.stdout, r.stderr) == (7, "out\n", "err\n")
    assert sandbox.cl9("-p", "VENUS", "info", "--json").stdout == server.cl9("-p", "venus", "info", "--json").stdout
    assert sandbox.cl9("-p", "venus", "run", "--", "pwd").stdout.strip() == str(venus)
    assert calls(sandbox)[-1]["command"].endswith(f"cl9 --local _at {venus} {uuid(venus)} run -- pwd")
    assert not calls(sandbox)[-1]["tty"]


def test_stdin_and_files(sandbox, server, tmp_path):
    server.project("venus", tasks_provider="beads")
    imports(sandbox, "ssh://server")
    sandbox.cl9("-p", "venus", "task", "create", "from stdin", "-f", "-", input="the text\n")
    assert "from stdin" in sandbox.cl9("-p", "venus", "run", "--", sandbox.bd, "list").stdout
    assert sandbox.cl9("-p", "venus", "run", "--", "cat", input="piped\n").stdout == "piped\n"
    note = tmp_path / "note.md"
    note.write_text("x")
    for args in (["task", "create", "t", "-f", note], ["msg", "reply", "m", "--file", note], ["task", "create", "t", f"-f{note}"]):
        forget_calls(sandbox)
        r = sandbox.cl9("-p", "venus", *args, check=False)
        assert r.returncode == 2 and "`-f - < FILE`" in r.stderr and not calls(sandbox), args


def test_send_reaches_the_agent_as_typed(sandbox, server, tmux):
    server.has_tmux()
    venus = server.project("venus")
    f = venus / "cl9.toml"
    f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"'))
    server.cl9("activate", cwd=venus)
    imports(sandbox, "ssh://server")
    start(sandbox, venus, **server.env)
    text = "a 'b' $HOME; *"
    msg = sandbox.cl9("-p", "venus", "send", text).stdout.strip()
    wait_for(lambda: show(sandbox, venus, msg)["replied"])
    assert (venus / f".cl9/msgs/{msg}.sent").read_text().count(text) == 1


def test_a_local_project_waits_for_no_network(sandbox, server):
    mars = sandbox.project("mars")
    server.project("venus")
    imports(sandbox, "ssh://server")
    server.down()
    forget_calls(sandbox)
    assert sandbox.cl9("-p", "mars", "run", "--", "pwd").stdout.strip() == str(mars)
    assert sandbox.cl9("--local", "-p", "venus", "info", check=False).returncode == 1
    assert not calls(sandbox)
    r = sandbox.cl9("-p", "venus", "run", "--", "true", check=False)
    assert r.returncode == 1 and "server: not reached, nothing ran" in r.stderr


def test_not_at_its_location(sandbox, server):
    venus = server.project("venus")
    imports(sandbox, "ssh://server")
    before = (sandbox.cl9_home / "index.toml").read_text()
    there = sandbox.projects / "elsewhere"
    venus.rename(there)
    server.cl9("doctor", "--fix", cwd=there)  # that machine knows where it is; this one is not told
    age(sandbox)
    for make in (lambda: None, lambda: server.project("venus")):  # gone, then another project there
        make()
        r = sandbox.cl9("-p", "venus", "run", "--", "touch", "ran.txt", check=False)
        assert r.returncode == 1 and "cl9 registry import" in r.stderr and "nothing ran" in r.stderr, r.stderr
        assert not (venus / "ran.txt").exists() and not (there / "ran.txt").exists()
        sandbox.cl9("list")
        assert (sandbox.cl9_home / "index.toml").read_text() == before and times(sandbox)["venus"] == OLD
    assert "another project there" in sandbox.cl9("list").stdout
    assert "changed 1" in imports(sandbox, f"ssh://server{there}").stdout
    assert sandbox.cl9("-p", "venus", "run", "--", "pwd").stdout.strip() == str(there)


def test_imported_by_its_folder_and_not_registered_there(sandbox, server):
    venus = server.project("venus")
    (server.cl9_home / "index.toml").write_text("")
    imports(sandbox, f"ssh://server{venus}")
    assert places(sandbox) == [("venus", "server", True)]
    assert sandbox.cl9("-p", "venus", "run", "--", "pwd").stdout.strip() == str(venus)


def test_global_doctor_removes_nothing(sandbox, server):
    venus = server.project("venus")
    moon = Machine(sandbox, "moon")
    moon.project("io")
    imports(sandbox, "ssh://server", "ssh://moon")
    shutil.rmtree(venus)
    assert "server (nothing at the location" in sandbox.cl9("list").stdout
    moon.down()
    before = (sandbox.cl9_home / "index.toml").read_text()
    r = sandbox.cl9("global", "doctor", "--fix")
    assert f"ssh://server{venus}: nothing at the location" in r.stdout and "moon: not reached" in r.stdout, r.stdout
    assert (sandbox.cl9_home / "index.toml").read_text() == before


# ---- last seen ----------------------------------------------------------------------------------

def listed(sandbox, *args):
    return json.loads(sandbox.cl9(*args, "registry", "list", "--json").stdout)


def test_registry_list_asks_nobody(sandbox, server):
    mars = sandbox.project("mars")
    venus = server.project("venus")
    imports(sandbox, "ssh://server")
    server.down()
    forget_calls(sandbox)
    got = listed(sandbox)
    assert [(e["name"], e["uuid"], e["location"], bool(e["seen"])) for e in got] == [
        ("mars", uuid(mars), str(mars), True), ("venus", uuid(venus), f"ssh://server{venus}", True)]
    assert sandbox.cl9("registry", "list").stdout.split()[:4] == ["NAME", "UUID", "LOCATION", "LAST"] or \
        sandbox.cl9("registry", "list").stdout.split()[:4] == ["NAME", "UUID", "LOCATION", "SEEN"]
    assert [e["name"] for e in listed(sandbox, "--local")] == ["mars"]
    assert not calls(sandbox)
    (sandbox.cl9_home / "state/seen.json").write_text("{broken")
    assert [(e["name"], e["seen"]) for e in listed(sandbox)] == [("mars", None), ("venus", None)]


@pytest.mark.parametrize("command", [["-p", "venus", "info"], ["list"], ["registry", "refresh"]])
def test_every_contact_is_noted(sandbox, server, command):
    sandbox.project("mars")
    server.project("venus")
    imports(sandbox, "ssh://server")
    age(sandbox)
    sandbox.cl9(*command)
    assert times(sandbox)["venus"] != OLD
    assert (times(sandbox)["mars"] != OLD) == (command[0] != "-p")
    age(sandbox)
    sandbox.cl9("-p", "mars", "info")
    assert times(sandbox)["mars"] != OLD and times(sandbox)["venus"] == OLD
    assert listed(sandbox)[1]["seen"] == OLD


def test_refresh_with_a_machine_off(sandbox, server):
    sandbox.project("mars")
    server.project("venus")
    moon = Machine(sandbox, "moon")
    moon.project("io")
    imports(sandbox, "ssh://server", "ssh://moon")
    age(sandbox)
    server.down()
    venus_before = next(r for r in index(sandbox.cl9_home)["remote"] if r["name"] == "venus")
    r = sandbox.cl9("registry", "refresh", check=False)
    assert r.returncode == 1 and "venus" in r.stdout and "not reached" in r.stdout and "1 could not be looked at" in r.stdout
    assert "io" not in r.stdout and times(sandbox)["venus"] == OLD and OLD not in (times(sandbox)["io"], times(sandbox)["mars"])
    assert next(r for r in index(sandbox.cl9_home)["remote"] if r["name"] == "venus") == venus_before
    server.up()
    server.bare()
    assert "no cl9 there" in sandbox.cl9("registry", "refresh", check=False).stdout


def test_refresh_says_what_is_wrong_at_the_location(sandbox, server):
    mars = sandbox.project("mars")
    venus = server.project("venus")
    io = server.project("io")
    imports(sandbox, "ssh://server")
    age(sandbox)
    venus.chmod(0)
    mars.chmod(0)
    try:
        r = sandbox.cl9("registry", "refresh", check=False)
    finally:
        venus.chmod(0o755)
        mars.chmod(0o755)
    assert r.returncode == 1 and r.stdout.count("folder cannot be read") == 2 and "2 could not be looked at" in r.stdout, r.stdout + r.stderr
    assert times(sandbox)["venus"] == OLD and times(sandbox)["io"] != OLD
    shutil.rmtree(io)
    assert "stopped: nothing at the location" in sandbox.cl9("registry", "refresh").stdout
    assert sandbox.cl9("registry", "refresh").stdout.strip() == "all looked at"


def test_several_fit(sandbox, server):
    for where in ("a", "b"):
        (sandbox.projects / where).mkdir()
    mars = sandbox.project("a/mars")
    other = server.project("b/mars")
    imports(sandbox, "ssh://server")
    r = sandbox.cl9("-p", "mars", "run", "--", "touch", "ran.txt", check=False)
    assert r.returncode == 1 and "several projects" in r.stderr and str(mars) in r.stderr and f"ssh://server{other}" in r.stderr
    assert not list(sandbox.projects.rglob("ran.txt"))
    sandbox.cl9("-p", uuid(other)[:8], "run", "--", "touch", "ran.txt")
    assert (other / "ran.txt").exists() and not (mars / "ran.txt").exists()


def test_one_uuid_in_two_places(sandbox, server):
    mars = sandbox.project("mars")
    venus = server.project("venus")
    imports(sandbox, "ssh://server")
    idx = sandbox.cl9_home / "index.toml"
    idx.write_text(idx.read_text().replace(uuid(venus), uuid(mars)))  # by hand
    shutil.copy(mars / "cl9.toml", venus / "cl9.toml")  # as after a copy of the whole folder
    r = sandbox.cl9("list")
    assert f"error: {uuid(mars)} is active at two locations: {mars}, ssh://server{venus}" in r.stderr, r.stderr
    for which in ("mars", uuid(mars)):
        r = sandbox.cl9("-p", which, "run", "--", "touch", "ran.txt", check=False)
        assert r.returncode == 1 and "one uuid is in several places" in r.stderr
    assert not (mars / "ran.txt").exists()


def test_broken_off(sandbox, server):
    venus = server.project("venus")
    imports(sandbox, "ssh://server")
    server.mode("drop")
    forget_calls(sandbox)
    r = sandbox.cl9("-p", "venus", "run", "--", "touch", "ran.txt", check=False)
    assert r.returncode == 1 and "not known whether" in r.stderr and (venus / "ran.txt").exists()
    assert sum("touch" in c["command"] for c in calls(sandbox)) == 1  # not tried again


def test_what_p_refuses_before_anything_is_asked(sandbox, server):
    server.project("venus")
    imports(sandbox, "ssh://server")
    forget_calls(sandbox)
    for args in (["list"], ["registry", "import", "x"], ["doctor", "."], ["_look"], ["_at", "/", "x", "info"], ["migrate", "isolation", "none"]):
        assert sandbox.cl9("-p", "venus", *args, check=False).returncode == 2 and not calls(sandbox), args


def test_at_takes_only_that_project_and_only_its_commands(sandbox):
    mars = sandbox.project("mars")
    r = sandbox.cl9("--local", "_at", mars, "not-its-uuid", "run", "--", "touch", "ran.txt", check=False)
    assert r.returncode == 96 and not (mars / "ran.txt").exists()
    (sandbox.cl9_home / "index.toml").write_text("")  # the registry there is not asked
    assert sandbox.cl9("--local", "_at", mars, uuid(mars), "run", "--", "pwd").stdout.strip() == str(mars)
    for words in (["list"], ["doctor", "/"]):
        assert sandbox.cl9("--local", "_at", mars, uuid(mars), *words, check=False).returncode == 2, words


def test_a_project_that_has_moved_away_is_not_imported(sandbox):
    mars = sandbox.project("mars")
    (sandbox.cl9_home / "index.toml").write_text("")
    (mars / ".cl9/migration.json").write_text(json.dumps({"what": "location", "target": "ssh://x/y", "moved": True}))
    r = imports(sandbox, mars, check=False)
    assert r.returncode == 1 and not index(sandbox.cl9_home).get("project")


def test_local_commands_stay_local(sandbox, server):
    sandbox.project("mars")
    server.project("venus")
    imports(sandbox, "ssh://server")
    forget_calls(sandbox)
    for args in (["--local", "broadcast", "info"], ["broadcast", "--local", "info"]):
        assert "on 1 projects" in sandbox.cl9(*args).stdout
    assert sandbox.cl9("broadcast", "--local", "-p", "venus", "info", check=False).returncode == 1
    assert "on 1 projects" in sandbox.cl9("broadcast", "-p", "mars", "info").stdout
    sandbox.cl9("doctor", cwd=sandbox.projects / "mars", check=False)
    assert not calls(sandbox)


# ---- facts, and a state read from them (ADR 0031 §7) ---------------------------------------------

def states(sandbox, *args):
    return {(r["name"], r["location"]): r["state"] for r in listed(sandbox, *args)}


def test_a_folder_removed_by_hand(sandbox):
    mars = sandbox.project("mars")
    gone = uuid(mars)
    shutil.rmtree(mars)
    assert states(sandbox) == {("mars", str(mars)): "active"}  # until it is observed
    r = sandbox.cl9("registry", "refresh")
    assert "stopped: nothing at the location" in r.stdout, r.stdout
    assert rows(sandbox) == []
    assert [(p["uuid"], p["state"], p["project"]) for p in rows_all(sandbox)] == [(gone, "stopped", "mars")]
    assert "stopped" in sandbox.cl9("list", "--all").stdout
    assert states(sandbox) == {("mars", str(mars)): "stopped"}
    assert sandbox.cl9("registry", "refresh").stdout.strip() == "all looked at"  # nothing new, and nothing is removed
    assert sandbox.cl9("global", "doctor").returncode == 0 and len(index(sandbox.cl9_home)["project"]) == 1
    assert "on 0 projects" in sandbox.cl9("broadcast", "info").stdout


def rows_all(sandbox):
    return json.loads(sandbox.cl9("list", "--all", "--json").stdout)


def test_a_node_that_does_not_answer_changes_nothing(sandbox, server):
    venus = server.project("venus")
    imports(sandbox, "ssh://server")
    before = (sandbox.cl9_home / "index.toml").read_text()
    server.down()
    r = sandbox.cl9("registry", "refresh", check=False)
    assert r.returncode == 1 and "not reached" in r.stdout
    assert (sandbox.cl9_home / "index.toml").read_text() == before
    assert states(sandbox) == {("venus", f"ssh://server{venus}"): "unknown"}
    assert "not reached since 2" in sandbox.cl9("list").stdout
    assert [p["state"] for p in rows_all(sandbox)] == ["unknown"]
    server.up()
    sandbox.cl9("registry", "refresh")
    assert list(states(sandbox).values()) == ["active"]


def test_a_retired_node_and_a_project_imported_elsewhere(sandbox, server):
    venus = server.project("venus")
    io = server.project("io")
    imports(sandbox, "ssh://server")
    manifest = (venus / "cl9.toml").read_text()
    server.down()
    assert "no project on ssh://moon" in sandbox.cl9("registry", "retire", "ssh://moon", check=False).stderr
    assert "2 project(s) stopped" in sandbox.cl9("registry", "retire", "ssh://server").stdout
    assert rows(sandbox) == [] and set(states(sandbox).values()) == {"stopped"}
    assert venus.exists() and io.exists()
    here = sandbox.projects / "here"
    here.mkdir()
    (here / "cl9.toml").write_text(manifest)
    r = imports(sandbox, here)
    assert "changed 1" in r.stdout and not r.stderr, r.stdout + r.stderr
    assert states(sandbox) == {("venus", str(here)): "active", ("io", f"ssh://server{io}"): "stopped"}
    server.up()  # it answers again: what is there is shown, and the node stays retired
    r = sandbox.cl9("registry", "refresh")
    assert "its node is retired, and it is there" in r.stdout
    assert states(sandbox)[("io", f"ssh://server{io}")] == "stopped"
    assert "changed 1" in imports(sandbox, f"ssh://server{io}").stdout  # imported from there: the node is back
    assert set(states(sandbox).values()) == {"active"} and "node" not in index(sandbox.cl9_home)


def test_one_import_from_a_retired_node_brings_back_only_that(sandbox, server):
    venus = server.project("venus")
    io = server.project("io")
    imports(sandbox, "ssh://server")
    sandbox.cl9("registry", "retire", "ssh://server")
    assert "changed 1" in imports(sandbox, f"ssh://server{venus}").stdout
    assert states(sandbox) == {("venus", f"ssh://server{venus}"): "active", ("io", f"ssh://server{io}"): "stopped"}
    assert "node" not in index(sandbox.cl9_home)
    assert "found again" in sandbox.cl9("registry", "refresh").stdout
    assert set(states(sandbox).values()) == {"active"}


@pytest.mark.parametrize(("closed", "mode"), [(".cl9", 0), ("cl9.toml", 0), (".", 0o400), (".cl9 of standard 5", 0)])
def test_what_may_not_be_looked_at_is_not_gone(sandbox, closed, mode):
    mars = sandbox.project("mars")
    if closed == ".cl9 of standard 5":  # its only manifest is in the closed folder
        (mars / ".cl9").mkdir(exist_ok=True)
        (mars / "cl9.toml").rename(mars / ".cl9/project.toml")
        closed = ".cl9"
    path = mars / closed
    if closed == ".cl9":
        path.mkdir(exist_ok=True)
    before, was = (sandbox.cl9_home / "index.toml").read_text(), path.stat().st_mode
    path.chmod(mode)
    try:
        r = sandbox.cl9("registry", "refresh", check=False)
    finally:
        path.chmod(was)
    assert "stopped" not in r.stdout and "Traceback" not in r.stderr, r.stdout + r.stderr
    assert index(sandbox.cl9_home)["project"][0]["found"] and list(states(sandbox).values()) == ["active"]
    if r.returncode:  # it could not be told: nothing is noted
        assert "cannot be read" in r.stdout and (sandbox.cl9_home / "index.toml").read_text() == before


def test_forget(sandbox):
    mars = sandbox.project("mars")
    venus = sandbox.project("venus")
    r = sandbox.cl9("registry", "forget", uuid(mars)[:8])
    assert "forgotten" in r.stdout and "mars" in r.stdout
    assert list(states(sandbox)) == [("venus", str(venus))] and (mars / "cl9.toml").exists()
    assert sandbox.cl9("registry", "forget", uuid(mars), check=False).returncode == 1


def test_two_active_locations(sandbox):
    mars = sandbox.project("mars")
    clone = sandbox.projects / "clone"
    shutil.copytree(mars, clone)
    r = imports(sandbox, clone)
    assert "added 1" in r.stdout and "two locations" in r.stderr, r.stdout + r.stderr
    r = sandbox.cl9("list")
    assert "active at two locations" in r.stderr and str(clone) in r.stderr and str(mars) in r.stderr
    for where in (mars, clone):
        r = sandbox.cl9("doctor", cwd=where, check=False)
        assert r.returncode == 1 and "active at two locations" in r.stdout, r.stdout
    r = sandbox.cl9("global", "doctor", check=False)
    assert r.returncode == 1 and "active at two locations" in r.stdout
    r = sandbox.cl9("-p", "mars", "run", "--", "true", check=False)
    assert r.returncode == 1 and "several places" in r.stderr
    shutil.rmtree(clone)
    sandbox.cl9("registry", "refresh")
    assert sandbox.cl9("global", "doctor").returncode == 0
    assert sandbox.cl9("-p", "mars", "run", "--", "pwd").stdout.strip() == str(mars)


def test_a_copy_in_an_archive_is_not_registered(sandbox):
    mars = sandbox.project("mars")
    (sandbox.projects / "archive").mkdir()
    old = sandbox.projects / "archive/mars"
    shutil.copytree(mars, old)
    before = (sandbox.cl9_home / "index.toml").read_text()
    for args in (["doctor"], ["doctor", "--fix"], ["info"]):
        r = sandbox.cl9(*args, cwd=old, check=False)
        assert "cl9 registry import ." in r.stdout + r.stderr, args
        assert (sandbox.cl9_home / "index.toml").read_text() == before, args
    assert "registry import" not in sandbox.cl9("info", cwd=mars).stderr


def test_only_init_and_import_register(sandbox):
    mars = sandbox.project("mars")
    (sandbox.cl9_home / "index.toml").write_text("")
    r = sandbox.cl9("doctor", "--fix", cwd=mars, check=False)
    assert "not registered here: `cl9 registry import .`" in r.stdout and not (sandbox.cl9_home / "index.toml").read_text()
    sandbox.cl9("registry", "import", ".", "--yes", cwd=mars)
    assert [p["path"] for p in index(sandbox.cl9_home)["project"]] == [str(mars)]


def test_the_index_of_before_is_converted_once(sandbox):
    mars = sandbox.project("mars")
    path = sandbox.cl9_home / "index.toml"
    before = (f'[[project]]\nuuid = "{uuid(mars)}"\npath = "{mars}"\nregistered = "{OLD}"\n\n'
              '[[remote]]\nuuid = "25404251-2375-4000-8000-000000000000"\nlocation = "ssh://server/x"\n')
    path.write_text(before)
    (sandbox.cl9_home / "state/seen.json").write_text(json.dumps(
        {"25404251-2375-4000-8000-000000000000": {"seen": OLD, "name": "venus"}}))
    shutil.rmtree(sandbox.cl9_home / "backups", ignore_errors=True)
    assert list(states(sandbox)) == [("mars", str(mars)), ("venus", "ssh://server/x")]
    after = path.read_text()
    found = tomllib.loads(after)
    assert found["format"] == 2 and found["remote"][0] == {"uuid": "25404251-2375-4000-8000-000000000000", "name": "venus",
                                                          "location": "ssh://server/x", "found": True, "observed": OLD}
    assert [b.read_text() for b in (sandbox.cl9_home / "backups").glob("*/index.toml")] == [before]
    states(sandbox)
    assert path.read_text() == after and len(list((sandbox.cl9_home / "backups").iterdir())) == 1


def test_a_conversion_that_cannot_be_saved_is_backed_up_once(sandbox):
    mars = sandbox.project("mars")
    before = f'[[project]]\nuuid = "{uuid(mars)}"\npath = "{mars}"\n'
    (sandbox.cl9_home / "index.toml").write_text(before)
    backups = sandbox.cl9_home / "backups"
    shutil.rmtree(backups, ignore_errors=True)
    backups.mkdir()
    sandbox.cl9_home.chmod(0o500)  # the backup can be made, the index not replaced
    try:
        for _ in range(3):
            assert list(states(sandbox)) == [("mars", str(mars))]
    finally:
        sandbox.cl9_home.chmod(0o755)
    assert (sandbox.cl9_home / "index.toml").read_text() == before
    assert [b.read_text() for b in backups.glob("*/index.toml")] == [before]


def test_refresh_of_an_index_with_numbers_says_that_nothing_is_written(sandbox):
    mars = sandbox.project("mars")
    before = f'next_id = 2\n\n[[project]]\nid = 1\nuuid = "{uuid(mars)}"\npath = "{mars}"\n'
    (sandbox.cl9_home / "index.toml").write_text(before)
    shutil.rmtree(mars)
    r = sandbox.cl9("registry", "refresh", check=False)
    assert r.returncode == 1 and "stopped" not in r.stdout and "nothing was written" in r.stderr, r.stdout + r.stderr
    assert (sandbox.cl9_home / "index.toml").read_text() == before
