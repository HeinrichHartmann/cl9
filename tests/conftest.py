"""For all tests: nothing lies on a disk in the clear, whatever the machine that runs them has. The stand-ins in disk/ come first on PATH,
for cl9 in the test's process and for the cl9 it starts. A test of the check itself gives its own answers (unit/test_disk.py)."""

import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def no_sandbox_of_our_own(monkeypatch):
    """The suite may be run by an agent in nono: cl9 under test is not inside it, unless a test says so."""
    monkeypatch.delenv("NONO_CAP_FILE", raising=False)
    monkeypatch.delenv("CL9_SANDBOX", raising=False)


@pytest.fixture(autouse=True)
def encrypted_disk(monkeypatch):
    monkeypatch.setenv("PATH", f"{Path(__file__).parent / 'disk'}{os.pathsep}{os.environ['PATH']}")
