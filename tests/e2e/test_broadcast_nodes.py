"""`cl9 broadcast` across nodes (ADR 0025 §10): this node and others behind the fake ssh."""

import json
import socket

import pytest
from machines import Machine, calls, forget_calls, uuid
from test_secrets import typed_at
from test_send import show, start
from test_start import wait_for

pytestmark = pytest.mark.slow

HERE = socket.gethostname().split(".")[0]
VALUE = "s3cret $HOME `id`\n  'two' \"lines\" = grüße"


def label(project, text):
    f = project / ".cl9/project.toml"
    f.write_text(f.read_text() + "\n[labels]\n" + text)


@pytest.fixture
def nodes(sandbox):
    """mars here, venus and io on `server`, rhea on `moon`."""
    server, moon = Machine(sandbox, "server"), Machine(sandbox, "moon")
    found = {"mars": sandbox.project("mars"), "venus": server.project("venus", type="research"),
             "io": server.project("io"), "rhea": moon.project("rhea")}
    label(found["mars"], 'crew = "a"\nnode = "server"\n')  # `node` is not for a project to say
    label(found["venus"], 'crew = "a"\nstatus = "active"\n')
    label(found["rhea"], 'status = "active"\n')
    sandbox.cl9("registry", "import", "ssh://server", "ssh://moon", "--yes")
    forget_calls(sandbox)
    return server, moon, found


def selected(sandbox, *args):
    return [e["name"] for e in json.loads(sandbox.cl9("broadcast", *args, "--json", "info").stdout)]


def hosts(sandbox):
    found = {c["host"] for c in calls(sandbox)}
    forget_calls(sandbox)
    return found


def test_selection_across_nodes(sandbox, nodes):
    _, _, found = nodes
    assert selected(sandbox) == ["io", "mars", "rhea", "venus"] and hosts(sandbox) == {"server", "moon"}
    assert selected(sandbox, "-p", f"VENUS,{uuid(found['mars'])}") == ["mars", "venus"] and hosts(sandbox) == {"server"}
    assert selected(sandbox, "-p", uuid(found["rhea"])[:8]) == ["rhea"] and hosts(sandbox) == {"moon"}
    assert selected(sandbox, "-p", "mars,MARS," + uuid(found["mars"])) == ["mars"] and not hosts(sandbox)
    assert selected(sandbox, "-l", "type=research") == ["venus"]
    assert selected(sandbox, "-l", "status=active") == ["rhea", "venus"]
    assert selected(sandbox, "-l", "crew=a") == ["mars", "venus"]
    assert selected(sandbox, "-l", "crew=a", "-l", "status=active") == ["venus"]
    hosts(sandbox)
    assert selected(sandbox, "-l", "node=server") == ["io", "venus"] and hosts(sandbox) == {"server"}
    assert selected(sandbox, "-l", "node=server", "-l", "type=development") == ["io"]
    hosts(sandbox)
    assert selected(sandbox, "-l", f"node={HERE}") == ["mars"] and selected(sandbox, "--local") == ["mars"]
    assert selected(sandbox, "-l", "node=server", "-l", "node=moon") == [] and not hosts(sandbox)
    r = sandbox.cl9("broadcast", "info")
    assert f"mars  ({HERE})" in r.stdout and "venus  (server)" in r.stdout and " venus| " in r.stdout, r.stdout
    assert [(e["name"], e["node"], e["path"], e["result"]["name"]) for e in json.loads(sandbox.cl9("broadcast", "--json", "info").stdout)] == [
        (n, {"mars": HERE, "rhea": "moon"}.get(n, "server"), str(found[n]), n) for n in ("io", "mars", "rhea", "venus")]


def test_changing_commands_and_exit_codes(sandbox, nodes):
    _, _, found = nodes
    r = sandbox.cl9("broadcast", "run", "true", check=False)
    assert r.returncode == 1 and "confirm on a terminal or pass --yes" in r.stderr
    r = sandbox.cl9("broadcast", "--yes", "run", "--", "sh", "-c", "pwd; echo err >&2")
    assert all(f" {n}| {p}\n" in r.stdout and f" {n}| err\n" in r.stdout for n, p in found.items()), r.stdout
    assert "4 ok" in r.stdout and not r.stderr
    assert not [c for c in calls(sandbox) if c["tty"] or c["options"].get("BatchMode") != "yes"]  # nothing can ask there
    r = sandbox.cl9("broadcast", "--yes", "run", "false", check=False)
    assert r.returncode == 1 and "1 failed, 0 skipped, 3 not run" in r.stdout
    r = sandbox.cl9("broadcast", "--yes", "--keep-going", "run", "false", check=False)
    assert r.returncode == 1 and "4 failed" in r.stdout


