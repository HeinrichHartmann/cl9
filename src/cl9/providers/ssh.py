"""SSH, and cl9 on another machine (ADR 0025 §3): the only code that runs `ssh`, and the only place where cl9 builds a cl9
command line, always for another machine.

The command is `<cl9> --local ARGS`, quoted once for the POSIX shell that sshd starts there. `--local` ends the chain: the
other machine answers for itself only. SSH exits 255 when it fails itself; cl9 takes every 255 for that, so a command that
exits 255 by its own will (`cl9 run`) is reported as broken off.

The other machine is given by `host`, a destination for ssh (`[user@]host`; address and key may be in ~/.ssh/config), with an
optional `port`, and `cl9`, the command there. Not a part of a project."""

from __future__ import annotations

import shlex
import sys
import unicodedata
from collections.abc import Sequence
from typing import IO

from .. import env
from . import process

CONNECT = 5  # seconds to get a connection
STARTED = "cl9-started-there"  # said on stderr there just before cl9 starts: what fails after it may have been carried out
SOCKET = 40 + 17  # characters of ssh's `%C` and of what it appends while it makes the socket
SOCKET_PATH = 103  # what every system takes


class SshError(Exception):
    """The other machine's cl9 did not give an answer; the text says what was seen."""


class NotReached(SshError):
    """Nothing ran there."""


class NoCl9(SshError):
    """The machine is reached, and there is no cl9 to run. Nothing ran."""


class BrokenOff(SshError):
    """The command was started and the connection ended, or it did not finish in time: it is not known whether it was
    carried out."""


def clean(text: str) -> str:
    """Without control characters: what another machine says is data, and must not steer a terminal."""
    return "".join(c for c in text if unicodedata.category(c)[0] != "C")


def _said(stderr: str) -> str:
    return next((clean(ln) for ln in reversed(stderr.splitlines()) if ln.strip()), "no reason given")


def _multiplex() -> list[str]:
    """Keep the connection open for the next command, where the socket's path is short enough. It is in cl9's own folder,
    which is there when there are remotes; ssh lets nobody else use it."""
    path = f"{env.home()}/ssh-"
    if len(path) + SOCKET > SOCKET_PATH or "%" in path or any(c.isspace() or c in "\"'" for c in path) or not env.home().is_dir():
        return ["-o", "ControlPath=none"]
    return ["-o", "ControlMaster=auto", "-o", "ControlPersist=60", "-o", f"ControlPath={path}%C"]


def _ssh_line(host: str, port: int | None, command: str, batch: bool, tty: bool = False) -> list[str]:
    options = ["-o", "ForwardAgent=no", "-o", f"ConnectTimeout={CONNECT}", "-o", "ServerAliveInterval=15", *_multiplex()]
    if port is not None:
        options += ["-o", f"Port={port}"]
    if batch:  # nobody can answer a question of ssh's
        options += ["-o", "BatchMode=yes"]
    return [env.ssh(), *options, "-t" if tty else "-T", "--", host, command]


def _cl9(cl9: str, args: Sequence[str]) -> str:
    return shlex.join([cl9, "--local", *args])


def _marked(cl9: str, args: Sequence[str]) -> str:
    return f"echo {STARTED} >&2 && exec {_cl9(cl9, args)}"


def _result(host: str, port: int | None, cl9: str, code: int, stderr: str) -> str:
    """What a captured command printed on stderr, when it ran; else the error."""
    started = STARTED in stderr
    stderr = stderr.replace(f"{STARTED}\n", "", 1)
    if code == 255:
        raise BrokenOff(_said(stderr)) if started else NotReached(_said(stderr))
    if code in (126, 127):  # the shell's "cannot run it", unless the command said so itself
        version(host, port=port, cl9=cl9)
    return stderr


def _timed_out(e: process.Timeout) -> SshError:
    stderr = e.stderr.decode(errors="replace") if isinstance(e.stderr, bytes) else e.stderr or ""
    return (BrokenOff if STARTED in stderr else NotReached)(f"no answer within {e.timeout:g} s")


def version(host: str, batch: bool = True, *, port: int | None = None, cl9: str = "cl9") -> str:
    """What `cl9 --version` says there. NotReached, NoCl9. With `batch` off, ssh may ask the user."""
    try:
        r = process.capture(_ssh_line(host, port, _cl9(cl9, ["--version"]), batch), input="",
                            timeout=env.ssh_timeout() if batch else None)
    except process.Timeout as e:
        raise NotReached(f"no answer within {e.timeout:g} s") from None
    except OSError as e:
        raise NotReached(f"cannot run {env.ssh()}: {e}") from None
    if r.returncode == 255:
        raise NotReached(_said(r.stderr))
    if r.returncode != 0:
        raise NoCl9(_said(r.stderr))
    return clean(r.stdout.strip())


def ask(host: str, args: Sequence[str], input: str | None = None, timeout: float | None = None, *, port: int | None = None,
        cl9: str = "cl9") -> process.CompletedProcess[str]:
    """Run `cl9 --local ARGS` there and return exit code and output, whatever the code. `input` is its stdin (None: empty).
    `timeout`: seconds for all of it, by default a short while. NotReached, NoCl9, BrokenOff."""
    try:
        r = process.capture(_ssh_line(host, port, _marked(cl9, args), batch=True), input=input or "",
                            timeout=env.ssh_timeout() if timeout is None else timeout)
    except process.Timeout as e:
        raise _timed_out(e) from None
    except OSError as e:
        raise NotReached(f"cannot run {env.ssh()}: {e}") from None
    r.stderr = _result(host, port, cl9, r.returncode, r.stderr)
    return r


def stream(host: str, args: Sequence[str], stdin: IO[bytes] | None = None, stdout: IO[bytes] | None = None,
           timeout: float | None = None, *, port: int | None = None, cl9: str = "cl9") -> process.CompletedProcess[str]:
    """`ask` for large data: stdin and stdout are binary files with a descriptor (a file or a pipe), None for nothing. Returns
    exit code and stderr. Without a time limit, unless one is given. NotReached, NoCl9, BrokenOff."""
    try:
        r = process.piped(_ssh_line(host, port, _marked(cl9, args), batch=True), stdin, stdout, timeout)
    except process.Timeout as e:
        raise _timed_out(e) from None
    except OSError as e:
        raise NotReached(f"cannot run {env.ssh()}: {e}") from None
    r.stderr = _result(host, port, cl9, r.returncode, r.stderr)
    return r


def attach(host: str, args: Sequence[str], *, port: int | None = None, cl9: str = "cl9") -> int:
    """Run `cl9 --local ARGS` there with the user's stdin, stdout and stderr, in a terminal when stdin and stdout are one, and
    return its exit code. NotReached and NoCl9 are found out first, so nothing ran; BrokenOff after that."""
    answers = sys.stdin.isatty()
    version(host, batch=not answers, port=port, cl9=cl9)  # also opens the connection that the command then uses
    try:
        code = process.attach(_ssh_line(host, port, _cl9(cl9, args), batch=not answers, tty=answers and sys.stdout.isatty()))
    except OSError as e:
        raise NotReached(f"cannot run {env.ssh()}: {e}") from None
    if code == 255:
        raise BrokenOff("the connection ended")
    return code
