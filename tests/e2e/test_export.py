"""`cl9 export` and `cl9 import` (ADR 0031 §3, §4) with the fake claude and a stand-in for restic: a project leaves one folder or
machine with its conversation and opens in another."""

import json
import re
import tomllib
from pathlib import Path

import pytest
from conftest import HERE
from machines import Machine

pytestmark = pytest.mark.slow

SESSION = "11111111-2222-3333-4444-555555555555"


@pytest.fixture(autouse=True)
def standin(sandbox):
    for name in [n for n in sandbox.env if n.startswith(("RESTIC_", "AWS_", "SNAPSHOT_"))]:
        del sandbox.env[name]  # not the operator's
    sandbox.env.update(CL9_RESTIC=str(HERE / "bin" / "fake-restic"), FAKE_RESTIC_DIR=str(sandbox.root / "restic"),
                       RESTIC_PASSWORD="the-operators")


def store(sandbox):
    return str(sandbox.root / "store")


def encoded(sandbox, folder):
    return Path(sandbox.env["CLAUDE_CONFIG_DIR"]) / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(folder))


def uuid_of(path):
    return tomllib.loads((path / "cl9.toml").read_text())["uuid"]


def project(sandbox, name="penny", conversation=True, **kw):
    """One on tmux, with a conversation and its notes."""
    p = sandbox.project(name, **kw)
    manifest = p / "cl9.toml"
    manifest.write_text(manifest.read_text().replace('manager = "herdr"', 'manager = "tmux"'))
    (p / "work.txt").write_text("not committed\n")
    if conversation:
        (p / ".cl9/state.json").write_text(json.dumps({"agent": {"session": SESSION}}, indent=2) + "\n")
        home = encoded(sandbox, p)
        (home / SESSION / "subagents").mkdir(parents=True)
        (home / "memory").mkdir()
        (home / f"{SESSION}.jsonl").write_text('{"said":"remember me"}\n')
        (home / SESSION / "subagents/one.jsonl").write_text("{}\n")
        (home / "memory/MEMORY.md").write_text("noted\n")
        history = Path(sandbox.env["CLAUDE_CONFIG_DIR"]) / "file-history" / SESSION
        history.mkdir(parents=True)
        (history / "checkpoint").write_text("c\n")
    return p


def entries(sandbox, home=None):
    index = tomllib.loads(((home or sandbox.cl9_home) / "index.toml").read_text())
    return [(e.get("path") or e.get("location"), e["found"]) for e in [*index.get("project", []), *index.get("remote", [])]]


def export(sandbox, p, *args, **kw):
    return sandbox.cl9("export", "--to", store(sandbox), "--yes", *args, cwd=p, **kw)


def running(sandbox, p):
    pid = dict(ln.split("=", 1) for ln in (p / ".cl9/master.pid").read_text().splitlines())["pid"]
    return sandbox.run(["ps", "-ww", "-o", "args=", "-p", pid]).stdout


def test_a_conversation_moves_to_another_folder_and_is_resumed(sandbox, tmux):
    p = project(sandbox)
    ident = uuid_of(p)
    sandbox.cl9("agent", "start", cwd=p)
    r = export(sandbox, p, "--delete")
    address = f"{store(sandbox)}/{ident}"
    assert "agent stopped" in r.stdout and f"cl9 import {address}" in r.stdout and not p.exists(), r.stdout
    assert entries(sandbox) == [(str(p), False)]
    there = sandbox.root / "elsewhere" / "penny2"
    r = sandbox.cl9("import", address, "--to", there, cwd=sandbox.root)
    assert "imported to" in r.stdout and "resumes the conversation" in r.stdout and "started" not in r.stdout, r.stdout + r.stderr
    assert (there / "work.txt").read_text() == "not committed\n"
    home = encoded(sandbox, there)
    assert (home / f"{SESSION}.jsonl").read_text() == '{"said":"remember me"}\n' and (home / "memory/MEMORY.md").read_text() == "noted\n"
    assert (home / SESSION / "subagents/one.jsonl").is_file()
    assert (Path(sandbox.env["CLAUDE_CONFIG_DIR"]) / "file-history" / SESSION / "checkpoint").is_file()
    assert not (there / ".cl9/restored/conversation").exists() and not (there / ".cl9/exported.json").exists()
    assert str(there / ".cl9/hooks/status.sh") in (there / ".claude/settings.local.json").read_text()
    assert entries(sandbox) == [(str(there), True)]
    assert not list(there.parent.glob(".*cl9-importing*"))
    sandbox.cl9("agent", "start", cwd=there)
    assert f"--resume {SESSION}" in running(sandbox, there)
    sandbox.cl9("agent", "stop", cwd=there)
    r = sandbox.cl9("import", address, "--to", there, check=False)  # as after an import that stopped halfway
    assert r.returncode == 1 and f"run `cl9 import {there}` to finish" in r.stderr, r.stderr


