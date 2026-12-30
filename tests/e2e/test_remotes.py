"""SSH and cl9 on another machine (`providers/ssh.py`, ADR 0025), and `cl9 -p` / `--local`. Other machines are other homes
behind the fake ssh. The registry across machines is in test_registry.py."""

import io
import json
import sys

import pytest
from machines import Machine, calls, uuid

from cl9.providers import process, ssh


@pytest.fixture
def server(sandbox):
    return Machine(sandbox, "server")


@pytest.fixture
def here(sandbox, server, monkeypatch):
    """`ssh.py` called from this process, against the fake."""
    for key, value in sandbox.env.items():
        if key.startswith(("CL9_", "FAKE_")):
            monkeypatch.setenv(key, value)


ODD = ["a 'b' $HOME; *", "", '"q"', "two\nlines", "--", "-p", "--local", "`id`", "$(id)", "ü \\ é", "~"]


# ---- the three functions ------------------------------------------------------------------------

def test_arguments_and_exit_code_arrive_unchanged(sandbox, server, here):
    venus = server.project("venus")
    r = ssh.ask("server", ["-p", "venus", "run", "--", "printf", "[%s]\\n", *ODD])
    assert (r.returncode, r.stdout, r.stderr) == (0, "".join(f"[{w}]\n" for w in ODD), "")
    r = ssh.ask("server", ["-p", "venus", "run", "--", "sh", "-c", "echo out; echo err >&2; exit 7"])
    assert (r.returncode, r.stdout, r.stderr) == (7, "out\n", "err\n")
    assert ssh.ask("server", ["-p", uuid(venus), "run", "--", "pwd"]).stdout.strip() == str(venus)
    assert [p["project"] for p in json.loads(ssh.ask("server", ["list", "--json"]).stdout)] == ["venus"]
    assert calls(sandbox)[-1]["command"].endswith("cl9 --local list --json")


def test_stdin_and_large_data(sandbox, server, here, tmp_path):
    server.project("venus")
    cat = ["-p", "venus", "run", "--", "cat"]
    assert ssh.ask("server", cat, input="hello\n").stdout == "hello\n"
    assert ssh.ask("server", cat).stdout == ""  # no input: not the caller's stdin
    r = ssh.ask("server", ["-p", "venus", "run", "--", "sh", "-c", "echo why >&2; exit 127"])
    assert (r.returncode, r.stderr) == (127, "why\n")  # the command's own, as there is a cl9
    data = bytes(range(256)) * 20000
    (tmp_path / "in").write_bytes(data)
    with (tmp_path / "in").open("rb") as i, (tmp_path / "out").open("wb") as o:
        assert ssh.stream("server", cat, i, o).returncode == 0
    assert (tmp_path / "out").read_bytes() == data


def test_the_cl9_there_is_looked_for_in_local_bin(sandbox, server, here):
    assert ssh.version("me@server", port=2222).startswith("cl9, version ")
    last = calls(sandbox)[-1]
    assert (last["host"], last["options"]["Port"]) == ("me@server", "2222")
    assert last["command"] == 'PATH="$HOME/.local/bin:$PATH" cl9 --local --version'


def test_the_errors(sandbox, server, here):
    server.project("venus")
    with pytest.raises(ssh.BrokenOff):
        ssh.ask("server", ["-p", "venus", "run", "--", "sleep", "5"], timeout=3)
    for call in (ssh.ask, ssh.stream, ssh.attach):
        server.bare()
        with pytest.raises(ssh.NoCl9):
            call("server", ["list"])
        server.install()
        server.mode("drop")
        with pytest.raises(ssh.BrokenOff):
            call("server", ["list"])
        (sandbox.ssh / "server.drop").unlink()
        with pytest.raises(ssh.NotReached, match="Connection refused"):
            call("moon", ["list"])


def test_a_slow_machine_is_not_reached(sandbox, server, here, monkeypatch):
    server.mode("slow")
    monkeypatch.setenv("CL9_SSH_TIMEOUT", "1")
    with pytest.raises(ssh.NotReached, match="within 1 s"):
        ssh.ask("server", ["list"])
    with pytest.raises(ssh.NotReached):
        ssh.attach("server", ["list"])


@pytest.mark.parametrize(("stdin", "stdout", "tty", "batch"), [
    (True, True, True, False), (True, False, False, False), (False, True, False, True), (False, False, False, True)])
