"""The runner of `cl9 migrate`, with a migration made for the test."""

import json
from typing import ClassVar

import pytest
from click.testing import CliRunner

from cl9 import index, migrate, privileges, projects
from cl9.cli import main
from cl9.manifest import Manifest
from cl9.migration import RECORD, Migration, Record
from cl9.parts import PartError, Running
from cl9.project import Project
from cl9.providers.claude import ClaudeCode

UUID = "11111111-1111-1111-1111-111111111111"


class Probe(Migration):
    log: ClassVar[list[str]] = []
    fails = False

    def plan(self):
        return ["everything comes along"]

    def carry(self):
        self.log.append("carry")
        self.note("half", "yes")
        if self.fails:
            raise PartError("the disk is full")

    def switch(self):
        self.log.append("switch")
        return self.project


@pytest.fixture
def project(monkeypatch, tmp_path):
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(migrate, "KNOWN", {"probe": {"there": Probe}})
    monkeypatch.setattr(Project, "fix", lambda self: None)
    monkeypatch.setattr(Probe, "log", [])
    monkeypatch.setattr(Probe, "fails", False)
    monkeypatch.setattr(Probe, "new_conversation", False)
    p = tmp_path / "math"
    (p / ".cl9").mkdir(parents=True)
    Manifest(name="math", type="research", uuid=UUID, tasks_provider="none").save(p)
    monkeypatch.chdir(p)
    return p


def agree(monkeypatch, yes=True):
    monkeypatch.setattr(privileges, "is_root", lambda: yes)


def call(*args):
    return CliRunner().invoke(main, ["migrate", *args])


def test_unknown_names_what_there_is(project):
    r = call("probe", "elsewhere")
    assert r.exit_code == 1 and "cl9 migrate probe there" in r.output


def test_without_a_terminal_only_the_plan(project, monkeypatch):
    agree(monkeypatch, False)
    r = call("probe", "there")
    assert r.exit_code == 1 and "everything comes along" in r.output and not Probe.log and not (project / RECORD).exists()


def test_agreed(project, monkeypatch):
    agree(monkeypatch)
    assert call("probe", "there").exit_code == 0
    assert Probe.log == ["carry", "switch"] and not (project / RECORD).exists()


def test_it_is_finished_before_the_rest_is_repaired(project, monkeypatch):
    agree(monkeypatch)
    seen = []
    monkeypatch.setattr(Project, "fix", lambda self: seen.append((self.path / RECORD).exists()))
    assert call("probe", "there").exit_code == 0 and seen == [False]


def test_a_failure_blocks_until_the_same_command_goes_on(project, monkeypatch):
    agree(monkeypatch)
    monkeypatch.setattr(Probe, "fails", True)
    r = call("probe", "there")
    assert r.exit_code == 1 and "the disk is full" in r.output and Probe.log == ["carry"]
    assert json.loads((project / RECORD).read_text())["done"] == {"half": "yes"}

    monkeypatch.setitem(migrate.KNOWN, "other", {"": Probe})
    assert "cl9 migrate probe there" in call("other", "x").output
    p = Project.load(project)
    p.spec.labels["status"] = "active"
    p.save()
    r = CliRunner().invoke(main, ["agent", "start"])
    assert r.exit_code == 1 and "unfinished" in r.output
    assert any("unfinished" in d.text for d in Project.load(project).diff("project"))

    monkeypatch.setattr(Probe, "fails", False)
    assert call("probe", "there").exit_code == 0 and not (project / RECORD).exists()


def test_what_was_left_behind_is_not_registered_again(project):
    Record("location", "ssh://server", moved=True).save(project)
    projects.fix(Project.load(project))
    assert index.load().projects == []
    assert any("has moved to ssh://server" in d.text for d in projects.diff(Project.load(project)))


def test_a_broken_record_is_not_a_finished_one(project):
    (project / RECORD).write_text("{")
    assert "cannot read" in call("probe", "there").output


@pytest.fixture
def running(monkeypatch):
    state = {"now": Running("S", 1, "tmux:%1", "idle", "")}
    monkeypatch.setattr(ClaudeCode, "status", lambda self: state["now"])
    monkeypatch.setattr(ClaudeCode, "here", lambda self: state.get("here", ""))
    monkeypatch.setattr(ClaudeCode, "stop", lambda self: state.update(now=None))
    monkeypatch.setattr(ClaudeCode, "start", lambda self: state.update(now=Running("T", 2, "tmux:%2", "idle", "")))
    return state


def test_not_by_its_own_agent_nor_while_it_works(project, monkeypatch, running):
    agree(monkeypatch)
    running["here"] = "S"
    assert "own agent" in call("probe", "there").output
    running["here"], running["now"] = "", Running("S", 1, "tmux:%1", "working", "")
    assert "is working" in call("probe", "there").output and not Probe.log
    assert call("probe", "there", "--force").exit_code == 0 and running["now"].session == "T"


def test_the_agent_hands_over_first(project, monkeypatch, running):
    agree(monkeypatch)
    monkeypatch.setattr(Probe, "new_conversation", True)
    monkeypatch.setenv("CL9_HANDOVER_WAIT", "0.01")
    sent = []
    monkeypatch.setattr(migrate.sending, "send", lambda p, text, msg, holds: sent.append(text))
    r = call("probe", "there")
    assert r.exit_code == 1 and "no reply" in r.output and running["now"].session == "S" and not (project / RECORD).exists()

    def answers(p, text, msg, holds):
        (project / ".cl9/handover.md").write_text("go on with 7")
        migrate.msgs.add_reply(project, "math", msg, "done", "written")
    monkeypatch.setattr(migrate.sending, "send", answers)
    p = Project.load(project)
    p.state.session = "S"
    p.state.save(project)
    assert call("probe", "there").exit_code == 0 and running["now"].session == "T"
    assert ".cl9/handover.md" in sent[0] and Project.load(project).state.session == ""


def test_the_mark_comes_first(project, monkeypatch, running):
    agree(monkeypatch)
    monkeypatch.setattr(Probe, "new_conversation", True)
    seen = []

    def send(p, text, msg, holds):
        seen.append(Record.load(project))
        raise KeyboardInterrupt  # killed while the agent writes

    monkeypatch.setattr(migrate.sending, "send", send)
    assert call("probe", "there").exit_code != 0
    assert seen[0].since and Record.load(project) and running["now"].session == "S" and not Probe.log
    r = CliRunner().invoke(main, ["info"])
    assert "in migration since" in r.stderr and "cl9 migrate probe there" in r.stderr, r.output
