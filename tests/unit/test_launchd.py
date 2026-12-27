"""`cl9 daemon install | uninstall | status` against the fake launchctl, on any system: launchd itself is macOS's."""

import plistlib
import shlex
import socket
from pathlib import Path

import pytest
from click.testing import CliRunner

from cl9.cli import main
from cl9.providers import launchd

FAKE = Path(__file__).parents[1] / "e2e/bin/fake-launchctl"


@pytest.fixture
def mac(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CL9_LAUNCHCTL", str(FAKE))
    monkeypatch.setenv("CL9_LAUNCH_AGENTS", str(tmp_path / "agents"))
    monkeypatch.setenv("FAKE_LAUNCHCTL_DIR", str(tmp_path / "launchd"))
    monkeypatch.setenv("SHELL", "/bin/zsh")
    monkeypatch.setattr(launchd, "supported", lambda: True)
    return tmp_path


def cl9(*args):
    return CliRunner().invoke(main, ["daemon", *args])


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def agent(mac) -> dict:
    return plistlib.loads((mac / "agents/cl9d.plist").read_bytes())


def test_the_agent_file(mac):
    port = free_port()
    r = cl9("install", "--port", str(port))
    assert r.exit_code == 0, r.output
    a = agent(mac)
    assert a["Label"] == "cl9d" and a["RunAtLoad"] and a["KeepAlive"] and a["ThrottleInterval"] == 60
    assert a["StandardOutPath"] == a["StandardErrorPath"] == str(mac / "home/daemon.log")
    assert a["EnvironmentVariables"] == {"CL9_HOME": str(mac / "home")}
    shell, flags, line = a["ProgramArguments"]
    words = shlex.split(line)
    assert (shell, flags, words[0]) == ("/bin/zsh", "-lc", "exec") and Path(words[1]).is_absolute() and Path(words[1]).name == "cl9"
    assert words[2:] == ["daemon", "run", "--host", "127.0.0.1", "--port", str(port)]


def test_a_taken_port_is_installed_and_said(mac):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen(8)
        port = str(other.getsockname()[1])
        for host in ("127.0.0.1", "0.0.0.0"):  # taken on this or on all addresses
            r = cl9("install", "--host", host, "--port", port)
            assert r.exit_code == 0 and "the UI is served once the port is free" in r.output, r.output
    assert agent(mac)["ProgramArguments"][-1].endswith(f"--port {port}") and (mac / "launchd/loaded").exists()
    assert "once the port is free" not in cl9("install", "--port", port).output


def test_status_and_uninstall(mac):
    assert "not installed" in cl9("status").output
    cl9("install", "--port", str(free_port()))
    out = cl9("status").output
    assert "launchd agent: installed" in out and "daemon: not running" in out
    assert cl9("uninstall").output == "uninstalled\n"
    assert not (mac / "agents/cl9d.plist").exists() and not (mac / "launchd/loaded").exists()
    r = cl9("uninstall")
    assert r.exit_code == 0 and r.output == "not installed\n"


def test_other_systems_are_refused(mac, monkeypatch):
    monkeypatch.setattr(launchd, "supported", lambda: False)
    r = cl9("install")
    assert r.exit_code == 1 and "cl9 daemon run" in r.output and not (mac / "agents").exists()
    assert cl9("uninstall").output == "not installed\n"