def test_one_message_id_on_all_nodes(sandbox, tmux):
    server = Machine(sandbox, "server")
    server.has_tmux()
    mars, venus = sandbox.project("mars"), server.project("venus")
    for p, env in ((mars, {}), (venus, server.env)):
        f = p / ".cl9/project.toml"
        f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"'))
        sandbox.cl9("activate", cwd=p, env=env)
        start(sandbox, p, **env)
    sandbox.cl9("registry", "import", "ssh://server", "--yes")
    r = sandbox.cl9("broadcast", "--yes", "send", "hello")
    msg = r.stdout.split("msg id: ")[1].split()[0]
    for p in (mars, venus):
        wait_for(lambda p=p: show(sandbox, p, msg)["replied"])
        assert [f.name for f in (p / ".cl9/msgs").glob("*.sent")] == [f"{msg}.sent"], r.stdout


def test_one_broadcast_does_not_set_off_another(sandbox, nodes):
    server, _, found = nodes
    server.cl9("registry", "import", "ssh://moon", "--yes")  # the server knows the moon too
    forget_calls(sandbox)
    r = sandbox.cl9("broadcast", "--yes", "-l", "node=server", "run", "--", "sh", "-c", "echo ran >> ran")
    assert "2 ok" in r.stdout
    assert [(found[n] / "ran").read_text() for n in ("venus", "io")] == ["ran\n", "ran\n"] and not (found["rhea"] / "ran").exists()
    assert hosts(sandbox) == {"server"}


@pytest.mark.parametrize("problem", ["down", "gone", "old", "twice"])
def test_left_out(sandbox, nodes, problem):
    server, _, found = nodes
    touch = ["run", "touch", "ran"]
    if problem == "down":
        server.down()
        says, left = "not reached: ssh: connect to host server", ["io", "venus"]
    elif problem == "gone":
        (found["venus"] / ".cl9/project.toml").unlink()
        says, left = "nothing at the location", ["venus"]
    elif problem == "old":
        row = {"path": str(found["venus"]), "project": "venus", "agent": None, "outdated": False, "problem": ""}
        server.mode("answer", json.dumps([{**row, "asked": str(found[n]), "uuid": uuid(found[n])} for n in ("venus", "io")]))
        says, left = "too old for broadcast: update it there", ["io", "venus"]
    else:
        text = (sandbox.cl9_home / "index.toml").read_text()
        (sandbox.cl9_home / "index.toml").write_text(text + f'\n[[remote]]\nuuid = "{uuid(found["venus"])}"\nlocation = "ssh://moon/other/venus"\n')
        says, left = "its uuid is in several places", ["venus"]
    ok = 4 - len(left)
    r = sandbox.cl9("broadcast", "--yes", *touch, check=False)
    assert r.returncode == 1 and says in r.stdout and "nothing ran" in r.stderr, r.stdout + r.stderr
    assert not list(sandbox.root.rglob("ran"))
    r = sandbox.cl9("broadcast", "info", check=False)  # reading goes on, and says so
    assert r.returncode == 1 and says in r.stdout and f"{ok} ok" in r.stdout and f"{len(left)} left out" in r.stdout, r.stdout
    r = sandbox.cl9("broadcast", "--json", "info", check=False)
    rows = json.loads(r.stdout)
    assert sorted({e["name"] for e in rows if e.get("problem")}) == left and len([e for e in rows if e["result"]]) == ok
    assert says in r.stderr
    r = sandbox.cl9("broadcast", "--yes", "--keep-going", *touch, check=False)
    assert r.returncode == 1 and f"{ok} ok" in r.stdout and f"{len(left)} left out" in r.stdout, r.stdout + r.stderr
    assert sorted(n for n, p in found.items() if (p / "ran").exists()) == sorted(set(found) - set(left))
    forget_calls(sandbox)
    r = sandbox.cl9("broadcast", "-l", "node=moon", "info", check=False)  # a node that is ruled out is not asked
    assert " rhea| " in r.stdout and selected(sandbox, "--local") == ["mars"] and "server" not in hosts(sandbox)