def test_the_folder_left_behind(sandbox, tmux):
    p = project(sandbox)
    r = export(sandbox, p)
    assert "exported to" in r.stdout and "agent stopped" not in r.stdout
    mark = json.loads((p / ".cl9/exported.json").read_text())
    assert mark["to"] == f"{store(sandbox)}/{uuid_of(p)}" and mark["snapshot"]
    for words in (("agent", "start"), ("snapshot", "create"), ("export", "--to", store(sandbox), "--yes")):
        r = sandbox.cl9(*words, cwd=p, check=False)
        assert r.returncode == 1 and "was exported to" in r.stderr, (words, r.stderr)
    assert "was exported to" in sandbox.cl9("doctor", cwd=p, check=False).stdout
    assert "penny" not in sandbox.cl9("list").stdout and "penny" in sandbox.cl9("list", "--all").stdout
    sandbox.cl9("registry", "refresh")
    assert entries(sandbox) == [(str(p), False)]
    r = sandbox.cl9("import", ".", cwd=p, check=False)  # it may be running elsewhere: a yes first
    assert r.returncode == 1 and "needs your yes" in r.stderr and (p / ".cl9/exported.json").exists()
    sandbox.cl9("import", ".", "--yes", cwd=p)
    assert entries(sandbox) == [(str(p), True)] and not (p / ".cl9/exported.json").exists()
    sandbox.cl9("agent", "start", cwd=p)
    assert f"--resume {SESSION}" in running(sandbox, p)


def test_what_stops_an_export(sandbox, tmux):
    p = project(sandbox)

    def refused(says, *args, to=None, env=None):
        r = sandbox.cl9("export", "--to", to or store(sandbox), *args, cwd=p, check=False, env=env)
        assert r.returncode == 1 and says in r.stderr, (says, r.stdout, r.stderr)
        assert not (p / ".cl9/exported.json").exists() and entries(sandbox) == [(str(p), True)]

    refused("first snapshot needs your yes")
    refused("needs your yes", "--delete", to=store(sandbox))
    refused("inside the project", "--yes", to=str(p / "backups"))
    refused("not by its agent", "--yes", env={"CLAUDE_CODE_SESSION_ID": SESSION})
    r = sandbox.cl9("export", cwd=p, check=False)
    assert r.returncode == 1 and "say where to" in r.stderr
    (p / "node_modules").mkdir()
    (p / "node_modules/x").write_text("x")
    refused("cache folders", "--yes")
    sandbox.cl9("agent", "start", cwd=p, env={"FAKE_CLAUDE_BLOCK": "1"})
    sandbox.cl9("send", "hi", cwd=p)
    wait_for_state(p, "blocked")
    refused("the agent is blocked", "--yes")
    r = export(sandbox, p, "--force")
    assert "agent stopped" in r.stdout and "exported to" in r.stdout and "warning: cache folders" in r.stderr


def wait_for_state(p, state):
    from test_start import wait_for

    wait_for(lambda: f"state={state}" in (p / ".cl9/master.pid").read_text())


def test_a_failed_snapshot_marks_nothing(sandbox):
    p = project(sandbox)
    (sandbox.root / "restic").mkdir()
    (sandbox.root / "restic/exit-backup").write_text("1")
    r = export(sandbox, p, "--delete", check=False)
    assert r.returncode == 1 and p.exists() and not (p / ".cl9/exported.json").exists() and entries(sandbox) == [(str(p), True)]


def test_where_an_import_goes_and_what_refuses_it(sandbox, tmux):
    p = project(sandbox)
    address = f"{store(sandbox)}/{uuid_of(p)}"
    there = sandbox.root / "there"

    def refused(says, *args, env=None):
        r = sandbox.cl9("import", address, *args, cwd=sandbox.root, check=False, env=env)
        assert r.returncode == 1 and says in r.stderr, (says, r.stdout, r.stderr)
        assert not there.exists() and not list(sandbox.root.glob(".cl9-importing*"))

    sandbox.cl9("snapshot", "create", "--yes", cwd=p, check=False)
    export(sandbox, p)
    sandbox.cl9("import", ".", "--yes", cwd=p)
    refused("is active at", "--to", there)  # one instance
    export(sandbox, p)
    refused("say where to")  # no node.toml
    refused("older than", "--to", there, env={"FAKE_CLAUDE_VERSION": "2.1.9"})
    refused("nested cl9 projects", "--to", p / "inside")
    (sandbox.root / "full").mkdir()
    (sandbox.root / "full/x").write_text("x")
    refused("not an empty folder", "--to", sandbox.root / "full")
    assert entries(sandbox) == [(str(p), False)]
    r = sandbox.cl9("import", "nonsense", check=False)
    assert r.returncode == 1 and "STORE/UUID" in r.stderr
    (sandbox.cl9_home / "node.toml").write_text(f'[projects]\nroot = "{sandbox.root / "root"}"\n')
    r = sandbox.cl9("import", address, cwd=sandbox.root)
    assert (sandbox.root / "root/penny/work.txt").is_file() and "next: `cl9 agent start`" in r.stdout, r.stdout + r.stderr


