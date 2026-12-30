"""`cl9 broadcast` across nodes (ADR 0025 §10): this node and others behind the fake ssh."""

import json
import socket

import pytest
from machines import Machine, calls, forget_calls, uuid
from test_secrets import typed_at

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


def test_one_message_id_on_all_nodes(sandbox, nodes):
    _, _, found = nodes
    r = sandbox.cl9("broadcast", "--yes", "--keep-going", "send", "hello", check=False)
    msg = r.stdout.split("msg id: ")[1].split()[0]
    assert [c for c in calls(sandbox) if f"--once=msg_id={msg} {found['venus']}" in c["command"]], r.stdout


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
