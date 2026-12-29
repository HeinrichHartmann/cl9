"""What a project's own user gets: each part says what is missing in its home (ADR 0022)."""

import json
import tomllib
from pathlib import Path

import pytest

from cl9 import profiles
from cl9.manifest import Main, Manifest
from cl9.parts import Home, PartError
from cl9.project import Project
from cl9.providers import claude, git, mise, process


@pytest.fixture
def project(tmp_path, monkeypatch):
    operator = tmp_path / "operator"
    root = operator / "Projects/demo"
    root.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: operator)
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "h"))
    for name, text in {".ssh/deploy-demo": "PRIVATE", ".ssh/deploy-demo.pub": "PUBLIC", ".ssh/known_hosts": "HOSTS", ".ssh/id_other": "NOT THIS",
                       f"{claude._memory(root)}/MEMORY.md": "notes"}.items():
        (operator / name).parent.mkdir(parents=True, exist_ok=True)
        (operator / name).write_text(text)
    monkeypatch.setattr(git, "git", lambda *a: "ssh -i ~/.ssh/deploy-demo -o IdentitiesOnly=yes")
    monkeypatch.setattr(git, "git_global", {"user.name": 'A "B"', "user.email": "a@b.invalid", "init.defaultBranch": ""}.get)
    return Project(root, Manifest(name="demo", type="project", uuid="u", main=Main(profile="claude-yolo"), isolation="unix-user", tasks_provider="beads"))


def fill(project, files):
    """Do what is missing to `files`, as the steps would, and say what it was."""
    home = Home(project.path, Path("/home/cl9-demo/demo"), lambda name: files.get(name, ""))
    todo = [m for part in project.parts.values() for m in part.home(home)]
    for m in todo:
        if m.text.startswith("write ~/"):
            files[m.argv[-1]] = m.input
    return [m.text for m in todo]


def test_everything_is_there_after_once_and_what_was_there_is_kept(project):
    files = {".claude.json": json.dumps({"userID": "x", "projects": {"/other": {"a": 1}}}), ".claude/settings.json": '{"model": "opus"}'}
    texts = fill(project, files)
    assert fill(project, files) == []
    state = json.loads(files[".claude.json"])
    assert state["userID"] == "x" and state["projects"]["/other"] == {"a": 1} and state["hasCompletedOnboarding"]
    assert state["projects"]["/home/cl9-demo/demo"]["hasTrustDialogAccepted"]
    assert json.loads(files[".claude/settings.json"]) == {"model": "opus", "skipDangerousModePermissionPrompt": True}
    assert files[".ssh/deploy-demo"] == "PRIVATE" and "NOT THIS" not in files.values()
    assert files[".claude/projects/-home-cl9-demo-demo/memory/MEMORY.md"] == "notes"
    conf = tomllib.loads(files[mise.CONFIG])
    assert set(conf["tools"]) == {"pipx:HeinrichHartmann/cl9", "github:gastownhall/beads"}
    assert conf["tools"]["pipx:HeinrichHartmann/cl9"] == f"v{mise.__version__}"  # not "latest"
    assert conf["settings"]["trusted_config_paths"] == ["/home/cl9-demo/demo"]
    assert not any("PRIVATE" in t for t in texts)  # shown, so never with content


def test_no_yolo_no_answer_for_it(project):
    project.spec.main.profile = "claude"
    files = {}
    fill(project, files)
    assert ".claude/settings.json" not in files


@pytest.mark.parametrize(("args", "profile"), [(["--dangerously-skip-permissions"], "claude-yolo"), (["--model", "opus"], "own"), ([], "")])
def test_flags_in_resume_become_a_profile(args, profile):
    m = Manifest(name="d", type="project", main=Main(session="S", resume=["claude", "--resume", "S", *args]))
    profiles.keep_flags(m)
    assert m.main.profile == profile
    if profile:
        assert list(profiles.of(m).args) == args


def test_start_needs_a_ready_environment(project, monkeypatch):
    ran = []

    def capture(argv, **k):
        ran.append(argv)
        return process.CompletedProcess(argv, 0, "claude\n" if "sh" in argv else "", "")
    monkeypatch.setattr(mise, "capture", capture)
    monkeypatch.setattr(mise, "found", lambda *a: True)
    monkeypatch.setattr(project.isolation, "argv", lambda command: [*command])
    monkeypatch.setattr(claude.ClaudeCode, "_launch", lambda *a: pytest.fail("launched"))
    with pytest.raises(PartError, match="not in the project's environment: claude"):
        project.agent.start()
    assert ran[0] == ["mise", "install", "--yes"] and not project.spec.main.session


def test_the_version_is_the_same_in_both_places():
    from cl9 import __version__
    assert tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text())["project"]["version"] == __version__


@pytest.mark.parametrize("isolation", ["nono", "unix-user", "none"])
@pytest.mark.parametrize(("main", "args"), [
    (Main(), ["--dangerously-skip-permissions"]),
    (Main(profile="claude"), ["--dangerously-skip-permissions"]),
    (Main(session="S", resume=["claude", "--resume", "S", "--model", "Sonnet"]), ["--model", "Sonnet", "--dangerously-skip-permissions"])])
def test_an_isolated_agent_does_not_ask(tmp_path, monkeypatch, isolation, main, args):
    monkeypatch.setenv("CL9_HOME", str(tmp_path))
    m = Manifest(name="d", type="project", isolation=isolation, main=Main(**vars(main)))
    assert bool(profiles.asks(m)) is (isolation != "none")
    assert profiles.stop_asking(m) is (isolation != "none")
    assert not profiles.asks(m)
    if isolation == "none":
        assert m.main == main
    else:
        assert list(profiles.of(m).args) == args and not profiles.stop_asking(m)


def test_flags_by_hand_and_a_profile_of_the_host_are_left(tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_HOME", str(tmp_path))
    (tmp_path / "harness.toml").write_text('[profiles.shared]\nharness = "claude"\n')
    assert not profiles.asks(Manifest(name="d", type="project", isolation="nono", main=Main(session="S", resume=["claude", "--resume", "S", profiles.YOLO])))
    m = Manifest(name="d", type="project", isolation="nono", main=Main(profile="shared"))
    assert profiles.asks(m) == "shared" and not profiles.stop_asking(m)
