"""The node's default isolation, `$CL9_HOME/node.toml` (ADR 0031 §1, §2)."""

import json
import tomllib
from pathlib import Path

import pytest
from click.testing import CliRunner

from cl9 import actions, cli, index, node, resticignore
from cl9.manifest import Manifest
from cl9.project import Project
from cl9.providers import account, nono
from cl9.providers.claude import ClaudeCode
from cl9.providers.none import NoIsolation
from cl9.providers.unix_user import UnixUser
from cl9.state import STATE, State


def may_start(project: Project, yes: bool) -> None:
    """As `cl9 agent start` asks: on a terminal, and only there."""
    actions._may_start(project, yes, cli._ask())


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
    node.file().write_text('[isolation]\ndefault = "nono"\n')
    n = node.load()
    assert n.isolation == "nono" and not n.problem
    node.file().write_text('[projects]\nroot = "~/work"\n')  # cl9 has no projects folder
    assert "`[projects] root`" in node.load().problem


@pytest.mark.parametrize("text", ["[isolation", '[isolation]\ndefault = "docker"\n', 'isolation = "nono"\n', '[projects]\nroot = "/work"\n',
                                  "[projects]\n"])
def test_a_malformed_file_is_an_error_and_nothing_left_to_it_starts(make, text):
    node.file().write_text(text)
    p = make()
    assert any(d.severity == "error" and "node.toml" in d.text for d in p.diff("project"))
    with pytest.raises(cli.PartError, match="node.toml"):
        p.isolation.argv(["true"])
    with pytest.raises(cli.click.ClickException, match="node.toml"):
        may_start(make(), True)
    own = make("none")  # it says its isolation itself: warned, and started
    assert [d.severity for d in own.diff("project") if "node.toml" in d.text] == ["warn"]
    assert own.isolation.argv(["true"]) == ["true"] and own.diff("isolation") == []
    may_start(own, False)


def test_a_malformed_file_keeps_what_was_agreed_to(make):
    default("nono")
    may_start(make("none"), True)
    node.file().write_text("[isolation")
    may_start(make("none"), False)
    assert State.load(make("none").path).isolation_agreed == "none"


@pytest.fixture
def closed(make, monkeypatch):
    """node.toml is there, and reading it is refused, as by nono."""
    default("unix-user")
    read = Path.read_text

    def refused(self, *args, **kwargs):
        if self == node.file():
            raise PermissionError(1, "Operation not permitted", str(self))
        return read(self, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", refused)


def test_inside_nono_the_provider_is_nono_without_the_file(make, closed, monkeypatch):
    monkeypatch.setenv(nono.MARK, "/x/caps")
    p = make()
    assert isinstance(p.isolation, nono.Nono) and p.diff("isolation") == []
    assert p.isolation.argv(["true"]) == ["true"]
    assert not any("node.toml" in d.text for d in p.diff("project"))
    may_start(p, False)
    own = make("none")
    assert not any("node.toml" in d.text for d in own.diff("project"))
    may_start(own, False)


def test_outside_an_unreadable_file_is_an_error(make, closed):
    p = make()
    assert any(d.severity == "error" and "node.toml" in d.text for d in p.diff("project"))
    with pytest.raises(cli.click.ClickException, match="node.toml"):
        may_start(p, True)


def test_a_folder_of_a_cl9_user_is_unix_user_when_undeclared(make, monkeypatch):
    node.file().write_text("[isolation")  # that user's cl9 does not depend on it
    monkeypatch.setattr(account, "owner", lambda path: "cl9-penny")
    p = make()
    assert isinstance(p.isolation, UnixUser) and not p.node_blocks


def test_broadcast_yes_answers_agent_start(make, monkeypatch, tmp_path):
    default("nono")
    idx = index.Index()
    started = []
    for name in ("mars", "venus"):
        root = tmp_path / name
        (root / ".cl9").mkdir(parents=True)
        Manifest(name=name, type="research", uuid=name, isolation="none", screen_manager="none", labels={"status": "active"}).save(root)
        idx.register(name, root)
    idx.save()
    monkeypatch.setattr(ClaudeCode, "status", lambda self: None)
    monkeypatch.setattr(actions, "_start", lambda project: started.append(project.spec.name))
    r = CliRunner().invoke(cli.main, ["broadcast", "--local", "--yes", "agent", "start"])
    assert r.exit_code == 0 and sorted(started) == ["mars", "venus"], r.output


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
    may_start(make("none"), False)
    assert terminal == ["penny runs with none, this node's default is unix-user. Start it so?"]
    p = make("none")
    assert json.loads((p.path / STATE).read_text())["isolation"] == {"agreed": "none", "default": "unix-user"}
    may_start(p, False)
    assert len(terminal) == 1
    default("nono")  # the node's default changed
    may_start(make("none"), False)
    assert len(terminal) == 2 and "default is nono" in terminal[1]
    may_start(make("unix-user"), False)  # the project's own changed
    assert len(terminal) == 3
    assert State.load(p.path).isolation_agreed == "unix-user"


@pytest.mark.parametrize(("own", "node_default"), [("", "nono"), ("nono", "nono"), ("none", "")])
def test_nothing_is_asked_without_a_difference(make, terminal, own, node_default):
    if node_default:
        default(node_default)
    may_start(make(own), False)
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
        may_start(p, False)
    assert not State.load(p.path).isolation_agreed
    may_start(p, True)
    may_start(make("none"), False)  # kept


def test_the_store_of_projects_that_name_none(make):
    p = make()
    assert not p.snapshot.taken
    node.file().write_text('[snapshot]\nlocation = "/srv/store"\n')
    p = Project.load(p.path)
    assert p.snapshot.taken and p.snapshot_location == "/srv/store" and "snapshot" not in tomllib.loads(p.spec.to_toml())["spec"]
    (p.path / "node_modules").mkdir()
    assert p.caches().unconsidered == ["node_modules"]
    text = (p.path / "cl9.toml").read_text()
    (p.path / "cl9.toml").write_text(text + '\n[spec.snapshot]\nlocation = "/srv/own"\n')
    assert Project.load(p.path).snapshot_location == "/srv/own"
    (p.path / "cl9.toml").write_text(text + '\n[spec.snapshot]\nprovider = "none"\n')
    out = Project.load(p.path)
    assert not out.snapshot.taken and not out.spec.problems() and 'provider = "none"' in out.spec.to_toml()


@pytest.mark.parametrize("value", ['"bucket"', "1"])
def test_a_store_that_does_not_say_where_it_is(make, value):
    node.file().write_text(f"[snapshot]\nlocation = {value}\n")
    assert "snapshot.location" in node.load().problem


def test_a_pattern_for_the_top_only(tmp_path):
    (tmp_path / ".resticignore").write_text("$PWD/src\n${PWD}/dist/*\n!$PWD/src/keep\nprice$$\n$PWDX/lib\n")
    out = resticignore.excluder(tmp_path)
    assert out(("src",)) and out(("src", "a")) and not out(("lib", "src")) and not out(("sub", tmp_path.name, "src"))
    assert out(("dist", "a")) and not out(("web", "dist", "a")) and out(("price$",)) and not out(("lib",))
