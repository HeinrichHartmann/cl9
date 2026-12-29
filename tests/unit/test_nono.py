"""The nono providers with a stand-in for nono. The real one: tests/e2e/test_nono_real.py."""

import json

import pytest
from click.testing import CliRunner

from cl9 import cli
from cl9.manifest import Main, Manifest
from cl9.parts import PartError
from cl9.project import Project
from cl9.providers import nono


@pytest.fixture
def make(tmp_path, monkeypatch):
    fake = tmp_path / "nono"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    for k, v in {"CL9_HOME": tmp_path / "h", "CL9_NONO": fake, "CL9_CLAUDE": "/x/claude"}.items():
        monkeypatch.setenv(k, str(v))
    monkeypatch.delenv(nono.MARK, raising=False)
    monkeypatch.setattr(nono.sys, "platform", "darwin")
    root = tmp_path / "p"
    (root / ".cl9").mkdir(parents=True)

    def project(provider):
        Manifest(name="p", type="research", uuid="u", main=Main(profile="claude-yolo", session="S"), isolation=provider, screen_manager="none",
                 labels={"status": "active"}).save(root)
        return Project.load(root)
    return project


@pytest.mark.parametrize("provider", ["nono", "nono-global-read"])
def test_the_default_is_written_once_and_used(make, provider):
    p = make(provider)
    with pytest.raises(PartError, match="agreed"):
        p.agent.command()
    p.isolation.fix()
    rules, approved = p.path / nono.RULES, p.path / nono.APPROVED
    assert json.loads(rules.read_text())["extends"] == nono.PACK and rules.read_text() == approved.read_text() == nono.shipped(provider)
    line = p.agent.command()
    assert line[1:7] == ["-s", "run", "--profile", str(approved), "--allow-cwd", "--"]
    assert line[7:] == ["/x/claude", "--resume", "S", "--dangerously-skip-permissions"]
    rules.write_text(rules.read_text().replace('"$HOME/.npm"', '"$HOME/.npm", "$HOME/more"'))
    p.isolation.fix()
    assert "$HOME/more" in rules.read_text() and "$HOME/more" not in approved.read_text()
    assert [ln[0] for ln in p.isolation.waiting()] == ["-", "+"] and "has changed" in p.isolation.diff()[0].text


def test_start_shows_the_change_and_uses_it_only_when_agreed(make, monkeypatch):
    p = make("nono")
    p.isolation.fix()
    rules, approved = p.path / nono.RULES, p.path / nono.APPROVED
    rules.write_text(rules.read_text().replace('"$HOME/.npm"', '"$HOME/.npm", "$HOME/more"'))
    monkeypatch.chdir(p.path)
    start = lambda: CliRunner().invoke(cli.main, ["start"]).output
    assert "$HOME/more" in start() and "$HOME/more" not in approved.read_text()  # no terminal: nobody is asked
    monkeypatch.setattr(cli.sys, "stdin", type("T", (), {"isatty": lambda s: True})())
    for answer in (False, True):
        monkeypatch.setattr(cli.click, "confirm", lambda q, answer=answer: answer)
        with pytest.raises(cli.click.ClickException, match="no screen manager"):
            cli.start(Project.load(p.path))
        assert ("$HOME/more" in approved.read_text()) is answer


def test_switching_off_or_over_is_a_change_too(make):
    make("nono").isolation.fix()
    p = make("none")
    with pytest.raises(PartError, match="ran inside nono"):
        p.agent.command()
    assert p.isolation.waiting()
    p.isolation.fix()  # nothing in the way of `doctor --fix`
    p = make("nono-global-read")
    p.isolation.fix()  # the unedited default of the other one is replaced, and waits
    assert (p.path / nono.RULES).read_text() == nono.shipped("nono-global-read") and p.isolation.waiting()
    p = make("none")
    p.isolation.agree()
    assert p.agent.command() == ["/x/claude", "--resume", "S", "--dangerously-skip-permissions"]


def test_inside_nothing_is_wrapped_again(make, monkeypatch):
    p = make("nono")
    monkeypatch.setenv(nono.MARK, "x")
    assert p.agent.command()[0] == "/x/claude" and p.isolation.diff() == []


def test_what_is_missing_is_named_and_nothing_starts(make, monkeypatch, tmp_path):
    p = make("nono-global-read")
    p.isolation.fix()
    monkeypatch.setattr(nono.sys, "platform", "linux")
    with pytest.raises(PartError, match="only on macOS"):
        p.agent.command()
    p = make("nono")
    (tmp_path / "nono").write_text("#!/bin/sh\nexit 1\n")
    with pytest.raises(PartError, match="nono pull nolabs-ai/claude"):
        p.agent.command()
    monkeypatch.setenv("CL9_NONO", "/nonexistent/nono")
    with pytest.raises(PartError, match="not installed"):
        p.agent.command()
