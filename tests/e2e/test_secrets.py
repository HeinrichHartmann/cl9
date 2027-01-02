"""Secrets as files (ADR 0029): the commands, and what a started command sees. With a user of its own: test_unix_user.py."""

import json
import os
import pty
import re
import select
import shutil
import subprocess
import sys
import time

import pytest
from conftest import FAKE_CLAUDE
from machines import Machine, calls

pytestmark = pytest.mark.slow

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


@pytest.mark.parametrize(("section", "says"), [('[spec.secrets]\nprovider = "none"\n', ""), ("", ""),
                                               ('[spec.secrets]\nprovider = "gopass"\n', "`spec.secrets.provider` must be one of none, envdir")])
def test_a_project_without_secrets(sandbox, section, says):
    p = sandbox.project("p")
    manifest = p / "cl9.toml"
    now = re.search(r"\[spec\.secrets\]\nprovider = .*\n", manifest.read_text()).group()
    assert now.startswith('[spec.secrets]\nprovider = "envdir"')  # a new project
    manifest.write_text(manifest.read_text().replace(now, section))
    shutil.rmtree(p / "secrets")
    r = sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert not (p / "secrets").exists() and r.returncode == bool(says) and says in r.stdout, r.stdout + r.stderr
    assert "envdir" not in manifest.read_text().split("[spec.secrets]")[-1].split("#")[0]  # not chosen for the owner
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
    f = p / "cl9.toml"
    f.write_text(f.read_text().replace('[spec.storage]\nprovider = "git"', '[spec.storage]\nprovider = "github"'))
    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert "credential missing: github for me/p" in r.stdout and "cl9 secrets set GH_TOKEN" in r.stdout and "target_name=me" in r.stdout, r.stdout
    sandbox.cl9("secrets", "set", "GH_TOKEN", cwd=p, input="ghp_x\n")
    assert "credential missing" not in sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert seen(sandbox, p, "GH_TOKEN") == ["ghp_x"]


def test_the_agent_starts_with_them(sandbox, tmux):
    p = sandbox.project("p")
    f = p / "cl9.toml"
    f.write_text(f.read_text().replace('manager = "herdr"', 'manager = "tmux"').replace("[metadata.labels]\n", '[metadata.labels]\nstatus = "active"\n'))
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
    launch = json.loads(sandbox.cl9("info", "--json", cwd=p).stdout)["screen"]["launch"]
    assert "sh" in launch and not [a for a in launch if "\n" in a]  # a screen manager may join them into a shell line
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


def typed_at(sandbox, project, args, answers):
    """`cl9 ARGS` on a terminal, each answer typed after its prompt: what it said, whether the shell got some of it, and how the terminal is."""
    left = ("import select, termios; print('LEFT' if select.select([0], [], [], 0.5)[0] else 'CLEAN'); "
            "f = termios.tcgetattr(0)[3]; print('RESTORED' if f & termios.ECHO and f & termios.ICANON else 'ALTERED')")
    pid, fd = pty.fork()
    if not pid:
        os.chdir(project)
        script = 'trap : INT; py=$1; left=$2; shift 2; "$@"; echo "exit $?"; "$py" -c "$left"'
        os.execve("/bin/sh", ["sh", "-c", script, "sh", sys.executable, left, sandbox.env["CL9_BIN"], *args], sandbox.env)
    out, end, answers = b"", time.monotonic() + 30, [*answers]
    while time.monotonic() < end:
        if select.select([fd], [], [], 0.1)[0]:
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            out += chunk
        if answers and answers[0][0] in out:
            data = answers.pop(0)[1]
            while data:
                data = data[os.write(fd, data[:1024]):]
                time.sleep(0.001)
    os.close(fd)
    os.waitpid(pid, 0)
    return out.decode(errors="replace")


def typed(sandbox, project, data):
    """`secrets set TOKEN` on a terminal, `data` typed after the prompt."""
    return typed_at(sandbox, project, ["secrets", "set", "TOKEN"], [(b"< FILE): ", data)])


@pytest.mark.parametrize("value", ["plain", "  with 'quotes' \"and\" grüße 雪 ", "x" * 5000])  # more than a terminal collects by itself
def test_a_line_typed_on_a_terminal(sandbox, value):
    p = sandbox.project("p")
    out = typed(sandbox, p, value.encode() + b"\n")
    assert "exit 0" in out and "CLEAN" in out and "one line" in out and value not in out, out[-500:]
    assert (p / "secrets/TOKEN").read_bytes() == value.encode() + b"\n"


def test_a_typed_line_can_be_corrected(sandbox):
    p = sandbox.project("p")
    out = typed(sandbox, p, "wrong\x15grü雪\x7f\x08unx\x7fy\x08\r".encode())  # Ctrl-U, Backspace as either byte, Enter
    assert "exit 0" in out and "CLEAN" in out and "wrong" not in out and "grü" not in out and "grun" not in out, out[-500:]
    assert (p / "secrets/TOKEN").read_text() == "grun\n"


@pytest.mark.parametrize(("data", "says"), [
    (b"first\nsecond\nthird\n", "more than one line"), (b"first\nhalf a li", "more than one line"), (b"first\n\n", "more than one line"),
    (b"y" * 5000 + b"\nyyyy\n", "more than one line"), (b"\n", "empty value")])
def test_what_a_terminal_would_cut_is_not_stored(sandbox, data, says):
    p = sandbox.project("p")
    out = typed(sandbox, p, data)
    assert says in out and "exit 1" in out and "CLEAN" in out, out[-500:]
    assert os.listdir(p / "secrets") == [".gitignore"] and "first" not in out and "second" not in out and "yyyy" not in out


