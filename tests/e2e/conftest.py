"""End-to-end harness: real cl9 subprocesses against throw-away state, driven only by the CL9_*
overrides. HOME, PATH and git config are never touched."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
FAKE_CLAUDE = HERE / "bin" / "fake-claude"
DEV_CL9 = Path(sys.executable).parent / "cl9"  # the venv's editable build of the working tree
REAL_PATHS = [Path.home() / ".cl9", Path.home() / ".claude/skills/cl9", Path.home() / ".agents/skills/cl9"]
CLEARED = ("TMUX", "TMUX_PANE")
CLEARED_PREFIXES = ("CLAUDE_", "HERDR_")


def pytest_collection_modifyitems(items):
    for item in items:
        if HERE in Path(str(item.fspath)).parents:
            item.add_marker(pytest.mark.e2e)


def snapshot(path: Path):
    """A comparable picture of a real path (for 'unchanged after the suite')."""
    if path.is_symlink():
        return ("link", os.readlink(path))
    if not path.exists():
        return None
    if path.is_file():
        s = path.stat()
        return ("file", s.st_size, s.st_mtime_ns)
    return tuple(sorted((str(p.relative_to(path)), snapshot(p)) for p in path.rglob("*")))


@pytest.fixture(scope="session", autouse=True)
def real_state_untouched():
    before = [snapshot(p) for p in REAL_PATHS]
    yield
    assert [snapshot(p) for p in REAL_PATHS] == before, "the suite changed cl9-owned real state"


class Sandbox:
    def __init__(self, root: Path):
        self.root = root
        self.cl9_home = root / "cl9-home"
        self.skill_home = root / "skill-home"
        self.projects = root / "projects"
        self.projects.mkdir()
        env = {k: v for k, v in os.environ.items() if k not in CLEARED and not k.startswith(CLEARED_PREFIXES)}
        env.update(CL9_HOME=str(self.cl9_home), CL9_SKILL_HOME=str(self.skill_home),
                   CL9_CLAUDE=str(FAKE_CLAUDE), CL9_BIN=str(DEV_CL9))
        self.env = env

    def run(self, argv, cwd: Path | None = None, check: bool = True, input: str | None = None, env: dict | None = None):
        r = subprocess.run([str(a) for a in argv], cwd=cwd, env={**self.env, **(env or {})}, input=input,
                           capture_output=True, text=True, check=False)
        if check and r.returncode != 0:
            raise AssertionError(f"{argv} exited {r.returncode}\n{r.stdout}\n{r.stderr}")
        return r

    def cl9(self, *args, **kw):
        return self.run([DEV_CL9, *args], **kw)

    def git(self, path: Path, *args, **kw):
        ident = ["-c", "user.name=cl9 test", "-c", "user.email=test@cl9.invalid"]  # per command; git config untouched
        return self.run(["git", "-C", path, *ident, *args], **kw)

    def project(self, name: str, type: str = "development", parent: str = "", upstream: bool = False,
                envrc: bool = False, tasks_provider: str = "none") -> Path:
        """A git repo with an initial commit, an optional bare `origin` and `.envrc` (never allowed),
        initialised with the real `cl9 init` and committed, so it starts out clean."""
        path = self.projects / name
        path.mkdir()
        self.git(path, "init", "-q", "-b", "main")
        self.git(path, "commit", "-q", "--allow-empty", "-m", "initial commit")
        if envrc:
            (path / ".envrc").write_text("export CL9_E2E=1\n")
        args = ["init", path, "-t", type, "--tasks-provider", tasks_provider]
        self.cl9(*args, *(["--parent", parent] if parent else []))
        self.git(path, "add", "-A")
        self.git(path, "commit", "-q", "-m", "cl9 init")
        if upstream:
            bare = self.root / "upstream" / f"{name}.git"
            bare.parent.mkdir(exist_ok=True)
            self.run(["git", "init", "-q", "--bare", "-b", "main", bare])
            self.git(path, "remote", "add", "origin", bare)
            self.git(path, "push", "-q", "-u", "origin", "main")
        return path


@pytest.fixture
def sandbox(tmp_path):
    return Sandbox(tmp_path)
