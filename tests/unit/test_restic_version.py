"""The program has to run, and be new enough: that it is on PATH says neither."""

import os
from types import SimpleNamespace

import pytest

from cl9.providers.restic import Restic


@pytest.mark.parametrize(("script", "says"), [
    ("echo 'restic 0.17.0 compiled with go1.23 on linux/amd64'", ""),
    ("echo 'restic 1.0.0'", ""),
    ("echo 'no version is selected' >&2; echo 'see --help' >&2; exit 1", "restic does not run: no version is selected see --help"),
    ("echo 'restic 0.16.4 compiled with go1.21 on linux/amd64'", "restic 0.16 is too old, 0.17 or newer is needed"),
    ("echo something else", "restic does not run: `restic version` did not say which version it is"),
])
def test_the_version_is_asked(tmp_path, monkeypatch, script, says):
    program = tmp_path / "restic"
    program.write_text(f"#!/bin/sh\n{script}\n")
    program.chmod(0o755)
    monkeypatch.setenv("CL9_RESTIC", str(program))
    project = SimpleNamespace(path=tmp_path, isolation=SimpleNamespace(trusts_env=lambda: True),
                              environment=SimpleNamespace(vars=lambda: os.environ))
    assert Restic(project)._unfit() == says
