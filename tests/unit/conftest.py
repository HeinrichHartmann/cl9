import pytest

from cl9.manifest import Manifest
from cl9.project import Project


@pytest.fixture
def plain(tmp_path, monkeypatch):
    """The least a project can be: a plain folder, no tasks, no screen. No tool is ever started for it."""
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "cl9home"))
    monkeypatch.setenv("CL9_SKILL_HOME", str(tmp_path / "skills"))
    root = tmp_path / "plain"
    root.mkdir()
    return Project(root, Manifest(name="plain", type="project", storage="none", tasks_provider="none", screen_manager="none"))
