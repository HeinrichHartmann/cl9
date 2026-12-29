"""A repository that has a task list already, and files whose line endings stay."""

import json

import pytest

from cl9 import section, textfile
from cl9.manifest import Manifest
from cl9.project import Project
from cl9.providers import beads, process


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(beads, "available", lambda environment: True)
    (tmp_path / ".beads").mkdir()
    (tmp_path / ".beads/metadata.json").write_text(json.dumps({"dolt_mode": "embedded", "dolt_database": "penny", "project_id": "x"}))
    return Project(tmp_path, Manifest(name="p", type="project", tasks_provider="beads", storage="none"))


def database(project, name):
    (project.path / f".beads/embeddeddolt/{name}/.dolt").mkdir(parents=True)


def errors(project):
    return [d.text for d in project.tasks.diff() if d.severity == "error"]


def test_a_clone_loads_the_tasks_of_the_repository(project, monkeypatch):
    ran = []
    monkeypatch.setattr(beads.Beads, "_call", lambda self, argv, **k: ran.append(argv) or database(project, "penny") or process.CompletedProcess(argv, 0, "", ""))
    assert "only the settings from git" in errors(project)[0]
    project.tasks.fix()
    assert ran == [["bd", "--sandbox", "bootstrap", "--yes"]] and errors(project) == []
    project.tasks.fix()
    assert len(ran) == 1


def test_a_database_of_another_list_is_named_and_left_alone(project, monkeypatch):
    database(project, "Penny")  # on macOS the same folder as `penny`
    monkeypatch.setattr(beads.Beads, "_call", lambda *a, **k: pytest.fail("changed something"))
    assert "two task lists for one repository" in errors(project)[0]
    project.tasks.fix()


def test_a_server_or_no_settings_say_nothing(project):
    (project.path / ".beads/metadata.json").write_text('{"dolt_mode": "server", "dolt_database": "penny"}')
    assert errors(project) == []
    (project.path / ".beads/metadata.json").unlink()
    assert errors(project) == []


@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_line_endings_stay(tmp_path, end):
    p = Project(tmp_path, Manifest(name="p", type="project", tasks_provider="none", storage="none"))
    (tmp_path / ".cl9").mkdir()
    (tmp_path / ".gitignore").write_bytes(f"a{end}b".encode())
    (tmp_path / "AGENTS.md").write_bytes(f"# p{end}text{end}".encode())
    p._fix_folder()
    section.fix(p)
    ignore, brief = (tmp_path / ".gitignore").read_bytes().decode(), (tmp_path / "AGENTS.md").read_bytes().decode()
    assert ignore.startswith(f"a{end}b{end}.cl9/{end}") and brief.startswith(f"# p{end}text{end}{end}") and section.has_pointer(brief)
    assert ignore.count("\n") == ignore.count(end) and brief.count("\n") == brief.count(end)


def test_mostly_one_kind_of_line_ending_decides(tmp_path):
    f = tmp_path / "f"
    f.write_bytes(b"a\r\nb\r\nc\n")
    textfile.append(f, "d\n")
    assert f.read_bytes() == b"a\r\nb\r\nc\nd\r\n"
