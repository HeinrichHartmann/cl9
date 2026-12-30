"""Secrets as files (ADR 0029): the commands, and what a started command sees. With a user of its own: test_unix_user.py."""

import os
import re
import shutil
import subprocess
import time

import pytest
from conftest import FAKE_CLAUDE
from machines import Machine, calls

VALUE = "line one\n  \"two\" 'three' $HOME `id` \\n\tgrüße 雪\r\n\nlast"
SHOW = ["run", "--", "python3", "-c", "import os, sys; sys.stdout.buffer.write(b'|'.join(os.environb.get(n.encode(), b'-') for n in sys.argv[1:]))"]


def seen(sandbox, project, *names):
    return sandbox.cl9(*SHOW, *names, cwd=project).stdout.split("|")


def raw(sandbox, project, *args, data=None):
    """Bytes as they are: `text=True` would change line ends."""
    return subprocess.run([sandbox.env["CL9_BIN"], *args], cwd=project, env=sandbox.env, input=data, capture_output=True, check=True).stdout


def mode(path):
    return path.stat().st_mode & 0o777


def test_set_get_list_and_what_a_command_sees(sandbox):
    p = sandbox.project("p")
    folder = p / "secrets"
    assert sandbox.cl9("secrets", "list", cwd=p).stdout == ""
    assert (folder / ".gitignore").read_text() == "*\n" and mode(folder) == 0o700  # `init` made it
    old = os.umask(0)
    try:
        r = sandbox.cl9("secrets", "set", "TOKEN", cwd=p, input="s3cret\n")
        raw(sandbox, p, "secrets", "set", "LONG", data=VALUE.encode() + b"\n")
    finally:
        os.umask(old)
    assert r.stdout + r.stderr == "" and (folder / "TOKEN").read_text() == "s3cret\n"
    assert [mode(folder), mode(folder / "TOKEN"), mode(folder / "LONG")] == [0o700, 0o600, 0o600]
    (folder / "server.pem").write_bytes(b"-----BEGIN-----\n")  # writing the file is as good
    (folder / "TWO_ENDS").write_text("x\n\n")
    (folder / ".hidden").write_text("no")
    (folder / "server.pem").chmod(0o600)
    assert sandbox.cl9("secrets", "list", cwd=p).stdout.split() == ["LONG", "TOKEN", "TWO_ENDS", "server.pem"]
    assert raw(sandbox, p, "secrets", "get", "LONG") == VALUE.encode() + b"\n"
    assert raw(sandbox, p, *SHOW, "TOKEN", "LONG", "TWO_ENDS", "server.pem") == b"|".join([b"s3cret", VALUE.encode(), b"x\n", b"-"])
    sandbox.cl9("secrets", "set", "TOKEN", cwd=p, input="new")  # replaced, and there at the next start
    assert seen(sandbox, p, "TOKEN") == ["new"] and not list(folder.glob(".new.*"))
    # no value in what cl9 shows, or on the command line it starts the agent with
    for args in (("info", "--json"), ("doctor", "-v"), ("secrets", "list")):
        r = sandbox.cl9(*args, cwd=p, check=False)
        assert "s3cret" not in r.stdout + r.stderr and "line one" not in r.stdout + r.stderr, args


def test_variables_of_the_loader_and_of_the_shell_are_no_trap(sandbox):
    p = sandbox.project("p")
    for name in ("d", "f", "n", "v", "nl", "r", "IFS", "UID", "_"):
        sandbox.cl9("secrets", "set", name, cwd=p, input=f"value-of-{name}")
    r = sandbox.cl9(*SHOW, "d", "f", "n", "v", "nl", "r", cwd=p)
    assert r.stdout.split("|") == [f"value-of-{n}" for n in ("d", "f", "n", "v", "nl", "r")] and "value-of" not in r.stderr