def test_a_terminal_only_when_both_are_one(sandbox, here, monkeypatch, stdin, stdout, tty, batch):
    class Stream(io.StringIO):
        def __init__(self, is_tty):
            super().__init__()
            self.isatty = lambda: is_tty

    ran = []
    monkeypatch.setattr(process, "capture", lambda argv, **kw: process.CompletedProcess(argv, 0, "cl9, version 1\n", ""))
    monkeypatch.setattr(process, "attach", lambda argv: ran.append(argv) or 0)
    monkeypatch.setattr(sys, "stdin", Stream(stdin))
    monkeypatch.setattr(sys, "stdout", Stream(stdout))
    assert ssh.attach("server", ["doctor"]) == 0
    (argv,) = ran
    assert ("-t" in argv, "-T" in argv, "BatchMode=yes" in argv) == (tty, not tty, batch)
    assert "ForwardAgent=no" in argv and argv[-3:] == ["--", "server", 'PATH="$HOME/.local/bin:$PATH" cl9 --local doctor']


# ---- `cl9 -p` and `--local` ---------------------------------------------------------------------

def test_p_runs_as_if_called_in_the_projects_folder(sandbox):
    mars = sandbox.project("mars", tasks_provider="beads")
    venus = sandbox.project("venus")
    words = ["run", "--", "printf", "[%s]\\n", *ODD]
    assert sandbox.cl9("-p", "MARS", *words, cwd=venus).stdout == "".join(f"[{w}]\n" for w in ODD)
    assert sandbox.cl9("-p", uuid(mars)[:8], "run", "pwd", cwd=venus).stdout.strip() == str(mars)
    sandbox.cl9("--local", "-p", "mars", "task", "create", "from stdin", "-f", "-", input="text\n", cwd=venus)
    assert "from stdin" in sandbox.run([sandbox.bd, "list"], cwd=mars).stdout
    assert sandbox.cl9("-p", "mars", "info", "--json").stdout == sandbox.cl9("info", "--json", cwd=mars).stdout
    assert sandbox.cl9("--local", "list", "--json").stdout == sandbox.cl9("list", "--json").stdout
    assert not calls(sandbox)  # nothing here starts ssh


def test_msg_reply_reads_stdin_for_a_dash(sandbox):
    mars = sandbox.project("mars")
    (mars / ".cl9/msgs").mkdir()
    (mars / ".cl9/msgs/m1.sent").write_text("hello\n")
    sandbox.cl9("-p", "mars", "msg", "reply", "m1", "-f", "-", input="and mine")
    assert "and mine" in sandbox.cl9("-p", "mars", "msg", "show", "m1").stdout


def test_p_takes_no_other_project_instead(sandbox):
    mars = sandbox.project("mars")
    venus = sandbox.project("venus")
    r = sandbox.cl9("-p", "nobody", "info", check=False)
    assert r.returncode == 1 and "no project 'nobody'" in r.stderr and "nothing ran" in r.stderr
    # the conversation a command is called from stays where it runs
    r = sandbox.cl9("-p", "mars", "agent", "pin", cwd=venus, env={"CLAUDE_CODE_SESSION_ID": "s1"}, check=False)
    assert r.returncode == 1 and "another folder" in r.stderr, r.stderr
    mars_uuid = uuid(mars)
    (mars / ".cl9/project.toml").unlink()
    r = sandbox.cl9("-p", mars_uuid, "info", check=False)
    assert r.returncode == 1 and "nothing ran" in r.stderr, r.stderr


@pytest.mark.parametrize(("args", "why"), [
    (["list"], "commands about one project"), (["ui"], "commands about one project"), (["skill", "status"], "commands about one project"),
    (["broadcast", "info"], "commands about one project"), (["global", "doctor"], "commands about one project"),
    (["init", "-t", "research"], "commands about one project"), (["doctor", "."], "no PATH"),
    (["doctor", "--fix", "--", "/"], "no PATH"), (["secret", "unlock", "--all"], "no --all")])
def test_refused_with_p(sandbox, args, why):
    sandbox.project("venus")
    r = sandbox.cl9("-p", "venus", *args, check=False)
    assert r.returncode == 2 and why in r.stderr, r.stderr


def test_broadcast_keeps_its_own_p(sandbox):
    sandbox.project("mars")
    assert "mars" in sandbox.cl9("broadcast", "-p", "mars", "info").stdout
