"""The nono providers with a stand-in for nono. The real one: tests/e2e/test_nono_real.py."""

import json
from pathlib import Path

import pytest

from cl9 import cli
from cl9.manifest import AgentSpec, Manifest
from cl9.parts import PartError
from cl9.project import Project
from cl9.providers import nono, nono_gate
from cl9.state import State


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
        Manifest(name="p", type="research", uuid="u", agent=AgentSpec(args=["--dangerously-skip-permissions"]), isolation=provider, isolation_preset=preset, screen_manager="none",
                 labels={"status": "active"}).save(root)
        State("S").save(root)
        return Project.load(root)
    return project


PRESET = {n: (nono.PRESETS / f"{n}.json").read_text() for n in ("project", "global-read")}


def same(a: str, b: str) -> bool:
    return json.loads(a) == json.loads(b)


@pytest.mark.parametrize("preset", ["", "project", "global-read"])
def test_the_preset_is_written_once_and_used(make, preset):
    p = make("nono", preset)
    assert Project.load(p.path).spec.isolation_preset == preset
    with pytest.raises(PartError, match="agreed"):
        p.agent.command()
    p.isolation.fix()
    rules, approved = p.path / nono.RULES, p.path / nono.AGREED
    assert rules.read_text() == PRESET[preset or "project"] and same(nono_gate.remove(approved.read_text()), nono_gate.remove(PRESET[preset or "project"]))
    assert "cl9-gate" in json.loads(approved.read_text())["command_policies"]["commands"]
    line = p.agent.command()
    assert line[1:7] == ["-s", "run", "--profile", str(approved), "--allow-cwd", "--"]
    assert line[7:] == ["/x/claude", "--resume", "S", "--dangerously-skip-permissions"]
    rules.write_text(rules.read_text().replace('"$HOME/.npm"', '"$HOME/.npm", "$HOME/more"'))
    p.isolation.fix()
    assert "$HOME/more" in rules.read_text() and "$HOME/more" not in approved.read_text()
    assert [ln.split() for ln in p.isolation.pending()] == [["+", '"$HOME/more",']] and "has changed" in p.isolation.diff()[0].text


def test_only_doctor_asks_and_start_only_starts(make, monkeypatch):
    p = make("nono")
    p.isolation.fix()
    p.agent.fix()
    rules, agreed = p.path / nono.RULES, p.path / nono.AGREED
    before = agreed.read_text()
    rules.write_text(before.replace('"$HOME/.npm"', '"$HOME/.npm", "$HOME/more"'))
    asked = []
    monkeypatch.setattr(cli.doctor.click, "confirm", lambda q: asked.append(q) or True)
    monkeypatch.setattr(cli.doctor.sys, "stdin", type("T", (), {"isatty": lambda s: True})())
    launched = []
    monkeypatch.setattr(type(p.screen), "run", lambda self, command: launched.append(command))
    monkeypatch.setattr(type(p.agent), "_came_up", lambda self: None)
    cli.agent_start(p)
    assert launched and not asked and agreed.read_text() == before  # the rules from before
    assert cli.doctor.agreed(p) and asked and "$HOME/more" in agreed.read_text()


def test_start_moves_nothing(make, monkeypatch):
    p = make("unix-user")
    monkeypatch.setattr("cl9.providers.unix_user.as_root", lambda c: pytest.fail("ran as root"))
    monkeypatch.setattr("cl9.providers.mise.Mise.ready", lambda self: pytest.fail("installed something"))
    monkeypatch.setattr(cli.doctor.click, "confirm", lambda q: pytest.fail("asked"))
    monkeypatch.setattr(cli.doctor.sys, "stdin", type("T", (), {"isatty": lambda s: True})())
    with pytest.raises(cli.click.ClickException, match="not isolated yet, nothing started: `cl9 migrate isolation unix-user`"):
        cli.agent_start(p)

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
    assert same(nono_gate.remove((p.path / nono.AGREED).read_text()), PRESET["project"])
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


def test_a_host_without_nono_is_told_first(make, monkeypatch):
    p = make("nono")  # no rules yet: what is missing on the host comes first
    monkeypatch.setenv("CL9_NONO", "/nonexistent/nono")
    with pytest.raises(PartError, match="host has to provide `nono`"):
        p.agent.command()
    assert [d.severity for d in p.isolation.diff()] == ["error"]


def test_the_owner_gets_what_was_shown(make):
    p = make("nono")
    p.isolation.fix()
    rules, agreed = p.path / nono.RULES, p.path / nono.AGREED
    rules.write_text(shown := rules.read_text().replace('"$HOME/.npm"', '"$HOME/.npm", "$HOME/more"'))
    assert p.isolation.pending()
    rules.write_text(shown.replace("more", "evil"))  # edited while the question is on the screen
    p.isolation.apply()
    assert same(nono_gate.remove(agreed.read_text()), shown)


