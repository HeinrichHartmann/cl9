"""launchd, which keeps cl9d running on macOS (ADR 0018): the only code that knows `launchctl` and the agent's file.

Not a part of a project: there is one daemon for all of them. `cl9 daemon` calls it directly."""

from __future__ import annotations

import os
import plistlib
import shlex
import sys
import time
from pathlib import Path

from .. import env, port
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


def _agent(cl9: str, host: str, at: int) -> dict:
    """Through the user's login shell: launchd's own environment does not find `hc`, `bd`, `td`."""
    log = str(env.home().resolve() / "daemon.log")
    out = {"Label": LABEL, "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 60, "StandardOutPath": log, "StandardErrorPath": log,
           "ProgramArguments": [os.environ.get("SHELL") or "/bin/zsh", "-lc",
                                "exec " + shlex.join([cl9, "daemon", "run", "--host", host, "--port", str(at)])]}
    if os.environ.get("CL9_HOME"):
        out["EnvironmentVariables"] = {"CL9_HOME": str(env.home().resolve())}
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


def install(cl9: str, host: str, at: int) -> bool:
    """Write the agent's file and load it, in place of an earlier one. True when somebody else has the port: the agent's
    daemon serves the UI once it is free."""
    try:
        _unload()  # what answers on the port now is not the agent
        busy = port.taken(host, at)
        env.home().mkdir(parents=True, exist_ok=True)  # launchd does not create the folder of the log
        agent_file().parent.mkdir(parents=True, exist_ok=True)
        agent_file().write_bytes(plistlib.dumps(_agent(cl9, host, at)))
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
