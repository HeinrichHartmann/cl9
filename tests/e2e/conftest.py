"""End-to-end harness: real cl9 subprocesses against throw-away state, driven only by the CL9_*
overrides. HOME and git config are never touched; PATH only gets the stand-ins of tests/conftest.py in front."""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
FAKE_CLAUDE = HERE / "bin" / "fake-claude"
FAKE_BD = HERE / "bin" / "fake-bd"
FAKE_HC = HERE / "bin" / "fake-hc"  # always fails: no test reaches a real Herdr
FAKE_NONO = HERE / "bin" / "fake-nono"  # isolates nothing; a test asks for it with CL9_NONO
FAKE_GH = HERE / "bin" / "fake-gh"  # GitHub is a folder in the sandbox
FAKE_TD = HERE / "bin" / "fake-td"  # and so is Todoist
FAKE_LINEAR = HERE / "bin" / "fake-linear"  # and Linear
FAKE_LAUNCHCTL = HERE / "bin" / "fake-launchctl"  # no test reaches the real launchd
FAKE_SSH = HERE / "bin" / "fake-ssh"  # other machines are folders in the sandbox; no test reaches the real ssh
DEV_CL9 = Path(sys.executable).parent / "cl9"  # the venv's editable build of the working tree
REAL_PATHS = [Path.home() / ".cl9", Path.home() / ".claude/skills/cl9", Path.home() / ".agents/skills/cl9",
              Path.home() / "Library/LaunchAgents/cl9d.plist"]
CLEARED = ("TMUX", "TMUX_PANE", "CL9_MSG_ID", "HC_TERMINAL_ID", "CL9D_PIN")
CLEARED_PREFIXES = ("CLAUDE_", "HERDR_", "BEADS_")


def pytest_collection_modifyitems(items):
    for item in items:
        if HERE in Path(str(item.fspath)).parents:
            item.add_marker(pytest.mark.e2e)