def test_cl9_does_not_load_the_environment_of_an_isolated_project(make, monkeypatch):
    p = make("nono")
    assert not p.isolation.trusts_env() and make("none").isolation.trusts_env()
    monkeypatch.setattr("cl9.providers.direnv.capture", lambda *a, **k: pytest.fail("loaded .envrc"))
    monkeypatch.setattr("cl9.providers.direnv.shutil.which", lambda *a, **k: "/bin/direnv")
    (p.path / ".envrc").write_text("export X=1\n")
    assert "X" not in p.environment.vars()


@pytest.mark.parametrize("isolation", ["none", "nono", "unix-user"])
@pytest.mark.parametrize(("agent", "yolo"), [
    (AgentSpec(), False), (AgentSpec(args=["--dangerously-skip-permissions"]), True),
    (AgentSpec(args=["--model", "Sonnet"]), False)])
def test_isolation_does_not_touch_the_profile(make, monkeypatch, isolation, agent, yolo):
    """#63: whether an agent asks is the owner's choice, with every isolation."""
    p = make(isolation)
    p.spec.agent, p.spec.storage, p.spec.tasks_provider = AgentSpec(**vars(agent)), "none", "none"
    p.save()
    monkeypatch.setattr("cl9.providers.unix_user.UnixUser.diff", lambda self: [])
    for _ in range(2):  # and doctor is done after once
        p = Project.load(p.path)
        assert not [d.text for d in p.diff("project") if "profile" in d.text or "approval" in d.text]
        p.fix()
    p = Project.load(p.path)
    assert p.spec.agent == agent
    monkeypatch.setattr(type(p.isolation), "argv", lambda self, command: [*command])
    assert ("--dangerously-skip-permissions" in p.agent.command()) is yolo


def test_the_gates_rule_is_no_change_of_the_owners(make):
    """ADR 0032: cl9 adds it to the agreed rules and keeps it; other command policies of the owner's stay and are asked about."""
    p = make("nono")
    p.isolation.fix()
    rules, agreed = p.path / nono.RULES, p.path / nono.AGREED
    assert not p.isolation.pending() and not p.isolation.diff()
    old = json.loads(agreed.read_text())
    old["command_policies"]["commands"]["cl9-gate"]["executable"] = "/elsewhere/cl9-gate"
    agreed.write_text(json.dumps(old))
    assert "out of date" in p.isolation.diff()[0].text
    p.isolation.fix()
    assert not p.isolation.diff()
    own = json.loads(rules.read_text()) | {"command_policies": {"commands": {"gh": {"sandbox": {}}}}}
    rules.write_text(json.dumps(own))
    assert any("gh" in ln for ln in p.isolation.pending())
    p.isolation.apply()
    assert set(json.loads(agreed.read_text())["command_policies"]["commands"]) == {"gh", "cl9-gate"}
    assert not p.isolation.pending()


def test_the_gates_rule_does_not_depend_on_who_writes_it(make, monkeypatch, tmp_path):
    """The gate runs as good as unrestricted (ADR 0032 §4): neither the registry nor the caller's PATH is in its rule."""
    p = make("nono")
    monkeypatch.setattr(nono_gate.sys, "platform", "darwin")
    for name in ("CL9_TMUX", "CL9_TMUX_CONF"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PATH", "/usr/bin")
    first = nono_gate.rule(p)
    monkeypatch.setenv("PATH", "/nowhere")
    monkeypatch.setenv("CL9_TMUX", "default")  # says the default: no change
    (tmp_path / "h").mkdir(exist_ok=True)
    (tmp_path / "h/index.toml").write_text('format = 2\n[[project]]\nuuid = "v"\npath = "/elsewhere"\n')
    assert nono_gate.rule(p) == first
    sandbox = first["sandbox"]
    assert sandbox["fs_read"] == sandbox["fs_write"] == ["/"] and sandbox["network"] == {"allow_all": True}
    assert set(sandbox["environment"]["set_vars"]) == {"CL9_HOME", "CL9_GATE_PROJECT", "DO_NOT_TRACK"}


def test_everything_but_nonos_state_where_the_system_cannot_leave_it_out(monkeypatch, tmp_path):
    home = tmp_path / "home"
    for d in ("project", ".config", ".local/share", ".local/state/other", ".local/state/nono", ".nono"):
        (home / d).mkdir(parents=True)
    monkeypatch.setattr(nono_gate.sys, "platform", "linux")
    monkeypatch.setattr(nono_gate.Path, "home", classmethod(lambda cls: home))
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    granted = nono_gate._everything()
    inside = lambda d: any(Path(d).resolve().is_relative_to(q) for q in granted)
    assert all(inside(home / d) for d in ("project", ".config", ".local/share", ".local/state/other")) and inside("/usr/bin")
    assert not inside(home / ".nono") and not inside(home / ".local/state/nono") and "/" not in granted
