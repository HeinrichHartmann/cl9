import os
import subprocess

import pytest
from click.testing import CliRunner

from cl9 import doctor
from cl9.cli import main
from cl9.init import plan_and_apply
from cl9.manifest import Manifest, find_root


def sev(findings, check):
    return {f.severity for f in findings if f.check == check}


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def test_init_creates_standard_files(repo):
    acts = plan_and_apply(repo, name="demo", type="research")
    assert {a.path for a in acts if a.verb == "create"} >= {
        ".cl9/project.toml", "AGENTS.md", "wiki/index.md", "wiki/schemas/page.schema.json"}
    assert os.readlink(repo / "CLAUDE.md") == "AGENTS.md"
    assert ".cl9/local/" in (repo / ".gitignore").read_text()
    m = Manifest.load(repo)
    assert (m.name, m.type, m.main.harness) == ("demo", "research", "claude")


def test_init_is_idempotent_and_never_overwrites(repo):
    plan_and_apply(repo, name="demo", type="research")
    (repo / "AGENTS.md").write_text("mine")
    acts = plan_and_apply(repo, name="demo", type="research")
    assert all(a.verb == "skip" for a in acts)
    assert (repo / "AGENTS.md").read_text() == "mine"
    assert (repo / ".gitignore").read_text().count(".cl9/local/") == 1


def test_init_keeps_existing_claude_md(repo):
    (repo / "CLAUDE.md").write_text("old brief")
    plan_and_apply(repo, name="demo", type="domain")
    assert not (repo / "AGENTS.md").exists()
    assert (repo / "CLAUDE.md").read_text() == "old brief"
    assert "error" in sev(doctor.run(repo), "brief")


def test_dry_run_writes_nothing(repo):
    plan_and_apply(repo, name="demo", type="research", dry_run=True)
    assert not (repo / ".cl9").exists() and not (repo / "AGENTS.md").exists()


def test_fresh_init_only_misses_beads(repo, monkeypatch):
    plan_and_apply(repo, name="demo", type="research")
    fs = doctor.run(repo)
    errors = {f.check for f in fs if f.severity == "error"}
    assert errors <= {"tasks"}
    assert sev(fs, "manifest") >= {"ok"}
    (repo / ".beads").mkdir()
    monkeypatch.setattr(doctor.shutil, "which", lambda t: "/bin/" + t)
    assert not [f for f in doctor.run(repo) if f.severity == "error"]


def test_doctor_on_empty_folder_reports_everything(tmp_path):
    checks = {f.check for f in doctor.run(tmp_path) if f.severity == "error"}
    assert {"manifest", "brief", "wiki", "tasks"} <= checks
    assert "warn" in sev(doctor.run(tmp_path), "git")


def test_wiki_header_validation(repo):
    plan_and_apply(repo, name="demo", type="research")
    (repo / "wiki" / "good.md").write_text("---\ntype: topic\nid: good\ntitle: G\nupdated: '2026-12-23'\nsources: []\n---\nx")
    (repo / "wiki" / "bad.md").write_text("no header")
    (repo / "wiki" / "sources.d").mkdir()
    (repo / "wiki" / "sources.d" / "raw.md").write_text("raw, ignored")
    msgs = [f.message for f in doctor.run(repo) if f.check == "wiki" and "schema" in f.message]
    assert len(msgs) == 1 and "1/3 pages" in msgs[0] and "bad.md" in msgs[0]


def test_manifest_problems(repo):
    plan_and_apply(repo, name="demo", type="research")
    p = repo / ".cl9" / "project.toml"
    p.write_text(p.read_text().replace('type = "research"', 'type = "bogus"'))
    assert any("type" in f.message for f in doctor.run(repo) if f.check == "manifest" and f.severity == "error")


def test_find_root_walks_up(repo):
    plan_and_apply(repo, name="demo", type="research")
    sub = repo / "a" / "b"
    sub.mkdir(parents=True)
    assert find_root(sub) == repo.resolve()


def test_cli_init_doctor_ls(tmp_path):
    r = CliRunner()
    proj = tmp_path / "alpha"
    assert r.invoke(main, ["init", str(proj), "-t", "development"]).exit_code == 0
    res = r.invoke(main, ["doctor", str(proj)])
    assert res.exit_code == 1 and "beads" in res.output
    (tmp_path / "plain").mkdir()
    out = r.invoke(main, ["ls", str(tmp_path), "--all"]).output
    assert "alpha" in out and "plain" in out
    assert "plain" not in r.invoke(main, ["ls", str(tmp_path)]).output
