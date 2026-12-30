"""The registry across machines (ADR 0025, openspec specs/registry): `registry import`, `list`, `-p`, `init`, `global doctor`."""

import json
import shutil
import tomllib

import pytest
from machines import Machine, calls, forget_calls, uuid
from test_send import show, start
from test_start import wait_for


@pytest.fixture
def server(sandbox):
    return Machine(sandbox, "server")


def index(home):
    return tomllib.loads((home / "index.toml").read_text())


def entries(sandbox):
    return [(r["name"], r["location"]) for r in index(sandbox.cl9_home).get("remote", [])]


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
    manifest = (mars / ".cl9/project.toml").read_text()
    (sandbox.cl9_home / "index.toml").write_text("")
    r = sandbox.cl9("registry", "import", mars, check=False)
    assert r.returncode == 1 and "pass --yes" in r.stderr and "mars" in r.stdout
    assert not index(sandbox.cl9_home).get("project")
    imports(sandbox, mars)
    assert (mars / ".cl9/project.toml").read_text() == manifest
    mars.rename(sandbox.projects / "moved")  # a new location of a known one needs no answer
    assert "(new location)" in sandbox.cl9("registry", "import", sandbox.projects / "moved").stdout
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
    r = imports(sandbox, sandbox.projects / "copy", check=False)
    assert r.returncode == 1 and str(mars) in r.stderr and "copy" in r.stderr
    assert [p["path"] for p in index(sandbox.cl9_home)["project"]] == [str(mars)]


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
    (server.cl9_home / "index.toml").write_text("")
    r = imports(sandbox, "ssh://server/~/Projects/math", check=False)
    assert r.returncode == 1 and "not in that machine's registry" in r.stderr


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


def test_two_places_on_two_machines(sandbox, server):
    venus = server.project("venus")
    moon = Machine(sandbox, "moon")
    (moon.cl9_home / "index.toml").write_text((server.cl9_home / "index.toml").read_text())
    imports(sandbox, "ssh://server")
    r = imports(sandbox, "ssh://moon", check=False)
    assert r.returncode == 1 and f"ssh://server{venus}" in r.stderr and f"ssh://moon{venus}" in r.stderr, r.stderr
    server.down()
    r = imports(sandbox, "ssh://moon", check=False)
    assert r.returncode == 1 and "not reached" in r.stderr
    server.up()
    (server.cl9_home / "index.toml").write_text("")  # gone from there: it has moved
    assert "added 1" in imports(sandbox, "ssh://moon").stdout
    assert entries(sandbox) == [("venus", f"ssh://moon{venus}")]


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
    assert tomllib.loads((new / ".cl9/project.toml").read_text())["name"] == "new"
    assert sandbox.cl9("init", sandbox.projects / "no/such", "-t", "research", check=False).returncode == 2


# ---- one list -----------------------------------------------------------------------------------

def test_without_entries_elsewhere_nothing_is_new(sandbox):
    sandbox.project("mars")
    assert set(rows(sandbox)[0]) == {"project", "uuid", "agent", "outdated", "path"}
    assert "MACHINE" not in sandbox.cl9("list").stdout
    assert "mars" in sandbox.cl9("-p", "mars", "info").stdout
    assert sandbox.cl9("global", "doctor").returncode == 0
    assert not calls(sandbox)


def test_one_list(sandbox, server):
    mars = sandbox.project("mars")
    before = sandbox.cl9("list", "--json").stdout
    venus = server.project("venus")
    imports(sandbox, "ssh://server")
    assert sandbox.cl9("--local", "list", "--json").stdout == before
    assert "MACHINE" not in sandbox.cl9("--local", "list").stdout
    assert [(r["project"], r["machine"], r["reached"], r["gone"], r["seen"], r["uuid"], r["path"]) for r in rows(sandbox)] == [
        ("mars", "local", True, False, None, uuid(mars), str(mars)), ("venus", "server", True, False, None, uuid(venus), str(venus))]
    out = sandbox.cl9("list").stdout.splitlines()
    assert out[0].split() == ["PROJECT", "UUID", "MACHINE", "AGENT", "PATH"] and out[2].split()[2] == "server"
    server.project("io")
    assert "1 more on server: `cl9 registry import ssh://server`" in sandbox.cl9("list").stdout
    r = sandbox.cl9("list", "--json")
    assert "1 more on server" in r.stderr and len(json.loads(r.stdout)) == 2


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
    r = sandbox.cl9("list")
    assert "more on" not in r.stdout and [c["host"] for c in calls(sandbox)] == ["server"]  # it asks nobody


def test_not_reached(sandbox, server):
    sandbox.project("mars")
    server.project("venus")
    moon = Machine(sandbox, "moon")
    moon.project("io")
    imports(sandbox, "ssh://server", "ssh://moon")
    server.down()
    assert places(sandbox) == [("io", "moon", True), ("mars", "local", True), ("venus", "server", False)]
    r = sandbox.cl9("list")
    assert "server (not reached, seen 2" in r.stdout and "Connection refused" in r.stderr
    server.up()
    server.mode("slow")
    got = rows(sandbox, env={"CL9_SSH_TIMEOUT": "3"})
    assert [(p["project"], p["reached"], bool(p["seen"])) for p in got] == [("io", True, False), ("mars", True, False), ("venus", False, True)]