def test_what_is_refused(sandbox):
    p = sandbox.project("p")
    folder = p / "secrets"
    for name in ("", ".", "..", "../x", "a/b", "/etc/passwd", ".hidden", "a\nb"):
        for args in (("set", name), ("get", name)):
            r = sandbox.cl9("secrets", *args, cwd=p, input="v", check=False)
            assert r.returncode == 1 and "not a name for a secret" in r.stderr, (args, r.stderr)
    r = sandbox.cl9("secrets", "set", "EMPTY", cwd=p, input="", check=False)
    assert r.returncode == 1 and "empty value" in r.stderr and os.listdir(folder) == [".gitignore"]
    r = sandbox.cl9("secrets", "get", "NOPE", cwd=p, check=False)
    assert r.returncode == 1 and "no secret NOPE" in r.stderr and r.stdout == ""

    outside = sandbox.root / "outside"
    outside.write_text("not-yours")
    sandbox.cl9("secrets", "set", "OK", cwd=p, input="fine")
    (folder / "OUT").symlink_to(outside)
    (folder / "IN").symlink_to("OK")
    assert sandbox.cl9("secrets", "list", cwd=p).stdout.split() == ["IN", "OK"]
    for args in (("get", "OUT"), ("set", "OUT")):
        r = sandbox.cl9("secrets", *args, cwd=p, input="v", check=False)
        assert r.returncode == 1 and "no file in that folder" in r.stderr and "not-yours" not in r.stdout, r.stderr
    r = sandbox.cl9(*SHOW, "OK", "IN", "OUT", cwd=p)
    assert r.stdout == "fine|fine|-" and "OUT is no file" in r.stderr and outside.read_text() == "not-yours"
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert r.returncode == 1 and "OUT is a link that leads out" in r.stdout, r.stdout


def test_a_folder_that_leads_out_is_not_used(sandbox):
    p = sandbox.project("p")
    elsewhere = sandbox.root / "elsewhere"
    elsewhere.mkdir(mode=0o755)
    (elsewhere / "TOKEN").write_text("not-yours")
    shutil.rmtree(p / "secrets")
    (p / "secrets").symlink_to(elsewhere)
    for args in (("set", "TOKEN"), ("get", "TOKEN"), ("list",)):
        r = sandbox.cl9("secrets", *args, cwd=p, input="v", check=False)
        assert r.returncode == 1 and "not a folder of the project" in r.stderr and "not-yours" not in r.stdout, (args, r.stderr)
    r = sandbox.cl9(*SHOW, "TOKEN", cwd=p)
    assert r.stdout == "-" and "no secret is set" in r.stderr
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert r.returncode == 1 and "not a folder of the project" in r.stdout
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert mode(elsewhere) == 0o755 and (elsewhere / "TOKEN").read_text() == "not-yours"


def test_doctor_on_permissions_and_git(sandbox):
    p = sandbox.project("p")
    ignore = p / "secrets/.gitignore"
    sandbox.cl9("secrets", "set", "TOKEN", cwd=p, input="v")
    assert "secrets" not in sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert sandbox.git(p, "status", "--porcelain", "--untracked-files=all").stdout == ""  # without a line in the project's .gitignore
    assert "secrets" not in (p / ".gitignore").read_text()
    (p / "secrets").chmod(0o755)
    (p / "secrets/TOKEN").chmod(0o640)
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert r.returncode == 1 and "others can read" in r.stdout
    r = sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert "others can read" not in r.stdout
    assert [mode(p / "secrets"), mode(p / "secrets/TOKEN")] == [0o700, 0o600]
    sandbox.git(p, "add", "-f", "secrets/TOKEN")
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert r.returncode == 1 and "tracked in git" in r.stdout
    sandbox.git(p, "rm", "-q", "--cached", "secrets/TOKEN")

    (p / "secrets/TOKEN").unlink()  # empty and without its .gitignore: still cl9's to repair
    ignore.unlink()
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert r.returncode == 1 and ".gitignore is missing" in r.stdout
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert ignore.read_text() == "*\n"
    ignore.unlink()  # and `set` writes it before the value
    sandbox.cl9("secrets", "set", "TOKEN", cwd=p, input="v")
    assert ignore.read_text() == "*\n"
    shutil.rmtree(p / "secrets")
    assert "secrets/ missing" in sandbox.cl9("doctor", cwd=p).stdout
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert ignore.read_text() == "*\n" and mode(p / "secrets") == 0o700


@pytest.mark.parametrize("own_ignore", [None, "*.pyc\n"])
def test_a_folder_that_is_somebody_elses_is_left_alone(sandbox, own_ignore):
    p = sandbox.project("p")
    folder = p / "secrets"
    shutil.rmtree(folder)
    folder.mkdir()
    folder.chmod(0o755)
    (folder / "TOKEN").write_text("theirs")
    (folder / "TOKEN").chmod(0o644)
    if own_ignore:
        (folder / ".gitignore").write_text(own_ignore)
    r = sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert r.returncode == 1 and "is not cl9's" in r.stdout, r.stdout + r.stderr
    assert [mode(folder), mode(folder / "TOKEN")] == [0o755, 0o644]
    assert (folder / ".gitignore").exists() == bool(own_ignore) and (own_ignore is None or (folder / ".gitignore").read_text() == own_ignore)
    for args in (("set", "TOKEN"), ("get", "TOKEN"), ("list",)):
        r = sandbox.cl9("secrets", *args, cwd=p, input="v", check=False)
        assert r.returncode == 1 and "is not cl9's" in r.stderr and "theirs" not in r.stdout, (args, r.stderr)
    r = sandbox.cl9(*SHOW, "TOKEN", cwd=p)
    assert r.stdout == "-" and "no secret is set" in r.stderr and (folder / "TOKEN").read_text() == "theirs"


