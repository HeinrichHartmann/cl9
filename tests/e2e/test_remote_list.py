"""The list of remotes (`remotes.toml`): one list of projects, and `cl9 -p` for one on another machine."""

import json
import tomllib

import pytest
from test_send import show, start
from test_start import wait_for


class Machine:
    """Another machine: its own CL9_HOME, reached by the host of its name."""

    def __init__(self, sandbox, name):
        self.sandbox, self.name = sandbox, name
        self.home = sandbox.root / "machines" / name
        self.home.mkdir(parents=True)
        sandbox.ssh.mkdir(exist_ok=True)
        (sandbox.ssh / name).write_text(str(self.home))
        self.env = {"CL9_HOME": str(self.home)}

    def project(self, name, **kw):
        return self.sandbox.project(name, env=self.env, **kw)

    def cl9(self, *args, **kw):
        return self.sandbox.cl9(*args, env={**self.env, **kw.pop("env", {})}, **kw)

    def add(self, *args):
        return self.sandbox.cl9("remote", "add", self.name, "--ssh", self.name, *args)

    def mode(self, mode, text=""):
        (self.sandbox.ssh / f"{self.name}.{mode}").write_text(text)

    def down(self):
        (self.sandbox.ssh / self.name).unlink()


@pytest.fixture
def server(sandbox):
    return Machine(sandbox, "server")


def uuid(project):
    return tomllib.loads((project / ".cl9/project.toml").read_text())["uuid"]


def calls(sandbox):
    f = sandbox.ssh / "calls"
    return [json.loads(ln) for ln in f.read_text().splitlines()] if f.exists() else []


def forget_calls(sandbox):
    (sandbox.ssh / "calls").unlink(missing_ok=True)


def rows(sandbox, *args, **kw):
    return json.loads(sandbox.cl9(*args, "list", "--json", **kw).stdout)


def places(sandbox):
    return [(r["project"], r["machine"], r["reached"]) for r in rows(sandbox)]


def files(folder):
    return sorted(str(f.relative_to(folder)) for f in folder.rglob("*"))


# ---- remotes are names for other machines -------------------------------------------------------

def test_without_remotes_nothing_is_new_and_ssh_never_starts(sandbox):
    p = sandbox.project("mars")
    assert set(rows(sandbox)[0]) == {"project", "uuid", "agent", "outdated", "path"}
    assert "MACHINE" not in sandbox.cl9("list").stdout
    assert "mars" in sandbox.cl9("-p", "mars", "info").stdout
    r = sandbox.cl9("-p", "nobody", "info", check=False)
    assert r.returncode == 1 and "no project 'nobody'" in r.stderr
    assert "no remotes" in sandbox.cl9("remote", "list").stdout
    assert not calls(sandbox) and not (sandbox.cl9_home / "remotes.toml").exists()
    assert not (sandbox.cl9_home / "state" / "remotes.json").exists() and uuid(p)


@pytest.mark.parametrize(("make", "says"), [("down", "not reached"), ("bare", "no cl9")])
def test_add_records_nothing_without_an_answer(sandbox, server, make, says):
    server.down() if make == "down" else server.mode("bare")
    r = sandbox.cl9("remote", "add", "server", "--ssh", "server", check=False)
    assert r.returncode == 1 and says in r.stderr and "nothing recorded" in r.stderr, r.stderr
    assert not (sandbox.cl9_home / "remotes.toml").exists()


def test_add_list_remove(sandbox, server):
    server.project("venus")
    (sandbox.cl9_home).mkdir(exist_ok=True)
    f = sandbox.cl9_home / "remotes.toml"
    f.write_text("# my machines\n")
    there = files(server.home)
    server.add()
    assert f.read_text() == '# my machines\n\n[remotes.server]\nssh = "server"\n'
    assert files(server.home) == there  # nothing is written there
    assert sandbox.cl9("remote", "add", "server", "--ssh", "server", check=False).returncode == 1
    for bad in (["local", "--ssh", "x"], ["a b", "--ssh", "x"], ["x", "--ssh", "-oProxyCommand=id"]):
        assert sandbox.cl9("remote", "add", *bad, check=False).returncode == 1, bad
    out = sandbox.cl9("remote", "list").stdout.splitlines()
    assert out[1].split()[:3] == ["server", "server", "yes"] and out[1].split()[3][0].isdigit()
    server.mode("bare")
    assert "no cl9" in sandbox.cl9("remote", "list").stdout
    server.down()
    assert "not reached" in sandbox.cl9("remote", "list").stdout
    sandbox.cl9("remote", "remove", "server")
    assert f.read_text() == "# my machines\n"
    assert sandbox.cl9("remote", "remove", "server", check=False).returncode == 1
    assert json.loads((sandbox.cl9_home / "state/remotes.json").read_text()) == {}


