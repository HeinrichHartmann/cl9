"""The one place where cl9 starts processes. Only providers use it."""

from __future__ import annotations

import shutil
import subprocess
import sys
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
    only stderr is returned. The files are used by their descriptors."""
    return subprocess.run(argv, stdin=subprocess.DEVNULL if stdin is None else stdin, stdout=subprocess.DEVNULL if stdout is None else stdout,
                          stderr=subprocess.PIPE, timeout=timeout, check=False, text=True, errors="replace")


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


def found(exe: str, env: Mapping[str, str]) -> bool:
    return shutil.which(exe, path=env.get("PATH")) is not None
