"""The one place where cl9 starts processes. Only providers use it."""

from __future__ import annotations

import contextlib
import math
import os
import selectors
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import IO

from .. import privileges
from . import account

Timeout = subprocess.TimeoutExpired
CompletedProcess = subprocess.CompletedProcess


def capture(argv: list[str], cwd: Path | None = None, input: str | None = None, env: Mapping[str, str] | None = None,
            timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    """Run to the end and return what it printed. Never raises for the exit code; OSError when it cannot start.

    `cwd` is the project's folder for everything that reads its files. When that belongs to a user of its own, the program runs
    as that user and with that user's environment, not `env`: a project's git config or .envrc is code, and never the operator's."""
    if cwd is not None and (user := account.other(cwd)):
        limit = ["timeout", "-k", "2", str(timeout)] if timeout else []  # from inside: we may not end a process of sudo's
        r = subprocess.run(account.argv(user, cwd, [*limit, *argv], ask=False), input=input, check=False, capture_output=True, text=True,
                           errors="surrogateescape", preexec_fn=privileges.regain if privileges.kept() else None)
        if limit and r.returncode == 124:
            raise Timeout(argv, timeout or 0)
        return r
    return subprocess.run(argv, cwd=cwd, input=input, env=env, timeout=timeout, check=False, capture_output=True, text=True,
                          errors="surrogateescape")  # file names can be anything


def as_root(argv: list[str], input: str | None = None) -> int:
    """Run in the user's terminal as root; sudo asks for the password when it wants one."""
    if privileges.is_root():
        return subprocess.run(argv, check=False, cwd="/", input=input, text=True, preexec_fn=privileges.regain if privileges.kept() else None).returncode
    return subprocess.run(["sudo", "--", *argv], check=False, cwd="/", input=input, text=True).returncode


def piped(argv: list[str], stdin: IO[bytes] | None, stdout: IO[bytes] | None, timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    """Run to the end with these files as stdin and stdout (None: nothing), so that large data does not pass through memory;
    only stderr is returned, its beginning and end. The files are used by their descriptors."""
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL if stdin is None else stdin, stdout=subprocess.DEVNULL if stdout is None else stdout,
                          stderr=subprocess.PIPE) as p:
        _, err = _collect(p, 0, math.inf if timeout is None else timeout)
    return subprocess.CompletedProcess(argv, p.returncode, "", err.decode(errors="replace"))


class TooMuch(Exception):
    """A program printed more than it was allowed to, and was ended."""


def bounded(argv: list[str], limit: int, timeout: float) -> subprocess.CompletedProcess[str]:
    """`capture` without stdin for output that may be anything, such as another machine's: TooMuch beyond `limit` bytes of
    stdout, and of stderr only the beginning and the end are kept. `timeout` may be infinite. OSError when it cannot start, Timeout."""
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        out, err = _collect(p, limit, timeout)
    return subprocess.CompletedProcess(argv, p.returncode, out.decode(errors="surrogateescape"), err.decode(errors="replace"))


def _collect(p: subprocess.Popen[bytes], limit: int, timeout: float) -> tuple[bytearray, bytearray]:
    """Read the pipes of `p` there are until it has ended."""
    out, err, end = bytearray(), bytearray(), time.monotonic() + timeout
    left = lambda: None if math.isinf(end) else max(0.0, end - time.monotonic())
    try:
        with selectors.DefaultSelector() as ready:
            for pipe, into in ((p.stdout, out), (p.stderr, err)):
                if pipe is not None:
                    ready.register(pipe, selectors.EVENT_READ, into)
            while ready.get_map():
                if left() == 0:
                    raise Timeout(p.args, timeout, stderr=bytes(err))
                for key, _ in ready.select(left()):
                    if chunk := os.read(key.fd, 65536):
                        key.data.extend(chunk)
                        del err[1024:-8192]
                        if len(out) > limit:
                            raise TooMuch(f"more than {limit} bytes")
                    else:
                        ready.unregister(key.fileobj)
        p.wait(left())
    finally:
        p.kill()  # nothing once it has ended
    return out, err


def start(argv: list[str]) -> subprocess.Popen[bytes]:
    """Start and leave running, with pipes for stdin, stdout and stderr, which the caller has to close. OSError when it
    cannot start."""
    return subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def attach(argv: list[str], cwd: Path | None = None, env: Mapping[str, str] | None = None) -> int:
    """Run in the user's terminal and return the exit code. When cl9's own output goes somewhere else (`broadcast` puts the
    project's name before each line), the command's goes there too, line by line, and it has nothing to read."""
    if sys.stdout is sys.__stdout__:
        return subprocess.run(argv, cwd=cwd, env=env, check=False).returncode
    with subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace") as p:
        assert p.stdout is not None  # stdout=PIPE
        for line in p.stdout:
            sys.stdout.write(line)
    return p.returncode


def relay(argv: list[str], input: bytes) -> int:
    """Run to the end with `input` as stdin, and pass what it prints on to stdout and stderr, each in whole lines as they
    arrive. Returns the exit code. OSError when it cannot start."""
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        assert p.stdin is not None and p.stdout is not None and p.stderr is not None  # pipes
        stdin = p.stdin

        def feed() -> None:  # beside the reading: neither side may wait for the other
            with contextlib.suppress(OSError):  # it need not read it all
                stdin.write(input)
            with contextlib.suppress(OSError):
                stdin.close()

        threading.Thread(target=feed, daemon=True).start()
        rest = {p.stdout: b"", p.stderr: b""}
        with selectors.DefaultSelector() as ready:
            for pipe, into in ((p.stdout, sys.stdout), (p.stderr, sys.stderr)):
                ready.register(pipe, selectors.EVENT_READ, into)
            while ready.get_map():
                for key, _ in ready.select():
                    pipe, chunk = key.fileobj, os.read(key.fd, 65536)
                    lines, newline, tail = (rest[pipe] + chunk).rpartition(b"\n")  # type: ignore[index]
                    rest[pipe] = tail  # type: ignore[index]
                    if newline:
                        key.data.write((lines + newline).decode(errors="replace"))
                        key.data.flush()
                    if not chunk:
                        ready.unregister(pipe)
        for pipe, into in ((p.stdout, sys.stdout), (p.stderr, sys.stderr)):
            into.write(rest[pipe].decode(errors="replace"))
    return p.returncode


def found(exe: str, env: Mapping[str, str]) -> bool:
    return shutil.which(exe, path=env.get("PATH")) is not None