def test_a_file_of_this_node(sandbox, nodes, tmp_path):
    (tmp_path / "text").write_text("body")
    r = sandbox.cl9("broadcast", "--yes", "task", "create", "title", "-f", tmp_path / "text", check=False)
    assert r.returncode == 2 and "-f names a file on this node" in r.stderr


def test_secrets_across_nodes(sandbox, nodes):
    _, _, found = nodes
    files = lambda name: [(p / "secrets" / name).read_bytes() for p in found.values()]
    r = sandbox.cl9("broadcast", "--yes", "secrets", "set", "PIPED", input=VALUE)
    assert files("PIPED") == [VALUE.encode()] * 4 and "s3cret" not in r.stdout + r.stderr, r.stdout
    r = sandbox.cl9("broadcast", "--yes", "secrets", "set", "WORD=a=b c$d")
    assert files("WORD") == [b"a=b c$d"] * 4 and "a=b" not in r.stdout + r.stderr, r.stdout
    assert "cl9 secrets set WORD  on 4 projects" in r.stdout
    sandbox.cl9("-p", "venus", "secrets", "set", "ONE=only-here")
    sandbox.cl9("secrets", "set", "ONE=at-home", cwd=found["mars"])
    assert (found["venus"] / "secrets/ONE").read_text() == "only-here" and (found["mars"] / "secrets/ONE").read_text() == "at-home"
    r = sandbox.cl9("-p", "venus", "secrets", "set", "TWO=one", "word", check=False)  # not quoted: nothing is stored
    assert r.returncode == 2 and not (found["venus"] / "secrets/TWO").exists()
    r = sandbox.cl9("broadcast", "secrets", "list")
    assert " venus| PIPED" in r.stdout and " mars| WORD" in r.stdout
    assert not [c for c in calls(sandbox) if any(v in c["command"] for v in ("s3cret", "a=b", "only-here"))]
    for args in (["broadcast", "--yes", "secrets", "set", "NONE="], ["-p", "venus", "secrets", "set", "NONE="],
                 ["broadcast", "--yes", "secrets", "set", "NONE"]):
        r = sandbox.cl9(*args, check=False, input="")
        assert r.returncode == 1 and "empty value" in r.stderr, args
    r = sandbox.cl9("broadcast", "secrets", "get", "PIPED", check=False)
    assert r.returncode == 2 and "No such command" in r.stderr


def test_a_secret_is_typed_once(sandbox, nodes):
    _, _, found = nodes
    said = typed_at(sandbox, found["mars"], ["broadcast", "secrets", "set", "TOKEN"],
                    [(b"run? [y/N]: ", b"y\n"), (b"< FILE): ", b"typed-value\n")])
    assert "exit 0" in said and said.count("one line, not shown") == 1 and "typed-value" not in said, said
    assert [(p / "secrets/TOKEN").read_text() for p in found.values()] == ["typed-value\n"] * 4
    said = typed_at(sandbox, found["mars"], ["broadcast", "secrets", "set", "CUT"],
                    [(b"run? [y/N]: ", b"y\n"), (b"< FILE): ", b"first\nsecond\n")])
    assert "exit 1" in said and "more than one line" in said and not list(sandbox.root.rglob("CUT")), said


@pytest.mark.parametrize("args", [["-p", "mars", "-p", "venus"], ["-p", "mars,venus"]])
def test_p_is_for_one_project(sandbox, args):
    sandbox.project("mars")
    r = sandbox.cl9(*args, "run", "touch", "ran", check=False)
    assert r.returncode == 2 and "cl9 broadcast -p mars,venus run touch ran" in r.stderr and not list(sandbox.root.rglob("ran"))
    r = sandbox.cl9(*args, "secrets", "set", "TOKEN=hidden", check=False)
    assert r.returncode == 2 and "secrets set TOKEN" in r.stderr and "hidden" not in r.stderr


