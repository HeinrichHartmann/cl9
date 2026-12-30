"""Secrets as files (ADR 0029): names and modes. The commands and what they start: tests/e2e/test_secrets.py."""

import os

import pytest

from cl9.manifest import Manifest
from cl9.parts import Credential, PartError
from cl9.project import Project
from cl9.providers import supplied


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".cl9").mkdir()
    return Project(tmp_path, Manifest(name="demo", type="project", uuid="u", tasks_provider="none"))


@pytest.mark.parametrize("name", ["", ".", "..", ".hidden", "../x", "a/b", "/abs", "a\nb", "a\0b"])
def test_names_that_are_refused(project, name):
    for act in (project.secrets.get, lambda n: project.secrets.set(n, "v")):
        with pytest.raises(PartError, match="not a name"):
            act(name)
    assert not (project.path / "secrets").exists()


@pytest.mark.parametrize("umask", [0, 0o277])
def test_modes_whatever_the_umask(project, umask):
    old = os.umask(umask)
    try:
        project.secrets.set("A", "1")
        project.secrets.set("A", os.fsdecode(b"\xff\r\n"))  # any bytes
    finally:
        os.umask(old)
    folder = project.path / "secrets"
    assert folder.stat().st_mode & 0o777 == 0o700 and (folder / "A").stat().st_mode & 0o777 == 0o600
    assert (folder / "A").read_bytes() == b"\xff\r\n" and project.secrets.names() == ["A"]
    assert sorted(os.listdir(folder)) == [".gitignore", "A"] and (folder / ".gitignore").read_text() == "*\n"


def test_without_secrets_nothing_is_touched(project):
    project.spec.secrets = "none"
    p = Project(project.path, project.spec)
    p.secrets.fix()
    assert p.secrets.argv(["x"]) == ["x"] and p.secrets.names() is None and p.secrets.diff() == [] and not (p.path / "secrets").exists()
    with pytest.raises(PartError, match="keeps no secrets"):
        p.secrets.set("A", "1")


def test_a_manifest_says_none_unless_it_says_otherwise():
    assert Manifest.parse('name = "x"').secrets == "none" and Manifest("x", "project").secrets == "envdir"


def test_the_link_asks_for_what_the_agent_needs_and_no_more():
    hint = supplied.how_to_get(Credential("github", "me/demo"))
    assert "contents=write" in hint and "issues=write" in hint and "actions=read" in hint and "administration" not in hint
