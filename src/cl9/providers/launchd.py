"""launchd, which keeps cl9d running on macOS (ADR 0018): the only code that knows `launchctl` and the agent's file.

Not a part of a project: there is one daemon for all of them. `cl9 daemon` calls it directly."""

from __future__ import annotations

import os
import plistlib
import shlex
import sys
import time
from pathlib import Path

from .. import env, listen
from ..parts import PartError
from .process import capture

LABEL = "cl9d"


def supported() -> bool:
    return sys.platform == "darwin"


def agent_file() -> Path:
    return env.launch_agents() / f"{LABEL}.plist"


def _service() -> str:
    return f"gui/{os.getuid()}/{LABEL}"


def _launchctl(*args: str) -> tuple[int, str, str]:
    try:
        r = capture([env.launchctl(), *args])
    except OSError as e:
        raise PartError(f"cannot run {env.launchctl()}: {e}") from None
    return r.returncode, r.stdout, r.stderr.strip()


def loaded() -> bool:
    return _launchctl("print", _service())[0] == 0


OPEN_FILES = 4096  # launchd's 256 are few for a server: each client is one


def _agent(cl9: str, log: Path) -> dict:
    """Through the user's login shell: launchd's own environment does not find `hc`, `bd`, `td`. The shell also opens the
    log: launchd would not start the job when somebody has cleaned the cache folder."""
    line = f"mkdir -p {shlex.quote(str(log.parent))}; exec {shlex.join([cl9, 'daemon', 'run'])} >> {shlex.quote(str(log))} 2>&1"
    out = {"Label": LABEL, "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 60,
           "SoftResourceLimits": {"NumberOfFiles": OPEN_FILES},
           "ProgramArguments": [os.environ.get("SHELL") or "/bin/zsh", "-lc", line]}
    if kept := {k: str(Path(v).resolve()) for k in ("CL9_HOME", "XDG_CACHE_HOME") if (v := os.environ.get(k))}:
        out["EnvironmentVariables"] = kept
    return out


def _unload() -> None:
    if not loaded():
        return
    code, _, err = _launchctl("bootout", _service())
    for _ in range(50):  # launchd takes the job down after it has answered
        if not loaded():
            return
        time.sleep(0.1)
    raise PartError(f"launchctl bootout failed: {err or code}")


def install(cl9: str, where: listen.Listen, log: Path) -> list[str]:
    """Write the agent's file and load it, in place of an earlier one. Returns the addresses where somebody else has the port:
    the agent's daemon serves the UI there once it is free."""
    try:
        _unload()  # what answers on the port now is not the agent
        busy = [a for a in where.addresses if listen.taken(a, where.port)]
        agent_file().parent.mkdir(parents=True, exist_ok=True)
        agent_file().write_bytes(plistlib.dumps(_agent(cl9, log.resolve())))
    except OSError as e:
        raise PartError(f"cannot install: {e}") from None
    bootstrap = "bootstrap", f"gui/{os.getuid()}", str(agent_file())
    code, _, err = _launchctl(*bootstrap)
    for _ in range(10):  # right after a bootout launchd may still refuse
        if not code:
            return busy
        time.sleep(0.3)
        code, _, err = _launchctl(*bootstrap)
    raise PartError(f"launchctl bootstrap failed: {err or code}")


def uninstall() -> bool:
    """Unload and remove it; False when there was nothing."""
    there = agent_file().exists()
    if not there and not loaded():
        return False
    _unload()
    agent_file().unlink(missing_ok=True)
    return True