def test_a_cl9_that_is_not_on_the_path(sandbox, server):
    server.mode("bare")
    server.add("--cl9", sandbox.env["CL9_BIN"])
    assert tomllib.loads((sandbox.cl9_home / "remotes.toml").read_text())["remotes"]["server"]["cl9"] == sandbox.env["CL9_BIN"]
    assert "yes" in sandbox.cl9("remote", "list").stdout


# ---- one list -----------------------------------------------------------------------------------

def test_one_list(sandbox, server):
    mars = sandbox.project("mars")
    venus = server.project("venus")
    before = sandbox.cl9("list", "--json").stdout
    server.add()
    assert sandbox.cl9("--local", "list", "--json").stdout == before
    assert "MACHINE" not in sandbox.cl9("--local", "list").stdout
    assert [(r["project"], r["machine"], r["reached"], r["seen"], r["uuid"], r["path"]) for r in rows(sandbox)] == [
        ("mars", "local", True, None, uuid(mars), str(mars)), ("venus", "server", True, None, uuid(venus), str(venus))]
    out = sandbox.cl9("list").stdout.splitlines()
    assert out[0].split() == ["PROJECT", "UUID", "MACHINE", "AGENT", "PATH"] and out[2].split()[2] == "server"


def test_two_machines_that_name_each_other(sandbox, server):
    sandbox.project("mars")
    server.project("venus")
    server.add()
    (sandbox.ssh / "laptop").write_text(str(sandbox.cl9_home))
    server.cl9("remote", "add", "laptop", "--ssh", "laptop")
    assert [(n, m) for n, m, _ in places(sandbox)] == [("mars", "local"), ("venus", "server")]
    forget_calls(sandbox)
    rows(sandbox)
    assert [c["host"] for c in calls(sandbox)] == ["server"]  # it answers for itself and asks nobody


def test_not_reached(sandbox, server):
    sandbox.project("mars")
    server.project("venus")
    server.add()
    moon = Machine(sandbox, "moon")
    moon.project("io")
    moon.add()
    server.down()
    assert places(sandbox) == [("io", "moon", True), ("mars", "local", True), ("venus", "server", False)]
    r = sandbox.cl9("list")
    assert "server (not reached, seen 2" in r.stdout and "Connection refused" in r.stderr
    (sandbox.ssh / "server").write_text(str(server.home))
    server.mode("slow")
    got = rows(sandbox, env={"CL9_SSH_TIMEOUT": "4"})
    assert [(r["project"], r["reached"], bool(r["seen"])) for r in got] == [
        ("io", True, False), ("mars", True, False), ("venus", False, True)]
    (sandbox.cl9_home / "state/remotes.json").write_text("{broken")
    r = sandbox.cl9("list", env={"CL9_SSH_TIMEOUT": "4"})
    assert "venus" not in r.stdout and "nothing is known of its projects" in r.stderr


def test_what_a_remote_answers_is_data(sandbox, server):
    sandbox.project("mars")
    server.project("venus")
    server.add()
    row = {"project": "evil\x1b[31m\nname", "uuid": "12345678-0000-4000-8000-000000000000", "agent": "\x07idle",
           "outdated": False, "path": "/x\r\u202e", "more": "a later version's field"}
    server.mode("answer", json.dumps([row]))
    got = [r for r in rows(sandbox) if r["machine"] == "server"]
    assert got == [{"project": "evil[31mname", "uuid": row["uuid"], "agent": "idle", "outdated": False, "path": "/x",
                    "machine": "server", "reached": True, "seen": None}]
    for wrong in ("not json", "{}", '[{"project": 1}]', json.dumps([{**row, "uuid": "-x"}]), "[" * 100000):
        server.mode("answer", wrong)
        r = sandbox.cl9("list")
        assert "server: wrong answer" in r.stderr and "mars" in r.stdout and "evil" in r.stdout, wrong[:40]  # the last one


# ---- a command for one project anywhere ---------------------------------------------------------

ODD = ["a 'b' $HOME; *", "", '"q"', "two\nlines", "--", "-p", "--local", "`id`", "$(id)", "ü \\ é", "~"]


def test_exit_code_output_and_arguments_are_unchanged(sandbox, server):
    venus = server.project("venus")
    server.add()
    words = ["run", "--", "printf", "[%s]\\n", *ODD]
    expected = "".join(f"[{w}]\n" for w in ODD)
    assert sandbox.cl9("-p", "venus", *words).stdout == expected
    words = ["run", "printf", "[%s]\\n", "x", "--", "y", "--", "z"]  # as there, whatever click makes of them
    assert sandbox.cl9("-p", uuid(venus)[:4], *words).stdout == server.cl9("-p", "venus", *words).stdout
    r = sandbox.cl9("-p", "venus", "run", "--", "sh", "-c", "echo out; echo err >&2; exit 7", check=False)
    assert (r.returncode, r.stdout, r.stderr) == (7, "out\n", "err\n")
    assert sandbox.cl9("-p", "VENUS", "info", "--json").stdout == server.cl9("-p", "venus", "info", "--json").stdout
    assert sandbox.cl9("-p", "venus", "run", "--", "pwd").stdout.strip() == str(venus)
    sent = calls(sandbox)[-1]["command"]
    assert sent == f"cl9 --local -p {uuid(venus)} run -- pwd"  # the whole uuid, and this machine only
    assert not calls(sandbox)[-1]["tty"]