def test_without_a_conversation_a_new_one_begins(sandbox):
    p = project(sandbox)
    (encoded(sandbox, p) / f"{SESSION}.jsonl").unlink()
    r = export(sandbox, p)
    assert "the conversation is not in it" in r.stderr
    there = sandbox.root / "there"
    r = sandbox.cl9("import", f"{store(sandbox)}/{uuid_of(p)}", "--to", there)
    assert "did not come along" in r.stderr and "resumes" not in r.stdout
    assert json.loads((there / ".cl9/state.json").read_text())["agent"]["session"] == ""


def test_a_snapshot_that_is_no_export_needs_force(sandbox):
    p = project(sandbox)
    address = f"{store(sandbox)}/{uuid_of(p)}"
    there = sandbox.root / "there"
    with (p / "cl9.toml").open("a") as f:
        f.write(f'\n[snapshot]\nprovider = "restic"\nlocation = "{store(sandbox)}"\n')
    sandbox.cl9("snapshot", "create", "--yes", cwd=p)
    sandbox.cl9("registry", "forget", uuid_of(p))  # as on a machine that does not know where it is
    r = sandbox.cl9("import", address, "--to", there, "--yes", check=False)
    assert r.returncode == 1 and "may still be active elsewhere" in r.stderr and not there.exists(), r.stderr
    r = sandbox.cl9("import", address, "--to", there, "--force")
    assert "warning:" in r.stderr and (there / "work.txt").is_file(), r.stderr


def test_an_exported_folder_that_is_behind_needs_force(sandbox):
    p = project(sandbox)
    address = f"{store(sandbox)}/{uuid_of(p)}"
    export(sandbox, p)
    there = sandbox.root / "there"
    sandbox.cl9("import", address, "--to", there)
    export(sandbox, there)
    r = sandbox.cl9("import", ".", "--yes", cwd=p, check=False)  # the yes does not answer this
    assert r.returncode == 1 and "newer snapshot" in r.stderr and (p / ".cl9/exported.json").exists(), r.stderr
    r = sandbox.cl9("import", ".", "--force", cwd=p, check=False)  # nor does force answer the question
    assert r.returncode == 1 and "needs your yes" in r.stderr and (p / ".cl9/exported.json").exists(), r.stderr
    sandbox.cl9("import", ".", "--force", "--yes", cwd=p)
    assert not (p / ".cl9/exported.json").exists()


def test_an_exported_folder_whose_store_is_not_there_needs_force(sandbox):
    p = project(sandbox)
    export(sandbox, p)
    (sandbox.root / "restic").rename(sandbox.root / "away")
    r = sandbox.cl9("import", ".", "--yes", cwd=p, check=False)
    assert r.returncode == 1 and "is not in" in r.stderr and (p / ".cl9/exported.json").exists(), r.stderr
    (sandbox.root / "restic").mkdir(exist_ok=True)
    (sandbox.root / "restic/exit-snapshots").write_text("1")
    r = sandbox.cl9("import", ".", "--yes", cwd=p, check=False)
    assert r.returncode == 1 and "cannot tell" in r.stderr, r.stderr
    sandbox.cl9("import", ".", "--yes", "--force", cwd=p)
    assert not (p / ".cl9/exported.json").exists()


def test_an_export_is_imported_once(sandbox):
    p = project(sandbox)
    address = f"{store(sandbox)}/{uuid_of(p)}"
    export(sandbox, p)
    sandbox.cl9("import", address, "--to", sandbox.root / "there")
    sandbox.cl9("registry", "forget", uuid_of(p))  # as on another machine
    r = sandbox.cl9("import", address, "--to", sandbox.root / "twice", check=False)
    assert r.returncode == 1 and "imported already" in r.stderr and not (sandbox.root / "twice").exists(), r.stderr
    r = sandbox.cl9("import", ".", "--yes", cwd=p, check=False)
    assert r.returncode == 1 and "imported already" in r.stderr and (p / ".cl9/exported.json").exists(), r.stderr


def test_an_export_opened_again_in_its_folder_is_not_imported(sandbox):
    p = project(sandbox)
    address = f"{store(sandbox)}/{uuid_of(p)}"
    export(sandbox, p)
    sandbox.cl9("import", ".", "--yes", cwd=p)
    sandbox.cl9("registry", "forget", uuid_of(p))
    r = sandbox.cl9("import", address, "--to", sandbox.root / "there", check=False)
    assert r.returncode == 1 and "may still be active elsewhere" in r.stderr and not (sandbox.root / "there").exists(), r.stderr


