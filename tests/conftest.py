"""For all tests: nothing lies on a disk in the clear, whatever the machine that runs them has. The stand-ins in disk/ come first on PATH,
for cl9 in the test's process and for the cl9 it starts. A test of the check itself gives its own answers (unit/test_disk.py)."""

import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def encrypted_disk(monkeypatch):
    monkeypatch.setenv("PATH", f"{Path(__file__).parent / 'disk'}{os.pathsep}{os.environ['PATH']}")