def snapshot(path: Path):
    """A comparable picture of a real path (for 'unchanged after the suite')."""
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    except PermissionError:  # the suite is run by an agent in nono: what it cannot read, it cannot write either
        return ("closed",)
    if path.is_symlink():
        return ("link", os.readlink(path))
    if not path.exists():
        return None
    if path.is_file():
        s = path.stat()
        return ("file", s.st_size, s.st_mtime_ns)
    # not `state`: an installed cl9d writes there every 30 s
    return tuple(sorted((str(p.relative_to(path)), snapshot(p)) for p in path.rglob("*") if p.relative_to(path).parts[0] != "state"))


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
        self.github = root / "github"
        self.todoist = root / "todoist"
        self.linear = root / "linear"
        self.launchd = root / "launchd"
        self.launch_agents = root / "launch-agents"
        self.ssh = root / "ssh"
        env = {k: v for k, v in os.environ.items() if k not in CLEARED and not k.startswith(CLEARED_PREFIXES)}
        env.update(CL9_HOME=str(self.cl9_home), CL9_SKILL_HOME=str(self.skill_home),
                   CL9_CLAUDE=str(FAKE_CLAUDE), CL9_HC=str(FAKE_HC),
                   CL9_TMUX=f"cl9-test-{secrets.token_hex(4)}",  # always the private server, never the default one
                   CL9_TMUX_CONF="/dev/null",  # no user tmux.conf in the private server
                   CL9_BIN=str(DEV_CL9), CL9_BD=str(FAKE_BD),
                   # no background git maintenance: a lock file it writes races the tests' folder copies
                   GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="gc.auto", GIT_CONFIG_VALUE_0="0",
                   GIT_CONFIG_KEY_1="maintenance.auto", GIT_CONFIG_VALUE_1="false",
                   CL9_GH=str(FAKE_GH), FAKE_GH_DIR=str(self.github), CL9_GH_PACE="0", CL9_RETRY_SCALE="0",
                   CL9_TD=str(FAKE_TD), FAKE_TD_DIR=str(self.todoist),
                   CL9_LINEAR=str(FAKE_LINEAR), FAKE_LINEAR_DIR=str(self.linear),
                   CL9_LAUNCHCTL=str(FAKE_LAUNCHCTL), CL9_LAUNCH_AGENTS=str(self.launch_agents), FAKE_LAUNCHCTL_DIR=str(self.launchd),
                   CL9_SSH=str(FAKE_SSH), FAKE_SSH_DIR=str(self.ssh),
                   CLAUDE_CONFIG_DIR=str(root / "claude-config"),  # where an agent's notes are read and written
                   DO_NOT_TRACK="1")  # bd's own switch: without it every bd call queues a metrics file under ~/.beads
        self.env = env
        self.bd = str(FAKE_BD)

    def use_real_bd(self) -> None:
        """For `real_bd` tests: cl9 and the helpers run the bd on PATH."""
        if not shutil.which("bd"):
            pytest.skip("bd not installed")
        self.env.pop("CL9_BD")
        self.bd = "bd"

    def run(self, argv, cwd: Path | None = None, check: bool = True, input: str | None = None, env: dict | None = None):
        full = {**self.env, **(env or {})}
        # send types into panes: never without the private tmux server and the failing herdr stub
        assert full.get("CL9_TMUX", "").startswith("cl9-test-") and full.get("CL9_HC") == str(FAKE_HC), "unsafe sandbox env"
        assert full.get("CL9_LAUNCHCTL") == str(FAKE_LAUNCHCTL) and full.get("CL9_LAUNCH_AGENTS") == str(self.launch_agents), "unsafe sandbox env"
        assert full.get("CL9_SSH") == str(FAKE_SSH), "unsafe sandbox env"
        r = subprocess.run([str(a) for a in argv], cwd=cwd, env=full, input=input,
                           capture_output=True, text=True, check=False, timeout=300)
        if check and r.returncode != 0:
            raise AssertionError(f"{argv} exited {r.returncode}\n{r.stdout}\n{r.stderr}")
        return r

    def cl9(self, *args, **kw):
        return self.run([DEV_CL9, *args], **kw)

    def git(self, path: Path, *args, **kw):
        ident = ["-c", "user.name=cl9 test", "-c", "user.email=test@cl9.invalid"]  # per command; git config untouched
        return self.run(["git", "-C", path, *ident, *args], **kw)

    def project(self, name: str, type: str = "development", parent: str = "", upstream: bool = False,
                envrc: bool = False, tasks_provider: str = "none", env: dict | None = None) -> Path:
        """A git repo with an initial commit, an optional bare `origin` and `.envrc` (never allowed),
        initialised with the real `cl9 init` and committed, so it starts out clean."""
        path = self.projects / name
        path.mkdir()
        self.git(path, "init", "-q", "-b", "main")
        self.git(path, "commit", "-q", "--allow-empty", "-m", "initial commit")
        if envrc:
            (path / ".envrc").write_text("export CL9_E2E=1\n")
        args = ["init", path, "-t", type, "--tasks", tasks_provider]
        self.cl9(*args, *(["--parent", parent] if parent else []), env=env)
        self.git(path, "add", "-A")
        self.git(path, "commit", "-q", "-m", "cl9 init")
        if upstream:
            bare = self.root / "upstream" / f"{name}.git"
            bare.parent.mkdir(exist_ok=True)
            self.run(["git", "init", "-q", "--bare", "-b", "main", bare])
            self.git(path, "remote", "add", "origin", bare)
            self.git(path, "push", "-q", "-u", "origin", "main")
        return path


PAGE = "---\ntype: {type}\nid: {id}\ntitle: {title}\nupdated: '2026-12-01'\nsources: []\n---\n# {title}\n\n{body}\n"
ISSUES = ["Write the onboarding guide", "Fix the flaky import", "Decide on the release date"]


