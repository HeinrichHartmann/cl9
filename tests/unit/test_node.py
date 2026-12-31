"""The node's default isolation, `$CL9_HOME/node.toml` (ADR 0031 §1, §2)."""

import json

import pytest

from cl9 import cli, node
from cl9.manifest import Manifest
from cl9.project import Project
from cl9.providers import nono
from cl9.providers.none import NoIsolation
from cl9.providers.unix_user import UnixUser
from cl9.state import STATE, State


@pytest.fixture
def make(tmp_path, monkeypatch):
    fake = tmp_path / "nono"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    for k, v in {"CL9_HOME": tmp_path / "h", "CL9_NONO": fake, "CL9_CLAUDE": "/x/claude"}.items():
        monkeypatch.setenv(k, str(v))
    monkeypatch.delenv(nono.MARK, raising=False)
    (tmp_path / "h").mkdir()
    root = tmp_path / "p"
    (root / ".cl9").mkdir(parents=True)

    def project(isolation=""):
        Manifest(name="penny", type="research", uuid="u", isolation=isolation, screen_manager="none", labels={"status": "active"}).save(root)
        return Project.load(root)
    return project


def default(value):
    node.file().write_text(f'[isolation]\ndefault = "{value}"\n')


def test_without_the_file_the_node_has_no_opinion(make):
    assert node.load() == node.Node()
    p = make()
    assert isinstance(p.isolation, NoIsolation) and p.diff("isolation") == []
    assert "[isolation]" not in (p.path / "cl9.toml").read_text()
    assert not node.file().exists()  # cl9 never writes it


def test_the_file(make):
    node.file().write_text('[isolation]\ndefault = "nono"\n[projects]\nroot = "~/work"\n')
    n = node.load()
    assert n.isolation == "nono" and n.root.name == "work" and n.root.is_absolute() and not n.problem


@pytest.mark.parametrize("text", ["[isolation", '[isolation]\ndefault = "docker"\n', 'isolation = "nono"\n', '[projects]\nroot = "work"\n',
                                  "[projects]\nroot = 1\n"])
def test_a_malformed_file_is_an_error_and_nothing_left_to_it_starts(make, text):
    node.file().write_text(text)
    p = make()
    assert any(d.severity == "error" and "node.toml" in d.text for d in p.diff("project"))
    with pytest.raises(cli.PartError, match="node.toml"):
        p.isolation.argv(["true"])
    with pytest.raises(cli.click.ClickException, match="node.toml"):
        cli._may_start(make("none"), True)


def test_the_default_applies_to_a_project_that_says_nothing(make):
    default("nono")
    p = make()
    assert isinstance(p.isolation, nono.Nono)
    p.isolation.fix()
    assert p.isolation.argv(["true"])[1:3] == ["-s", "run"]
    p.save()
    assert p.spec.isolation == "" and "[isolation]" not in (p.path / "cl9.toml").read_text()  # not materialized
    default("unix-user")
    assert isinstance(Project.load(p.path).isolation, UnixUser)
    assert isinstance(make("none").isolation, NoIsolation)  # its own wins


@pytest.fixture
def terminal(monkeypatch):
    """A terminal that says yes; what was asked."""
    asked = []
    monkeypatch.setattr(cli.sys, "stdin", type("T", (), {"isatty": lambda s: True})())
    monkeypatch.setattr(cli.click, "confirm", lambda q: asked.append(q) or True)
    return asked


def test_a_differing_project_is_asked_once_and_again_after_a_change(make, terminal):
    default("unix-user")
    cli._may_start(make("none"), False)
    assert terminal == ["penny runs with none, this node's default is unix-user. Start it so?"]
    p = make("none")
    assert json.loads((p.path / STATE).read_text())["isolation"] == {"agreed": "none", "default": "unix-user"}
    cli._may_start(p, False)
    assert len(terminal) == 1
    default("nono")  # the node's default changed
    cli._may_start(make("none"), False)
    assert len(terminal) == 2 and "default is nono" in terminal[1]
    cli._may_start(make("unix-user"), False)  # the project's own changed
    assert len(terminal) == 3
    assert State.load(p.path).isolation_agreed == "unix-user"


@pytest.mark.parametrize(("own", "node_default"), [("", "nono"), ("nono", "nono"), ("none", "")])
def test_nothing_is_asked_without_a_difference(make, terminal, own, node_default):
    if node_default:
        default(node_default)
    cli._may_start(make(own), False)
    assert not terminal and not State.load(make(own).path).isolation_agreed


def test_a_no_starts_nothing_and_is_not_kept(make, terminal, monkeypatch):
    default("nono")
    monkeypatch.setattr(cli.click, "confirm", lambda q: False)
    p = make("none")
    monkeypatch.setattr(type(p.agent), "start", lambda self: pytest.fail("started"))
    with pytest.raises(cli.click.ClickException, match="not agreed to"):
        cli.agent_start(p)
    assert not State.load(p.path).isolation_agreed


def test_yes_and_no_terminal(make, monkeypatch):
    default("nono")
    monkeypatch.setattr(cli.sys, "stdin", type("T", (), {"isatty": lambda s: False})())
    p = make("none")
    with pytest.raises(cli.click.ClickException, match="pass --yes"):
        cli._may_start(p, False)
    assert not State.load(p.path).isolation_agreed
    cli._may_start(p, True)
    cli._may_start(make("none"), False)  # kept
