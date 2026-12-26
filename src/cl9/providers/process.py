"""The one place where cl9 starts processes. Only providers use it."""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

Timeout = subprocess.TimeoutExpired


def capture(argv: list[str], cwd: Path | None = None, input: str | None = None, env: Mapping[str, str] | None = None,
            timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    """Run to the end and return what it printed. Never raises for the exit code; OSError when it cannot start."""
    return subprocess.run(argv, cwd=cwd, input=input, env=env, timeout=timeout, check=False, capture_output=True, text=True,
                          errors="surrogateescape")  # file names can be anything


def attach(argv: list[str], cwd: Path, env: Mapping[str, str]) -> int:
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