@pytest.mark.parametrize("key", ["\x1b[D", "\x17", "\x16", "\x12", "\t", "\x00", "\x1b[200~"],
                         ids=["arrow", "ctrl-w", "ctrl-v", "ctrl-r", "tab", "nul", "paste-marker"])
def test_a_control_character_is_not_stored(sandbox, key):
    p = sandbox.project("p")
    out = typed(sandbox, p, f"hunt{key}er2\n".encode())
    assert "control character" in out and "nothing stored" in out and "exit 1" in out, out[-500:]
    assert "CLEAN" in out and "RESTORED" in out and "hunt" not in out and "er2" not in out
    assert os.listdir(p / "secrets") == [".gitignore"]


@pytest.mark.parametrize(("data", "says"), [
    (b"hunter2\x04", "ended before Enter"), (b"\x04", "empty value"), (b"hunter2\x03", "Aborted")],
    ids=["ctrl-d-mid-line", "ctrl-d-empty", "ctrl-c"])
def test_only_enter_ends_a_value(sandbox, data, says):
    p = sandbox.project("p")
    out = typed(sandbox, p, data)
    assert says in out and "exit 1" in out and "CLEAN" in out and "RESTORED" in out and "hunter2" not in out, out[-500:]
    assert os.listdir(p / "secrets") == [".gitignore"]


def test_what_cannot_be_a_variable_does_not_stop_the_start(sandbox):
    p = sandbox.project("p")
    sandbox.cl9("secrets", "set", "OK", cwd=p, input="fine")
    fits = 131072 - len("FITS") - 2  # what Linux takes for one variable
    for name, data in (("FITS", b"x" * fits), ("LARGE", b"x" * (fits + 10)), ("NUL", b"a\0b"), ("LATIN", b"\xff\xfe")):
        raw(sandbox, p, "secrets", "set", name, data=data)
    code = "import os; e = os.environb; print(len(e[b'FITS']), e[b'OK'], e[b'LATIN'], b'LARGE' in e, b'NUL' in e)"
    r = sandbox.cl9("run", "--", sys.executable, "-c", code, cwd=p)
    assert r.stdout == f"{fits} b'fine' b'\\xff\\xfe' False False\n", r.stdout
    assert "secrets/LARGE is too large for a variable, not set" in r.stderr and "secrets/NUL has NUL bytes, not set" in r.stderr
    assert "xxxx" not in r.stderr


def stand_in(path, script):
    path.write_text("#!/bin/sh\n" + script)
    path.chmod(0o755)
    return str(path)


# each says in the log whether the secret was set when it ran: the order is isolation, environment, loader
def with_claude(sandbox):
    """A PATH with a `claude`: under mise cl9 looks whether it is there, and not every machine has one."""
    (sandbox.root / "bin").mkdir(exist_ok=True)
    stand_in(sandbox.root / "bin/claude", "exit 0\n")
    return f"{sandbox.root / 'bin'}:{sandbox.env['PATH']}"


def test_with_mise(sandbox):
    p = sandbox.project("p")
    f, log = p / "cl9.toml", sandbox.root / "order"
    f.write_text(f.read_text() + '\n[spec.environment]\nprovider = "mise"\n')
    sandbox.cl9("secrets", "set", "TOKEN", cwd=p, input="s3cret")
    mise = stand_in(sandbox.root / "mise", f'[ "$1" = exec ] || exit 0\nshift 2\necho "mise ${{TOKEN-unset}}" >> {log}\n'
                    'export TOKEN=of-mise FROM_MISE=1\nexec "$@"\n')
    r = sandbox.cl9("run", "--", "sh", "-c", 'echo "$TOKEN $FROM_MISE"', cwd=p, env={"CL9_MISE": mise, "PATH": with_claude(sandbox)})
    assert r.stdout == "s3cret 1\n" and log.read_text().splitlines()[-1] == "mise unset", r.stdout + log.read_text()


def test_with_nono(sandbox):
    p = sandbox.project("p")
    f, log = p / "cl9.toml", sandbox.root / "order"
    f.write_text(f.read_text() + '\n[spec.isolation]\nprovider = "nono"\n'
                 + '\n[spec.environment]\nprovider = "mise"\n')
    nono = stand_in(sandbox.root / "nono", f'case " $* " in *" --dry-run "*) exit 0 ;; esac\nwhile [ "$1" != -- ]; do shift; done; shift\n'
                    f'echo "nono ${{TOKEN-unset}}" >> {log}\nIN_NONO=1 exec "$@"\n')
    mise = stand_in(sandbox.root / "mise", f'[ "$1" = exec ] || exit 0\nshift 2\necho "mise ${{IN_NONO-outside}} ${{TOKEN-unset}}" >> {log}\nexec "$@"\n')
    env = {"CL9_NONO": nono, "CL9_MISE": mise, "PATH": with_claude(sandbox)}
    sandbox.cl9("doctor", "--fix", cwd=p, env=env, check=False)  # writes the rules
    sandbox.cl9("secrets", "set", "TOKEN", cwd=p, input="s3cret")
    log.write_text("")
    r = sandbox.cl9("run", "--", "sh", "-c", 'echo "$TOKEN"', cwd=p, env=env)
    said = log.read_text().splitlines()  # before them, mise is asked about the tools
    assert r.stdout == "s3cret\n" and said[-2:] == ["nono unset", "mise 1 unset"], r.stdout + r.stderr + log.read_text()
