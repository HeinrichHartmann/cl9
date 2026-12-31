"""`Project` and the parts that need no tool, on a plain folder; and the environment, with a direnv that is only told."""

import json
import os
import subprocess

import pytest
from click.testing import CliRunner

from cl9 import projects
from cl9.cli import main
from cl9.manifest import Manifest
from cl9.parts import PartError
from cl9.project import Project
from cl9.providers import direnv, disk, process
from cl9.providers.envdir import Envdir


@pytest.fixture
def plain(tmp_path, monkeypatch):
    """The least a project can be: a plain folder, no tasks, no screen. No tool is ever started for it."""
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "cl9home"))
    monkeypatch.setenv("CL9_SKILL_HOME", str(tmp_path / "skills"))
    monkeypatch.setenv("CL9_LAUNCHCTL", "/nonexistent/launchctl")
    monkeypatch.setenv("CL9_LAUNCH_AGENTS", str(tmp_path / "launch-agents"))
    root = tmp_path / "plain"
    root.mkdir()
    return Project(root, Manifest(name="plain", type="project", storage="none", tasks_provider="none", screen_manager="none"))


def test_fix_goes_through_the_parts_and_asks_the_storage_again(plain, monkeypatch):
    seen = []
    for name, part in plain.parts.items():
        monkeypatch.setattr(part, "fix", lambda name=name: seen.append(name))
    plain.fix()
    assert seen == ["isolation", "storage", "environment", "secrets", "wiki", "tasks", "presentations", "screen", "agent", "snapshot", "storage"]


def test_fix_stops_at_the_first_failure(plain, monkeypatch):
    def fail():
        raise PartError("no")

    monkeypatch.setattr(plain.tasks, "fix", fail)
    with pytest.raises(PartError):
        plain.fix()
    assert (plain.path / "wiki/index.md").exists() and not (plain.path / ".cl9/hooks").exists() and not (plain.path / "AGENTS.md").exists()


def test_diff_of_everything_or_of_what_is_named(plain):
    assert {d.text for d in plain.diff("wiki")} == {"wiki/ missing"} < {d.text for d in plain.diff()}
    plain.fix()
    assert plain.diff("wiki", "agent", "storage") == []


def test_a_plain_folder_never_starts_a_tool(tmp_path, plain, monkeypatch):
    class Nothing:
        def __getattr__(self, name):
            raise AssertionError(f"subprocess.{name} was used")

    for verb in ("diff", "fix"):  # its folder of secrets is made and looked at by a shell, which is no tool of the project's
        monkeypatch.setattr(Envdir, verb, lambda self, v=verb: [] if v == "diff" else None)
    monkeypatch.setattr(disk, "diff", lambda places: [])  # nor are the programs that look at the machine's disk
    monkeypatch.setattr(process, "subprocess", Nothing())
    monkeypatch.setattr(subprocess, "Popen", Nothing())
    cl9 = lambda *args: CliRunner().invoke(main, [*args])
    root = plain.path
    r = cl9("init", str(root), "-t", "project", "--storage", "none", "--tasks", "none", "--screen-manager", "none")
    assert r.exit_code == 0, r.output
    monkeypatch.chdir(root)
    assert cl9("skill", "install").exit_code == 0
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    told = cl9("doctor", "--strict")
    assert told.exit_code == 0 and told.output.endswith("result: info\n"), told.output
    assert cl9("doctor", "--fix").output == told.output  # nothing to do
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    assert json.loads(cl9("wiki", "list", "--json").output)[0]["page"] == "wiki/index.md"
    assert json.loads(cl9("presentation", "list", "--json").output) == []
    assert cl9("task", "list").exit_code == 1
    assert json.loads(cl9("list", "--json").output)[0]["project"] == "plain"
    assert plain.storage.changes() is None  # no history: no answer


# ---- the environment ----------------------------------------------------------------------------

@pytest.fixture
def envrc(plain, monkeypatch):
    """The plain project with an .envrc; `answer` is what direnv says to `export json`."""
    (plain.path / ".envrc").write_text("")
    answer, calls = {"code": 0, "out": "", "err": ""}, []

    def capture(argv, cwd=None, **_):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, answer["code"], answer["out"], answer["err"])

    monkeypatch.setattr(direnv, "capture", capture)
    monkeypatch.setattr(direnv.shutil, "which", lambda name, path=None: f"/bin/{name}" if name == "direnv" or path == "/mine" else None)
    return plain, answer, calls


def test_vars_are_loaded_once_over_cl9s_own(envrc, monkeypatch):
    p, answer, calls = envrc
    monkeypatch.setenv("OLD", "x")
    answer["out"] = json.dumps({"PATH": "/mine", "OLD": None})
    assert p.environment.vars()["PATH"] == "/mine" and "OLD" not in p.environment.vars() and p.environment.vars()["HOME"] == os.environ["HOME"]
    assert calls == [["direnv", "export", "json"]]
    p.spec.tools = ["tool"]  # found only on the project's PATH
    assert p.diff("environment") == []


def test_nothing_from_direnv_means_it_is_loaded_already(envrc):
    p, _, _ = envrc
    assert dict(p.environment.vars()) == dict(os.environ)


def test_a_refused_envrc_is_told_and_no_command_runs_without_it(envrc, monkeypatch):
    p, answer, _ = envrc
    answer.update(code=1, out=json.dumps({"DIRENV_DIR": "x"}), err="\x1b[31mdirenv: error .envrc is blocked\x1b[0m")
    assert ("warn", True) in [(d.severity, d.text.endswith(".envrc is blocked")) for d in p.diff("environment")]
    assert dict(p.environment.vars()) == dict(os.environ)
    ran = []
    monkeypatch.setattr(direnv, "attach", lambda argv, cwd, env: ran.append((argv, cwd)) or 3)
    with pytest.raises(PartError, match="is blocked"):
        p.environment.run(("make", "x"))
    assert ran == []
    answer.update(code=0, out="")
    assert type(p)(p.path, p.spec).environment.run(("make", "x")) == 3 and ran == [(["make", "x"], p.path)]


def test_the_look_down_stays_on_the_device_of_the_project(plain, monkeypatch):
    (plain.path / "mounted").mkdir()
    (plain.path / "mounted/cl9.toml").write_text("")
    assert "nested" in projects.inner(plain.path, registry=False)
    device = projects._device
    monkeypatch.setattr(projects, "_device", lambda folder: device(folder) + folder.endswith("mounted"))
    assert projects.inner(plain.path, registry=False) == ""