@pytest.mark.parametrize(("section", "says"), [('[secrets]\nprovider = "none"\n', ""), ("", ""),
                                               ('[secrets]\nprovider = "gopass"\n', "`secrets.provider` must be one of none, envdir")])
def test_a_project_without_secrets(sandbox, section, says):
    p = sandbox.project("p")
    manifest = p / ".cl9/project.toml"
    now = re.search(r"\[secrets\]\nprovider = .*\n", manifest.read_text()).group()
    assert now.startswith('[secrets]\nprovider = "envdir"')  # a new project
    manifest.write_text(manifest.read_text().replace(now, section))
    shutil.rmtree(p / "secrets")
    r = sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert not (p / "secrets").exists() and r.returncode == bool(says) and says in r.stdout, r.stdout + r.stderr
    assert "envdir" not in manifest.read_text().split("[secrets]")[-1].split("#")[0]  # not chosen for the owner
    for args in (("set", "TOKEN"), ("get", "TOKEN"), ("list",)):
        r = sandbox.cl9("secrets", *args, cwd=p, input="v", check=False)
        assert r.returncode == 1 and 'provider = "envdir"' in r.stderr, (args, r.stderr)
    (p / "secrets").mkdir()  # a folder of that name is the project's own
    (p / "secrets/TOKEN").write_text("theirs")
    assert seen(sandbox, p, "TOKEN") == ["-"]
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert "secrets/" not in r.stdout


def test_the_github_token_is_asked_for_by_its_name(sandbox):
    p = sandbox.project("p")
    sandbox.git(p, "remote", "add", "origin", "git@github.com:me/p.git")
    f = p / ".cl9/project.toml"
    f.write_text(f.read_text().replace('[storage]\nprovider = "git"', '[storage]\nprovider = "github"'))
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert "credential missing: github for me/p" in r.stdout and "cl9 secrets set GH_TOKEN" in r.stdout and "target_name=me" in r.stdout, r.stdout
    sandbox.cl9("secrets", "set", "GH_TOKEN", cwd=p, input="ghp_x\n")
    assert "credential missing" not in sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert seen(sandbox, p, "GH_TOKEN") == ["ghp_x"]


def test_the_agent_starts_with_them(sandbox, tmux):
    p = sandbox.project("p")
    f = p / ".cl9/project.toml"
    f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"') + '\n[labels]\nstatus = "active"\n')
    sandbox.cl9("secrets", "set", "TOKEN", cwd=p, input="s3cret\n")
    wrapper, out = sandbox.root / "claude-env", sandbox.root / "env"
    wrapper.write_text(f'#!/bin/sh\nprintf %s "$TOKEN" > {out}.tmp && mv {out}.tmp {out}\nexec {FAKE_CLAUDE} "$@"\n')
    wrapper.chmod(0o755)
    sandbox.cl9("agent", "start", cwd=p, env={"CL9_CLAUDE": str(wrapper)})
    end = time.monotonic() + 10
    while not out.exists():
        assert time.monotonic() < end, "the agent did not start"
        time.sleep(0.02)
    assert out.read_text() == "s3cret"
    assert "s3cret" not in " ".join(tmux.run("list-panes", "-a", "-F", "#{pane_start_command}").stdout.split())


def test_on_another_machine(sandbox):
    server = Machine(sandbox, "server")
    venus = server.project("venus")
    sandbox.cl9("registry", "import", "ssh://server", "--yes")
    r = raw(sandbox, None, "-p", "venus", "secrets", "set", "TOKEN", data=VALUE.encode())
    assert r == b"" and (venus / "secrets/TOKEN").read_bytes() == VALUE.encode()
    assert mode(venus / "secrets/TOKEN") == 0o600
    assert raw(sandbox, None, "-p", "venus", "secrets", "get", "TOKEN") == VALUE.encode()
    assert sandbox.cl9("-p", "venus", "secrets", "list").stdout == "TOKEN\n"
    assert not [c for c in calls(sandbox) if "line one" in c["command"]]
