"""What `cl9 export` and `cl9 import` leave behind when something stops them halfway, with the stand-in for restic."""

import json
import os
from pathlib import Path

import pytest
from click.testing import CliRunner

from cl9 import index, registry, transfer
from cl9.cli import main
from cl9.parts import PartError
from cl9.project import Project
from cl9.providers.restic import Restic

UUID = "11111111-1111-1111-1111-111111111111"
BIN = Path(__file__).parents[1] / "e2e/bin"


@pytest.fixture
def address(monkeypatch, tmp_path):
    """STORE/UUID of penny, exported: what the fake restic keeps after that."""
    for name in [n for n in os.environ if n.startswith(("RESTIC_", "AWS_", "SNAPSHOT_", "CLAUDE"))]:
        monkeypatch.delenv(name)
    env = {"CL9_HOME": str(tmp_path / "cl9"), "CL9_RESTIC": str(BIN / "fake-restic"), "FAKE_RESTIC_DIR": str(tmp_path / "restic"),
           "RESTIC_PASSWORD": "p", "CL9_CLAUDE": str(BIN / "fake-claude"), "CLAUDE_CONFIG_DIR": str(tmp_path / "claude")}
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    (tmp_path / "cl9").mkdir()
    monkeypatch.setattr(Project, "fix", lambda self, register=False: None)
    from test_import_user import snapshot_of_penny

    return snapshot_of_penny(tmp_path)


def run(*args):
    return CliRunner().invoke(main, [str(a) for a in args])


def tags(tmp_path):
    return [s.get("tags", []) for s in json.loads(next((tmp_path / "restic").glob("*/snapshots.json")).read_text())]


def interrupt(*a, **k):
    raise KeyboardInterrupt


@pytest.fixture
def here(address, tmp_path):
    """penny imported: a folder that can be exported."""
    r = run("import", address, "--to", tmp_path / "here")
    assert r.exit_code == 0, r.output
    return tmp_path / "here"


def export(tmp_path, here, monkeypatch):
    monkeypatch.chdir(here)
    return run("export", "--to", tmp_path / "store", "--yes")


@pytest.mark.parametrize("after_the_tag", [False, True])
def test_an_export_that_cannot_be_tagged_leaves_folder_and_store_as_before(here, tmp_path, monkeypatch, after_the_tag):
    real, seen = Restic.tag_exported, []

    def fails(self, id):
        seen.append(((here / ".cl9/exported.json").exists(), index.load().projects[0].found))
        if after_the_tag:
            real(self, id)
        raise PartError("no tag")

    monkeypatch.setattr(Restic, "tag_exported", fails)
    r = export(tmp_path, here, monkeypatch)
    assert r.exit_code == 1 and "no tag" in r.output and "not exported" in r.output, r.output
    assert seen == [(True, False)]  # marked and noted before the tag
    assert not (here / ".cl9/exported.json").exists() and index.load().projects[0].found
    assert not any("exported" in t for t in tags(tmp_path))


def test_the_folder_stays_marked_when_the_tag_cannot_be_looked_at(here, tmp_path, monkeypatch):
    def fails(self, id):
        (tmp_path / "restic/exit-snapshots").write_text("1")
        raise PartError("the store is gone")

    monkeypatch.setattr(Restic, "tag_exported", fails)
    r = export(tmp_path, here, monkeypatch)
    assert r.exit_code == 1 and "stays marked" in r.output and (here / ".cl9/exported.json").exists(), r.output


@pytest.mark.parametrize("step", ["rename", "untag"])
def test_an_interrupted_import_gives_the_claim_back(address, tmp_path, monkeypatch, step):
    if step == "rename":
        monkeypatch.setattr(transfer.os, "rename", interrupt)
    else:
        real = Restic.untag_exported
        monkeypatch.setattr(Restic, "untag_exported", lambda self, id: (real(self, id), interrupt()))
    r = run("import", address, "--to", tmp_path / "there")
    assert r.exit_code == 1 and "Aborted" in r.output, r.output
    assert tags(tmp_path) == [["exported"]] and not (tmp_path / "there").exists() and not list(tmp_path.glob(".cl9-importing*"))


@pytest.mark.parametrize("what", ["registry", "secrets", "load"])
def test_an_import_that_fails_after_placing_says_how_to_finish(address, tmp_path, monkeypatch, what):
    there = tmp_path / "there"

    def fails(*a, **k):
        raise RuntimeError("broken")

    if what == "registry":
        monkeypatch.setattr(registry, "apply", fails)
    elif what == "secrets":
        monkeypatch.setattr(transfer, "_part", lambda do, real=transfer._part: fails() if getattr(do, "__name__", "") == "fix"
                            else real(do))
    else:
        real = Project.load.__func__
        monkeypatch.setattr(Project, "load", classmethod(lambda cls, p: fails() if p == there.resolve() else real(cls, p)))
    r = run("import", address, "--to", there)
    assert r.exit_code == 1 and str(r.exception) == "broken" and f"run `cl9 import {there.resolve()}` to finish" in r.output, r.output
    assert there.is_dir()


@pytest.mark.parametrize("force", [False, True])
def test_a_snapshot_that_appears_during_the_claim_refuses(address, tmp_path, monkeypatch, force):
    real = Restic.untag_exported

    def untag(self, id):
        freed = real(self, id)
        file = next((tmp_path / "restic").glob("*/snapshots.json"))
        file.write_text(json.dumps([*json.loads(file.read_text()), {"id": "b" * 64, "time": "2026-02-01T00:00:00+01:00"}]))
        return freed

    monkeypatch.setattr(Restic, "untag_exported", untag)
    r = run("import", address, "--to", tmp_path / "there", *(["--force"] if force else []))
    assert "is not the newest" in r.output, r.output
    assert (r.exit_code == 0) is force and (tmp_path / "there").exists() is force
    assert tags(tmp_path) == ([[], []] if force else [["exported"], []])