def test_stdin_and_files(sandbox, server, tmp_path):
    server.project("venus", tasks_provider="beads")
    server.add()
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
    server.add()
    start(sandbox, venus, **server.env)
    text = "a 'b' $HOME; *"
    msg = sandbox.cl9("-p", "venus", "send", text).stdout.strip()
    wait_for(lambda: show(sandbox, venus, msg)["replied"])
    assert (venus / f".cl9/msgs/{msg}.sent").read_text().count(text) == 1
    sandbox.cl9("-p", "venus", "msg", "reply", msg, "-f", "-", input="and mine")
    assert "and mine" in sandbox.cl9("-p", "venus", "msg", "show", msg).stdout


def test_a_local_project_waits_for_no_network(sandbox, server):
    mars = sandbox.project("mars")
    server.project("venus")
    server.add()
    server.down()
    forget_calls(sandbox)
    assert sandbox.cl9("-p", "mars", "run", "--", "pwd").stdout.strip() == str(mars)
    assert not calls(sandbox)
    assert sandbox.cl9("--local", "-p", "venus", "info", check=False).returncode == 1 and not calls(sandbox)


def test_gone(sandbox, server):
    venus = server.project("venus")
    server.add()
    (server.home / "index.toml").write_text("")
    r = sandbox.cl9("-p", "venus", "run", "--", "touch", "ran.txt", check=False)
    assert r.returncode == 1 and "nothing ran" in r.stderr, r.stderr
    assert not (venus / "ran.txt").exists()


def test_a_project_added_later_is_found_by_asking_again(sandbox, server):
    sandbox.project("mars")
    server.add()
    server.project("venus")
    forget_calls(sandbox)
    assert "venus" in sandbox.cl9("-p", "venus", "info").stdout
    assert calls(sandbox)[0]["command"].endswith("list --json")
    server.down()
    r = sandbox.cl9("-p", "nobody", "info", check=False)
    assert r.returncode == 1 and "no answer from server (not reached)" in r.stderr
    r = sandbox.cl9("-p", "venus", "run", "--", "true", check=False)
    assert r.returncode == 1 and "server: not reached, nothing ran" in r.stderr


def test_several_fit(sandbox, server):
    for where in ("a", "b"):
        (sandbox.projects / where).mkdir()
    mars = sandbox.project("a/mars")
    other = server.project("b/mars")
    server.add()
    r = sandbox.cl9("-p", "mars", "run", "--", "touch", "ran.txt", check=False)
    assert r.returncode == 1 and "several projects" in r.stderr and str(mars) in r.stderr and str(other) in r.stderr
    assert not list(sandbox.projects.rglob("ran.txt"))
    sandbox.cl9("-p", uuid(other)[:8], "run", "--", "touch", "ran.txt")
    assert (other / "ran.txt").exists() and not (mars / "ran.txt").exists()


def test_one_uuid_on_two_machines(sandbox, server):
    mars = sandbox.project("mars")
    (server.home / "index.toml").write_text((sandbox.cl9_home / "index.toml").read_text())  # a copy of the machine
    server.add()
    r = sandbox.cl9("list")
    assert f"conflict: {uuid(mars)} is on local and server" in r.stderr
    for which in ("mars", uuid(mars)):
        r = sandbox.cl9("-p", which, "run", "--", "touch", "ran.txt", check=False)
        assert r.returncode == 1 and "one uuid is on several machines" in r.stderr and " local " in r.stderr and " server " in r.stderr
    assert not (mars / "ran.txt").exists()


def test_broken_off(sandbox, server):
    venus = server.project("venus")
    server.add()
    server.mode("drop")
    r = sandbox.cl9("-p", "venus", "run", "--", "touch", "ran.txt", check=False)
    assert r.returncode == 1 and "not known whether" in r.stderr and (venus / "ran.txt").exists()
    assert sum("touch" in c["command"] for c in calls(sandbox)) == 1  # not tried again


def test_refused_with_p_before_anything_is_asked(sandbox, server):
    server.project("venus")
    server.add()
    forget_calls(sandbox)
    for args in (["list"], ["remote", "list"], ["doctor", "."]):
        assert sandbox.cl9("-p", "venus", *args, check=False).returncode == 2 and not calls(sandbox), args


def test_broadcast_stays_local(sandbox, server):
    sandbox.project("mars")
    server.project("venus")
    server.add()
    forget_calls(sandbox)
    r = sandbox.cl9("broadcast", "-p", "venus", "info", check=False)
    assert r.returncode == 1 and "no project 'venus'" in r.stderr and not calls(sandbox)
