"""For all tests: nothing lies on a disk in the clear, whatever the machine that runs them has. The stand-ins in disk/ come first on PATH,
for cl9 in the test's process and for the cl9 it starts. A test of the check itself gives its own answers (unit/test_disk.py)."""

import os
from pathlib import Path

import pytest


def pytest_configure():
    """Without a test's own CL9_HOME, also when a thread outlives the test that set it, cl9's state is in a place where
    nothing can be read or written: never the real ~/.cl9."""
    os.environ["CL9_HOME"] = f"{os.devnull}/no-cl9-home"


@pytest.fixture(autouse=True)
def no_sandbox_of_our_own(monkeypatch):
    """The suite may be run by an agent in nono: cl9 under test is not inside it, unless a test says so."""
    monkeypatch.delenv("NONO_CAP_FILE", raising=False)
    monkeypatch.delenv("CL9_SANDBOX", raising=False)


@pytest.fixture(autouse=True)
def claude_keeps_its_folder_in_the_home(monkeypatch):
    """The suite may be run by an agent whose Claude keeps its folder elsewhere: a test's home is where cl9 under test looks."""
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)


@pytest.fixture(autouse=True)
def names_who_makes_cl9s_home():
    """On a machine without ~/.cl9, such as CI's, the test at which it appears is named, with what is in it. (The e2e suite
    checks the same once at its end, which does not say who.)"""
    home = Path.home() / ".cl9"
    there = os.path.lexists(home)
    yield
    if not there and os.path.lexists(home):
        found = [f"{p.relative_to(home)}: {p.read_text(errors='replace')[:600] if p.is_file() else ''}" for p in sorted(home.rglob("*"))]
        pytest.fail("~/.cl9 appeared during this test:\n" + "\n".join(found))


@pytest.fixture(autouse=True)
def encrypted_disk(monkeypatch):
    monkeypatch.setenv("PATH", f"{Path(__file__).parent / 'disk'}{os.pathsep}{os.environ['PATH']}")
