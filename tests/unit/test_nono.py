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
    root = tmp_path / "p"
    (root / ".cl9").mkdir(parents=True)

    def project(provider, preset=""):
        Manifest(name="p", type="research", uuid="u", main=Main(profile="claude-yolo", session="S"), isolation=provider, isolation_preset=preset, screen_manager="none",
                 labels={"status": "active"}).save(root)
        return Project.load(root)
    return project


PRESET = {n: (nono.PRESETS / f"{n}.json").read_text() for n in ("project", "global-read")}


@pytest.mark.parametrize("preset", ["", "project", "global-read"])
def test_the_preset_is_written_once_and_used(make, preset):
    p = make("nono", preset)
    assert Project.load(p.path).spec.isolation_preset == preset
    with pytest.raises(PartError, match="agreed"):
        p.agent.command()
    p.isolation.fix()
    rules, approved = p.path / nono.RULES, p.path / nono.AGREED
    assert json.loads(rules.read_text()) and rules.read_text() == approved.read_text() == PRESET[preset or "project"]
    line = p.agent.command()
    assert line[1:7] == ["-s", "run", "--profile", str(approved), "--allow-cwd", "--"]
    assert line[7:] == ["/x/claude", "--resume", "S", "--dangerously-skip-permissions"]
    rules.write_text(rules.read_text().replace('"$HOME/.npm"', '"$HOME/.npm", "$HOME/more"'))
    p.isolation.fix()
    assert "$HOME/more" in rules.read_text() and "$HOME/more" not in approved.read_text()
    assert [ln[0] for ln in p.isolation.pending()] == ["-", "+"] and "has changed" in p.isolation.diff()[0].text


def test_start_shows_the_change_and_uses_it_only_when_agreed(make, monkeypatch):
    p = make("nono")
    p.isolation.fix()
    rules, approved = p.path / nono.RULES, p.path / nono.AGREED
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


def test_switching_off_is_a_change_too(make):
    make("nono").isolation.fix()
    p = make("none")
    with pytest.raises(PartError, match="ran isolated"):
        p.agent.command()
    assert p.isolation.pending()
    p.isolation.fix()  # nothing in the way of `doctor --fix`
    p.isolation.apply()
    assert p.agent.command() == ["/x/claude", "--resume", "S", "--dangerously-skip-permissions"]


def test_another_preset_only_for_a_new_file(make):
    make("nono").isolation.fix()
    p = make("nono", "global-read")
    p.isolation.fix()
    assert (p.path / nono.RULES).read_text() == PRESET["project"] and not p.isolation.pending()
    (p.path / nono.RULES).unlink()
    p.isolation.fix()
    assert (p.path / nono.RULES).read_text() == PRESET["global-read"] and p.isolation.pending()
    assert (p.path / nono.AGREED).read_text() == PRESET["project"]
    p = make("nono", "everything")
    (p.path / nono.RULES).unlink()
    with pytest.raises(PartError, match="unknown .* 'everything'; there are: global-read, project"):
        p.isolation.fix()


def test_inside_nothing_is_wrapped_again(make, monkeypatch):
    p = make("nono")
    monkeypatch.setenv(nono.MARK, "x")
    assert p.agent.command()[0] == "/x/claude" and p.isolation.diff() == []


def test_nono_says_what_is_wrong_and_nothing_starts(make, monkeypatch, tmp_path):
    p = make("nono")
    p.isolation.fix()
    (tmp_path / "nono").write_text("#!/bin/sh\necho 'nono: Profile not found: nolabs-ai/claude' >&2\nexit 1\n")
    with pytest.raises(PartError, match="Profile not found: nolabs-ai/claude .*nono pull"):
        p.agent.command()
    assert p.isolation.diff()[0].severity == "error"
    monkeypatch.setenv("CL9_NONO", "/nonexistent/nono")
    with pytest.raises(PartError, match="not installed"):
        p.agent.command()


def test_the_owner_gets_what_was_shown(make):
    p = make("nono")
    p.isolation.fix()
    rules, agreed = p.path / nono.RULES, p.path / nono.AGREED
    rules.write_text(shown := rules.read_text().replace('"$HOME/.npm"', '"$HOME/.npm", "$HOME/more"'))
    assert p.isolation.pending()
    rules.write_text(shown.replace("more", "evil"))  # edited while the question is on the screen
    p.isolation.apply()
    assert agreed.read_text() == shown


def test_cl9_does_not_load_the_environment_of_an_isolated_project(make, monkeypatch):
    p = make("nono")
    assert not p.isolation.trusts_env() and make("none").isolation.trusts_env()
    monkeypatch.setattr("cl9.providers.direnv.capture", lambda *a, **k: pytest.fail("loaded .envrc"))
    monkeypatch.setattr("cl9.providers.direnv.shutil.which", lambda *a, **k: "/bin/direnv")
    (p.path / ".envrc").write_text("export X=1\n")
    assert "X" not in p.environment.vars()