def test_what_a_machine_answers_is_data(sandbox, server):
    server.project("venus")
    imports(sandbox, "ssh://server")
    moon = Machine(sandbox, "moon")
    moon.project("io")
    imports(sandbox, "ssh://moon")
    venus = entries(sandbox)
    row = {"project": "evil\x1b[31m\nname", "uuid": next(r["uuid"] for r in rows(sandbox) if r["project"] == "venus"),
           "agent": "\x07idle", "outdated": False, "path": "/x\r\u202e", "more": "a later version's field"}
    for wrong in ("not json", "{}", '[{"project": 1}]', json.dumps([{**row, "uuid": "-x"}]),
                  json.dumps([{**row, "path": "relative"}]), "[" * 100000):
        server.mode("answer", wrong)
        r = sandbox.cl9("list")
        assert "server: wrong answer" in r.stderr and "io" in r.stdout, wrong[:40]
        assert sorted(entries(sandbox)) == sorted(venus)
    server.mode("answer", json.dumps([row]))
    got = next(r for r in rows(sandbox) if r["machine"] == "server")
    assert (got["project"], got["agent"], got["path"]) == ("evil[31mname", "idle", "/x")
    assert ("evil[31mname", "ssh://server/x") in entries(sandbox)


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
    assert calls(sandbox)[-1]["command"].endswith(f"cl9 --local -p {uuid(venus)} run -- pwd")  # the whole uuid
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
    venus = server.project("venus")
    f = venus / ".cl9/project.toml"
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


def test_moved_on_its_machine(sandbox, server):
    venus = server.project("venus")
    imports(sandbox, "ssh://server")
    there = sandbox.projects / "elsewhere"
    venus.rename(there)
    server.cl9("doctor", "--fix", cwd=there)
    assert sandbox.cl9("-p", "venus", "run", "--", "pwd").stdout.strip() == str(there)
    assert entries(sandbox) == [("venus", f"ssh://server{venus}")]
    sandbox.cl9("list")
    assert entries(sandbox) == [("venus", f"ssh://server{there}")]


def test_gone_and_global_doctor(sandbox, server):
    venus = server.project("venus")
    moon = Machine(sandbox, "moon")
    moon.project("io")
    imports(sandbox, "ssh://server", "ssh://moon")
    (server.cl9_home / "index.toml").write_text("")
    r = sandbox.cl9("-p", "venus", "run", "--", "touch", "ran.txt", check=False)
    assert r.returncode == 1 and "nothing ran" in r.stderr and not (venus / "ran.txt").exists(), r.stderr
    assert "server (gone" in sandbox.cl9("list").stdout
    moon.down()
    r = sandbox.cl9("global", "doctor", "--fix", check=False)
    assert r.returncode == 1 and "gone" in r.stdout and "plan only" in r.stdout and len(entries(sandbox)) == 2
    assert "moon: not reached" in r.stdout
    sandbox.cl9("global", "doctor", "--fix", "--yes")
    assert [n for n, _ in entries(sandbox)] == ["io"]  # the machine that is off keeps its entry
    moon.up()
    assert sandbox.cl9("global", "doctor").returncode == 0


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
    shutil.copy(mars / ".cl9/project.toml", venus / ".cl9/project.toml")  # as after a copy of the whole folder
    (server.cl9_home / "index.toml").write_text((sandbox.cl9_home / "index.toml").read_text().split("[[remote]]")[0]
                                                .replace(str(mars), str(venus)))
    idx = sandbox.cl9_home / "index.toml"
    idx.write_text(idx.read_text().replace(uuid_of(sandbox, "venus"), uuid(mars)))
    r = sandbox.cl9("list")
    assert f"conflict: {uuid(mars)} is in several places: local, server" in r.stderr, r.stderr
    for which in ("mars", uuid(mars)):
        r = sandbox.cl9("-p", which, "run", "--", "touch", "ran.txt", check=False)
        assert r.returncode == 1 and "one uuid is in several places" in r.stderr
    assert not (mars / "ran.txt").exists()


def uuid_of(sandbox, name):
    return next(r["uuid"] for r in index(sandbox.cl9_home)["remote"] if r["name"] == name)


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
    for args in (["list"], ["registry", "import", "x"], ["doctor", "."], ["_find"]):
        assert sandbox.cl9("-p", "venus", *args, check=False).returncode == 2 and not calls(sandbox), args


def test_local_commands_stay_local(sandbox, server):
    sandbox.project("mars")
    server.project("venus")
    imports(sandbox, "ssh://server")
    forget_calls(sandbox)
    r = sandbox.cl9("broadcast", "info")
    assert "on 1 projects" in r.stdout
    assert sandbox.cl9("broadcast", "-p", "venus", "info", check=False).returncode == 1
    sandbox.cl9("doctor", cwd=sandbox.projects / "mars", check=False)
    assert not calls(sandbox)
