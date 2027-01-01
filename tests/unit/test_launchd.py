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


def configure(mac, port: int, *addresses: str) -> None:
    (mac / "home").mkdir(exist_ok=True)
    (mac / "home/daemon.toml").write_text(f"port = {port}\nlisten = {list(addresses or ('127.0.0.1',))}\n")


def agent(mac) -> dict:
    return plistlib.loads((mac / "agents/cl9d.plist").read_bytes())


def test_the_agent_file(mac):
    port = free_port()
    configure(mac, port)
    r = cl9("install")
    assert r.exit_code == 0 and f"http://127.0.0.1:{port}/" in r.output, r.output
    a = agent(mac)
    assert a["Label"] == "cl9d" and a["RunAtLoad"] and a["KeepAlive"] and a["ThrottleInterval"] == 60
    assert a["SoftResourceLimits"] == {"NumberOfFiles": 4096}
    assert a["EnvironmentVariables"] == {"CL9_HOME": str((mac / "home").resolve())}
    shell, flags, line = a["ProgramArguments"]
    make, run = line.split("; ")
    cache = (mac / "home/cache").resolve()
    assert (shell, flags, shlex.split(make)) == ("/bin/zsh", "-lc", ["mkdir", "-p", str(cache)])
    words = shlex.split(run)
    assert words[0] == "exec" and Path(words[1]).is_absolute() and Path(words[1]).name == "cl9"
    assert words[2:] == ["daemon", "run", ">>", str(cache / "daemon.log"), "2>&1"]


def test_a_taken_port_is_installed_and_said(mac):
    with socket.socket() as other:
        other.bind(("0.0.0.0", 0))  # a UI on all addresses
        other.listen(8)
        port = other.getsockname()[1]
        configure(mac, port)
        r = cl9("install")
        assert r.exit_code == 0 and "the UI is served there once the port is free" in r.output, r.output
    assert (mac / "launchd/loaded").exists()
    assert "once the port is free" not in cl9("install").output


def test_a_wrong_configuration_is_refused(mac):
    configure(mac, 8790, "127.0.0.1", "0.0.0.0")
    for command in ("install", "run"):
        r = cl9(command)
        assert r.exit_code == 1 and "means every network" in r.output
    assert not (mac / "agents").exists()
    assert "wrong configuration" in cl9("status").output


def test_status_and_uninstall(mac):
    assert "not installed" in cl9("status").output
    configure(mac, free_port())
    cl9("install")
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


def installed_pin(mac: Path) -> str | None:
    return plistlib.loads((mac / "agents/cl9d.plist").read_bytes()).get("EnvironmentVariables", {}).get("CL9D_PIN")


def test_the_pin_is_kept_in_the_agents_file_only(mac, monkeypatch):
    """ADR 0033: written by `install --pin`, kept by a later install, removed by `--pin ""`, never said."""
    monkeypatch.setenv("CL9D_PIN", "9999")  # only `--pin` writes it
    configure(mac, free_port())
    plist = mac / "agents/cl9d.plist"
    assert cl9("install").exit_code == 0 and installed_pin(mac) is None
    assert "PIN for the UI's actions: not set" in cl9("status").output
    r = cl9("install", "--pin", "4071")
    assert r.exit_code == 0 and installed_pin(mac) == "4071" and "4071" not in r.output
    assert plist.stat().st_mode & 0o777 == 0o600
    plist.chmod(0o644)
    assert cl9("install").exit_code == 0 and installed_pin(mac) == "4071" and plist.stat().st_mode & 0o777 == 0o600
    said = cl9("status").output
    assert "PIN for the UI's actions: set" in said and "4071" not in said
    assert "4071" not in plistlib.loads(plist.read_bytes())["ProgramArguments"][-1]
    assert cl9("install", "--pin", "").exit_code == 0 and installed_pin(mac) is None
    assert sorted(p.name for p in (mac / "agents").iterdir()) == ["cl9d.plist"]
    assert not any("4071" in p.read_text(errors="replace") for p in (mac / "home").rglob("*") if p.is_file())


@pytest.mark.parametrize("pin", ["987", "abcd", "1234567890123"])
def test_a_wrong_pin_is_refused_without_repeating_it(mac, pin):
    for command in ("install", "run"):
        r = cl9(command, "--pin", pin)
        assert r.exit_code == 2 and "4 to 12 digits" in r.output and pin not in r.output
    assert not (mac / "agents").exists()