def test_an_export_that_cannot_be_claimed_is_not_imported(sandbox):
    p = project(sandbox)
    address = f"{store(sandbox)}/{uuid_of(p)}"
    export(sandbox, p)
    (sandbox.root / "restic/exit-tag").write_text("1")  # such as a store one may only read
    there = sandbox.root / "there"
    for args, cwd in ((("import", address, "--to", there, "--force"), sandbox.root), (("import", ".", "--yes", "--force"), p)):
        r = sandbox.cl9(*args, cwd=cwd, check=False)
        assert r.returncode == 1 and "needs write access to the store" in r.stderr, r.stderr
        assert not there.exists() and not list(sandbox.root.glob(".cl9-importing*"))
        assert (p / ".cl9/exported.json").exists() and entries(sandbox) == [(str(p), False)]
    (sandbox.root / "restic/exit-tag").unlink()
    sandbox.cl9("import", address, "--to", there)


def test_delete_says_what_is_lost(sandbox):
    p = project(sandbox)
    (p / ".resticignore").write_text("*.log\nnode_modules/*\n")
    for name in ("sub/a.log", "sub/kept", "node_modules/x/y", ".cl9/local/scratch", "c/CACHEDIR.TAG", "c/data"):
        (p / name).parent.mkdir(parents=True, exist_ok=True)
        (p / name).write_text("x")
    (p / "c/CACHEDIR.TAG").write_text("Signature: 8a477f597d28d172789f06886806bc55\n")
    r = export(sandbox, p, "--delete")
    lost = [ln.strip() for ln in r.stdout.split("lost with it:\n")[1].splitlines() if ln.startswith("  ")]
    assert {".cl9/local/", "c/data", "node_modules/", "sub/a.log"} <= set(lost) and "work.txt" not in lost, r.stdout
    assert not p.exists()


def test_a_node_that_differs_asks_before_the_start(sandbox, tmux):
    p = project(sandbox)
    with (p / "cl9.toml").open("a") as f:
        f.write('\n[isolation]\nprovider = "none"\n')
    export(sandbox, p)
    (sandbox.cl9_home / "node.toml").write_text('[isolation]\ndefault = "nono"\n')
    there = sandbox.root / "there"
    sandbox.cl9("import", f"{store(sandbox)}/{uuid_of(p)}", "--to", there, "--yes")  # --yes agrees to no start
    r = sandbox.cl9("agent", "start", cwd=there, check=False)
    assert r.returncode == 1 and "Start it so?" in r.stderr, r.stderr
    sandbox.cl9("agent", "start", "--yes", cwd=there)


def test_a_clone_is_registered_where_it_is(sandbox):
    p = sandbox.project("p", upstream=True)
    clone = sandbox.root / "clone"
    sandbox.run(["git", "clone", "-q", sandbox.root / "upstream/p.git", clone])
    r = sandbox.cl9("doctor", cwd=clone, check=False)
    assert "`cl9 import .`" in r.stdout
    r = sandbox.cl9("import", clone, check=False)  # the original is there
    assert r.returncode == 1 and "also at" in r.stderr and entries(sandbox) == [(str(p), True)]
    p.rename(sandbox.root / "gone")
    sandbox.cl9("import", ".", cwd=clone)
    assert entries(sandbox) == [(str(clone), True)]
    assert "registered already" in sandbox.cl9("import", ".", cwd=clone).stdout


def test_export_there_and_import_on_another_machine(sandbox):
    server = Machine(sandbox, "server")
    venus = server.project("venus")
    ident = uuid_of(venus)
    sandbox.cl9("registry", "import", "ssh://server", "--yes")
    sandbox.cl9("-p", "venus", "export", "--to", store(sandbox), "--yes")
    assert entries(sandbox) == [(f"ssh://server{venus}", False)] and entries(sandbox, server.cl9_home) == [(str(venus), False)]
    address = f"{store(sandbox)}/{ident}"
    here = sandbox.root / "here"
    sandbox.cl9("import", address, "--to", here)
    assert entries(sandbox) == [(str(here), True)]
    r = sandbox.cl9("import", address, "ssh://server", "--to", sandbox.root / "back", check=False)
    assert r.returncode == 1 and "is active at" in r.stderr
    export(sandbox, here, "--delete")
    back = sandbox.root / "back"
    r = sandbox.cl9("import", address, "ssh://server", "--to", back, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (back / "cl9.toml").is_file() and (f"ssh://server{back}", True) in entries(sandbox)
    assert (str(back), True) in entries(sandbox, server.cl9_home)
