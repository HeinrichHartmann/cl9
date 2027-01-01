"""`cl9 import` where the project is to have a user of its own, without root: the same stand-ins as test_isolation."""

import hashlib
import json
import os
import pwd
import re
from pathlib import Path

import pytest
from click.testing import CliRunner

from cl9 import index, privileges
from cl9.cli import main
from cl9.manifest import Manifest
from cl9.project import Project
from cl9.providers import account, process, unix_user

UUID = "11111111-1111-1111-1111-111111111111"
RESTIC = Path(__file__).parents[1] / "e2e/bin/fake-restic"


@pytest.fixture
def node(monkeypatch, tmp_path):
    """A Linux node whose default is a user for each project; root's commands as far as cl9 can see them."""
    for name in [n for n in os.environ if n.startswith(("RESTIC_", "AWS_", "SNAPSHOT_"))]:
        monkeypatch.delenv(name)
    env = {"CL9_HOME": str(tmp_path / "cl9"), "CL9_RESTIC": str(RESTIC), "FAKE_RESTIC_DIR": str(tmp_path / "restic"),
           "RESTIC_PASSWORD": "p", "CL9_CLAUDE": str(RESTIC.with_name("fake-claude")), "CLAUDE_CONFIG_DIR": str(tmp_path / "claude")}
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    (tmp_path / "cl9").mkdir()
    (tmp_path / "cl9/node.toml").write_text('[isolation]\ndefault = "unix-user"\n')
    (tmp_path / "operator").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "operator"))  # the project is unpacked there, on its way to its user's home
    monkeypatch.setattr(unix_user.sys, "platform", "linux")
    monkeypatch.setattr(unix_user, "HOMES", tmp_path / "home")
    monkeypatch.setattr(unix_user.shutil, "which", lambda *a, **k: "/bin/x")
    monkeypatch.setattr(unix_user, "capture", lambda *a, **k: process.subprocess.CompletedProcess(a, 1, "", ""))
    accounts, owners, ran = {}, {}, []

    def as_root(c, input=None):
        ran.append(c)
        if c[0] == "useradd":
            home = tmp_path / "home" / c[-1]
            home.mkdir(parents=True)
            accounts[c[-1]] = pwd.struct_passwd((c[-1], "x", 4242, 4242, f"cl9 {UUID}", str(home), "/bin/bash"))
        elif c[0] == "mv":
            Path(c[-2]).rename(c[-1])
        elif c[0] == "chown":
            owners[Path(c[-1])] = accounts[c[-2].split(":")[0]]
        return 0

    monkeypatch.setattr(unix_user, "as_root", as_root)
    monkeypatch.setattr(account, "named", accounts.get)
    monkeypatch.setattr(account, "marked", lambda m: next((w for w in accounts.values() if account.full_name(w) == m), None))
    monkeypatch.setattr(account, "owner", owners.get)
    monkeypatch.setattr(account, "other", lambda f: "")  # programs run as we do
    monkeypatch.setattr(unix_user.UnixUser, "_missing", lambda self: [])
    monkeypatch.setattr(Project, "fix", lambda self, register=False: None)
    return ran


def snapshot_of_penny(tmp_path):
    """What the fake restic keeps after a snapshot: the folder, with the conversation."""
    folder = tmp_path / "old"
    conversation = folder / ".cl9/restored"
    (conversation / "conversation").mkdir(parents=True)
    Manifest(name="penny", type="research", uuid=UUID, tasks_provider="none", snapshot="restic").save(folder)
    (folder / ".cl9/state.json").write_text(json.dumps({"agent": {"session": "S1"}}))
    (conversation / "conversation/S1.jsonl").write_text("said\n")
    (conversation / "harness.json").write_text(json.dumps({"name": "claude", "version": "2.0.0", "session": "S1", "missing": ""}))
    location = str(tmp_path / "store")
    repo = tmp_path / "restic" / hashlib.sha256(f"{location}/{UUID}".encode()).hexdigest()[:16]
    repo.mkdir(parents=True)
    (repo / "password").write_text("p")
    (repo / "snapshots.json").write_text(json.dumps([{"id": "a" * 64, "time": "2026-01-01T00:00:00+01:00", "tags": ["exported"]}]))
    folder.rename(repo / ("a" * 64))
    return f"{location}/{UUID}"


def test_the_commands_as_root_are_shown_and_declined(node, tmp_path, monkeypatch):
    monkeypatch.setattr(privileges, "is_root", lambda: False)
    address = snapshot_of_penny(tmp_path)
    r = CliRunner().invoke(main, ["import", address, "--yes"])  # --yes is no answer to this
    assert r.exit_code == 1 and "useradd" in r.output and "confirm on a terminal" in r.output and "nothing imported" in r.output, r.output
    assert not node and not list((tmp_path / "operator").iterdir()) and not index.load().projects
    kept = next((tmp_path / "restic").glob("*/snapshots.json"))
    assert json.loads(kept.read_text())[0]["tags"] == ["exported"]  # nothing was imported: the export waits still


def test_the_user_is_made_and_the_conversation_is_in_its_home(node, tmp_path, monkeypatch):
    monkeypatch.setattr(privileges, "is_root", lambda: True)
    address = snapshot_of_penny(tmp_path)
    r = CliRunner().invoke(main, ["import", address])
    path = tmp_path / "home/cl9-penny/penny"
    assert "imported to" in r.output and path.is_dir(), r.output
    assert [c[0] for c in node if c[0] in ("useradd", "mv")] == ["useradd", "mv"]
    encoded = re.sub(r"[^A-Za-z0-9]", "-", str(path))
    assert (tmp_path / "home/cl9-penny/.claude/projects" / encoded / "S1.jsonl").read_text() == "said\n"
    assert [(e.path, e.found) for e in index.load().projects] == [(str(path.resolve()), True)]
    assert "[isolation]" not in (path / "cl9.toml").read_text()  # the node's default, not the project's own
