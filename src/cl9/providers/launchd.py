"""launchd, which keeps cl9d running on macOS (ADR 0018): the only code that knows `launchctl` and the agent's file.

Not a part of a project: there is one daemon for all of them. `cl9 daemon` calls it directly."""

from __future__ import annotations

import os
import plistlib
import re
import shlex
import socket
import sys
import time
from pathlib import Path

from .. import env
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


def _port_of_running_agent() -> int | None:
    """The port in the agent's file, when launchd says the agent has a process."""
    code, out, _ = _launchctl("print", _service())
    if code or not re.search(r"^\s*pid = \d+", out, re.MULTILINE):
        return None
    try:
        words = shlex.split(plistlib.loads(agent_file().read_bytes())["ProgramArguments"][-1])
        return int(words[words.index("--port") + 1])
    except (OSError, ValueError, KeyError, IndexError, plistlib.InvalidFileException):
        return None


def _free(host: str, port: int) -> bool:
    """Whether the server could bind it, with the option the server itself uses."""
    family, kind, proto, _, address = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)[0]
    with socket.socket(family, kind, proto) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(address)
        except OSError:
            return False
    return True


def _agent(cl9: str, host: str, port: int) -> dict:
    """Through the user's login shell: launchd's own environment does not find `hc`, `bd`, `td`."""
    log = str(env.home().resolve() / "daemon.log")
    out = {"Label": LABEL, "RunAtLoad": True, "KeepAlive": True, "StandardOutPath": log, "StandardErrorPath": log,
           "ProgramArguments": [os.environ.get("SHELL") or "/bin/zsh", "-lc",
                                "exec " + shlex.join([cl9, "daemon", "run", "--host", host, "--port", str(port)])]}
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


def install(cl9: str, host: str, port: int) -> None:
    """Write the agent's file and load it, in place of an earlier one."""
    try:
        if port != _port_of_running_agent() and not _free(host, port):
            raise PartError(f"port {port} on {host} is taken by another process; stop it or pick another --port; nothing changed")
        _unload()
        env.home().mkdir(parents=True, exist_ok=True)  # launchd does not create the folder of the log
        agent_file().parent.mkdir(parents=True, exist_ok=True)
        agent_file().write_bytes(plistlib.dumps(_agent(cl9, host, port)))
    except OSError as e:
        raise PartError(f"cannot install: {e}") from None
    bootstrap = "bootstrap", f"gui/{os.getuid()}", str(agent_file())
    code, _, err = _launchctl(*bootstrap)
    for _ in range(10):  # right after a bootout launchd may still refuse
        if not code:
            return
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
