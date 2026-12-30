"""Secrets in gopass with a stand-in; the real one: `make vm-test`, and by hand (ADR 0023)."""

import subprocess

import pytest
from click.testing import CliRunner

from cl9.cli import main
from cl9.manifest import Main, Manifest
from cl9.parts import Credential, PartError
from cl9.project import Project
from cl9.providers import git, supplied

FAKE = """#!/bin/sh
echo "$*" >> "$GOPASS_HOMEDIR/../calls"
[ "$1" = --yes ] && shift
S="$GOPASS_HOMEDIR"; U="$S/unlocked"
case "$1 $2 $3" in
  "setup "*) mkdir -p "$S/.config/gopass/age"; echo "$GOPASS_AGE_PASSWORD" > "$S/.config/gopass/age/identities" ;;
  "age agent status") [ -e "$U" ] || { echo "(locked)"; exit 0; } ;;
  "age agent unlock") [ "$GOPASS_AGE_PASSWORD" = "$(cat "$S/.config/gopass/age/identities")" ] || { echo "x: incorrect passphrase" >&2; exit 1; }; touch "$U" ;;
  "age agent lock") rm -f "$U" ;;
  "ls --flat ") ls "$S/entries" 2>/dev/null | sed 's#__#/#' ;;
  "show -o "*) [ -e "$U" ] && cat "$S/entries/$(echo "$3" | sed 's#/#__#')" ;;
esac
"""


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/gopass").write_text(FAKE)
    (tmp_path / "bin/gopass").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin")
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "h"))
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setattr(git, "origin", lambda root: "git@github.com:me/demo.git")
    root = tmp_path / "demo"
    (root / ".cl9").mkdir(parents=True)
    Manifest(name="demo", type="project", uuid="u", main=Main(profile="claude"), secrets="gopass", tasks_provider="none").save(root)
    monkeypatch.chdir(root)
    return Project.load(root)


def texts(project):
    return " | ".join(d.text for d in [*project.secrets.diff(), *project.environment._lacking()])


def test_from_nothing_to_a_token_in_the_environment(project):
    seen = lambda: subprocess.run(project.environment.supply(["sh", "-c", "echo ${GH_TOKEN:-none}"]), capture_output=True, text=True, check=True).stdout.strip()
    assert "no store for secrets yet" in texts(project)
    with pytest.raises(PartError, match="cl9 secret unlock"):
        project.environment.ready()
    unlock = lambda p: CliRunner().invoke(main, ["secret", "unlock"], input=f"{p}\n")
    assert unlock("pass").exit_code == 0
    project.secrets.ready()
    assert "credential missing: github for me/demo" in texts(project) and "target_name=me" in texts(project) and seen() == "none"
    entries = project.path / ".cl9/gopass/entries"
    entries.mkdir()
    (entries / "github__token").write_text("s3cret")
    assert texts(project) == "" and seen() == "s3cret"
    assert CliRunner().invoke(main, ["secret", "lock"]).exit_code == 0
    assert "locked" in texts(project) and seen() == "none"
    r = unlock("wrong")
    assert r.exit_code == 1 and "wrong passphrase" in r.output
    assert "pass" not in (project.path / ".cl9/calls").read_text()  # never an argument
    assert "s3cret" not in " ".join(project.agent.command()) and "GH_TOKEN" in " ".join(project.agent.command())


def test_the_link_asks_for_what_the_agent_needs_and_no_more():
    hint = supplied.how_to_get(Credential("github", "me/demo"))
    assert "contents=write" in hint and "issues=write" in hint and "actions=read" in hint and "administration" not in hint


def test_without_a_provider(project):
    project.spec.secrets = "none"
    p = Project(project.path, project.spec)
    assert p.environment.supply(["x"]) == ["x"] and p.secrets.diff() == [] and p.environment._lacking() == []
    with pytest.raises(PartError, match="no secrets provider"):
        p.secrets.unlock("x")