def playground(sandbox: Sandbox) -> Path:
    """A realistic project: valid wiki pages and one invalid, loose files, beads issues (the sandbox's bd)."""
    p = sandbox.project("playground", type="project", upstream=True, tasks_provider="beads")
    wiki = p / "wiki"
    for rel, kind, title in (("architecture.md", "topic", "Architecture"), ("glossary.md", "topic", "Glossary"),
                             ("people.d/alice/alice.md", "entity", "Alice")):
        f = wiki / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(PAGE.format(type=kind, id=f.stem, title=title, body="Some prose."))
    (wiki / "ideas.md").write_text("# Ideas\n\nNo header here.\n")  # the invalid page
    (p / "notes.txt").write_text("loose notes\n")
    (p / "data").mkdir()
    (p / "data/sample.csv").write_text("a,b\n1,2\n")
    for title in ISSUES:
        sandbox.run([sandbox.bd, "create", title, "-p", "2", "--json"], cwd=p)
    sandbox.git(p, "add", "-A")
    sandbox.git(p, "commit", "-q", "-m", "playground content")
    sandbox.git(p, "push", "-q")
    return p


OLD_MANIFEST = """# cl9 project manifest
standard = 1
name = "old"
type = "research"
parent = ""

[master]
harness = "claude"
session = ""
resume = []
sandbox = ""

[screen]
manager = "herdr"
space = ""

[tools]
cli = []

[tasks]
provider = "none"
"""
OLD_BRIEF = """# old: day-one brief

Our own words about this project: we study old things.

## Purpose
Keep the lab notes.

## How to work here
Notes live in wiki/.

## Rules
Never delete a note.

<!-- BEGIN CL9 v:2.0.0a1 hash:abc123 -->
## cl9 project
Reports to: the owner
<!-- END CL9 -->
"""


def old_project(sandbox: Sandbox) -> Path:
    """A project from the pilot: standard-1 manifest (no uuid/id), legacy fenced section, own brief,
    existing wiki, not in the index. Written directly, not by `cl9 init`."""
    p = sandbox.projects / "old"
    (p / ".cl9").mkdir(parents=True)
    sandbox.git(p, "init", "-q", "-b", "main")
    (p / ".cl9/project.toml").write_text(OLD_MANIFEST)
    (p / ".gitignore").write_text(".cl9/\n")
    (p / "AGENTS.md").write_text(OLD_BRIEF)
    (p / "CLAUDE.md").symlink_to("AGENTS.md")
    shutil.copytree(Path(__file__).parents[2] / "src/cl9/templates/wiki", p / "wiki")
    (p / "wiki/index.md").write_text(PAGE.format(type="index", id="index", title="old", body="Lab notes."))
    (p / "wiki/finds.md").write_text(PAGE.format(type="topic", id="finds", title="Finds", body="A bone."))
    sandbox.git(p, "add", "-A")
    sandbox.git(p, "commit", "-q", "-m", "pilot state")
    bare = sandbox.root / "upstream" / "old.git"
    bare.parent.mkdir(exist_ok=True)
    sandbox.run(["git", "init", "-q", "--bare", "-b", "main", bare])
    sandbox.git(p, "remote", "add", "origin", bare)
    sandbox.git(p, "push", "-q", "-u", "origin", "main")
    return p


@pytest.fixture
def sandbox(tmp_path):
    sb = Sandbox(tmp_path)
    yield sb
    if (sb.ssh / "violations").exists():
        pytest.fail(f"ssh was called wrongly:\n{(sb.ssh / 'violations').read_text()}")
    if shutil.which("tmux"):  # whatever `cl9 start` left on the private server
        subprocess.run(["tmux", "-L", sb.env["CL9_TMUX"], "kill-server"], capture_output=True, check=False)


@pytest.fixture
def tmux(sandbox):
    if not shutil.which("tmux"):
        pytest.skip("tmux not installed")
    from tmux import Tmux
    t = Tmux(sandbox.env)
    yield t
    t.kill()