def test_stdin_is_read_once_for_all(sandbox):
    server = Machine(sandbox, "server")
    found = [sandbox.project("mars", tasks_provider="beads"), sandbox.project("io", tasks_provider="beads"),
             server.project("venus", tasks_provider="beads")]
    sandbox.cl9("registry", "import", "ssh://server", "--yes")
    has = lambda p, text: any(text in f.read_text(errors="replace") for f in (p / ".beads").rglob("*") if f.is_file())
    sandbox.cl9("broadcast", "--yes", "task", "create", "one", "-f", "-", input="from-stdin grüße\n")
    assert all(has(p, "from-stdin") for p in found)
    (sandbox.root / "text").write_text("from-a-file\n")  # opened once: each project has all of it too
    sandbox.cl9("broadcast", "--local", "--yes", "task", "create", "two", "-f", sandbox.root / "text")
    assert all(has(p, "from-a-file") for p in found[:2])
    for p in found:
        (p / ".cl9/msgs").mkdir(exist_ok=True)
        (p / ".cl9/msgs/m1.sent").write_text("hello\n")
    for how, text in ((["-f", "-"], "answer-dash"), ([], "answer-default")):
        sandbox.cl9("broadcast", "--yes", "msg", "reply", "m1", *how, input=text)
        assert all(text in (p / ".cl9/msgs/m1.reply.md").read_text() for p in found), how


@pytest.mark.parametrize("command", [["run", "touch", "ran"], ["secrets", "set", "T=v"]])
def test_another_project_at_a_registered_path(sandbox, command):
    mars, venus = sandbox.project("mars"), sandbox.project("venus")
    index = sandbox.cl9_home / "index.toml"
    old = uuid(mars)
    f = mars / ".cl9/project.toml"
    f.write_text(f.read_text().replace(old, "0000aaaa-0000-0000-0000-000000000000"))  # another lies there now
    before = index.read_text()
    r = sandbox.cl9("broadcast", "--yes", "-p", old, *command, check=False)
    assert r.returncode == 1 and "another project there" in r.stdout and "nothing ran" in r.stderr, r.stdout + r.stderr
    r = sandbox.cl9("broadcast", "--yes", "--keep-going", *command, check=False)
    assert r.returncode == 1 and "1 ok" in r.stdout and "1 left out" in r.stdout, r.stdout
    assert not (mars / "ran").exists() and not (mars / "secrets/T").exists() and index.read_text() == before
    f.write_text(f.read_text().replace("0000aaaa-0000-0000-0000-000000000000", old.upper()))  # case does not matter
    assert "2 ok" in sandbox.cl9("broadcast", "--yes", *command).stdout
    f.write_text(f.read_text().replace(old.upper(), ""))  # and none is allowed, as with -p
    assert "2 ok" in sandbox.cl9("broadcast", "--yes", *command).stdout
    assert venus.exists()


def test_a_project_here_that_is_gone(sandbox):
    mars, venus = sandbox.project("mars"), sandbox.project("venus")
    (mars / ".cl9/project.toml").unlink()
    r = sandbox.cl9("broadcast", "--yes", "run", "touch", "ran", check=False)
    assert r.returncode == 1 and "manifest missing" in r.stdout and "nothing ran" in r.stderr and not (venus / "ran").exists()
    r = sandbox.cl9("broadcast", "--yes", "--keep-going", "run", "touch", "ran", check=False)
    assert r.returncode == 1 and "1 ok" in r.stdout and "1 left out" in r.stdout and (venus / "ran").exists()
    r = sandbox.cl9("broadcast", "info")  # reading: as before
    assert "(manifest missing)| skipped: manifest missing" in r.stdout and "1 ok, 0 failed, 1 skipped" in r.stdout


@pytest.mark.parametrize("args", [
    ["-p", "mars,venus", "broadcast", "secrets", "set", "T=hidden"], ["-p", "mars,venus", "secrets", "set", "T=one", "hidden"],
    ["-p", "mars,venus", "secrets", "set", "--", "T=hidden"], ["broadcast", "secrets", "set", "T=one", "hidden"],
    ["broadcast", "secrets", "set", "T=one", "--hidden"], ["secrets", "set", "T=one", "hidden"], ["-p", "mars", "secrets", "set", "T=one", "hidden"],
    ["-p", "venus", "secrets", "set", "T=one", "hidden"], ["-p", "venus", "secrets", "set", "T=one", "--hidden"]])
def test_no_error_repeats_a_value(sandbox, args):
    mars = sandbox.project("mars")
    Machine(sandbox, "server").project("venus")
    sandbox.cl9("registry", "import", "ssh://server", "--yes")
    r = sandbox.cl9(*args, cwd=mars, check=False)
    said = r.stdout + r.stderr
    assert r.returncode == 2 and "hidden" not in said and "one" not in said.replace("one project", "") and not list(sandbox.root.rglob("T")), said
    assert "quotes" in said or "secrets set" in said and "-p names one project" in said
