"""The one place where cl9 starts processes. Only providers use it."""

from __future__ import annotations

import subprocess
from collections.abc import Mapping
from pathlib import Path

Timeout = subprocess.TimeoutExpired


def capture(argv: list[str], cwd: Path | None = None, input: str | None = None, env: Mapping[str, str] | None = None,
            timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    """Run to the end and return what it printed. Never raises for the exit code; OSError when it cannot start."""
    return subprocess.run(argv, cwd=cwd, input=input, env=env, timeout=timeout, check=False, capture_output=True, text=True,
                          errors="surrogateescape")  # file names can be anything
