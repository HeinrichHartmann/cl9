import json
import os
import re
import shutil
import subprocess
import types

import click
import pytest
from click.testing import CliRunner

from cl9 import broadcast, env, index, projects, section
from cl9.cli import main
from cl9.manifest import STANDARD, AgentSpec, Manifest, find_root
from cl9.parts import PartError, ScreenError
from cl9.project import Project
from cl9.providers import beads, claude, direnv, herdr, process, terminals, tmux
from cl9.state import State


def sev(root, part):
    return {d.severity for d in Project.load(root).diff(part)}


def texts(root, *parts):
    return "\n".join(d.text for d in Project.load(root).diff(*parts))


def init(root, *args, **kw):
    """`cl9 init` in this process, by its options. The manifest and what it printed."""
    kw = {"name": "demo", "type": "research", **kw}
    r = CliRunner().invoke(main, ["init", str(root), *args, *(x for k, v in kw.items() for x in (f"--{k.replace('_', '-')}", v))])
    assert r.exit_code == 0, r.output
    return Manifest.load(root), r.output


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "cl9home"))
    monkeypatch.setenv("CL9_SKILL_HOME", str(tmp_path / "skills"))
    monkeypatch.setenv("CL9_TMUX", "cl9-unit-never-started")  # no unit test may reach the default tmux or a real hc
    monkeypatch.setenv("CL9_TMUX_CONF", "/dev/null")
    monkeypatch.setenv("CL9_HC", "/nonexistent/hc")
    monkeypatch.setenv("CL9_GH", "/nonexistent/gh")
    monkeypatch.setenv("CL9_TD", "/nonexistent/td")
    monkeypatch.setenv("CL9_LINEAR", "/nonexistent/linear")
    monkeypatch.setenv("CL9_LAUNCHCTL", "/nonexistent/launchctl")
    monkeypatch.setenv("CL9_LAUNCH_AGENTS", str(tmp_path / "launch-agents"))
    monkeypatch.setattr(beads, "init", lambda root, call: (root / ".beads").mkdir())
    monkeypatch.setattr(beads, "available", lambda environment: True)


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / "demo"
    d.mkdir()
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    return d


def test_init_creates_standard(repo):
    init(repo)
    assert all((repo / f).exists() for f in ("cl9.toml", ".cl9/AGENTS.md", "AGENTS.md", "CLAUDE.md", "wiki/index.md",
                                             "wiki/schemas/page.schema.json", ".beads"))
    assert os.readlink(repo / "CLAUDE.md") == "AGENTS.md"
    assert ".cl9/" in (repo / ".gitignore").read_text().splitlines()
    m = Manifest.load(repo)
    assert (m.name, m.type, m.standard) == ("demo", "research", STANDARD)
    brief = (repo / "AGENTS.md").read_text()
    assert brief.count(".cl9/AGENTS.md") == 1 and "Reports to" not in brief
    assert "Reports to" in (repo / ".cl9/AGENTS.md").read_text()
    assert ".cl9/AGENTS.md" not in texts(repo)
    assert "error" not in sev(repo, "storage")


def test_init_keeps_existing_and_refuses_twice(repo):
    (repo / "AGENTS.md").write_text("mine\n")
    (repo / ".gitignore").write_text("x")
    (repo / "wiki").mkdir()
    (repo / "wiki/index.md").write_text("my index\n")
    (repo / ".beads").mkdir()
    (repo / ".beads/config.yaml").write_text("keep\n")
    init(repo)
    text = (repo / "AGENTS.md").read_text()
    assert text.startswith("mine\n") and section.has_pointer(text) and text.count("\n") == 3
    assert (repo / ".gitignore").read_text() == "x\n.cl9/\n.claude/settings.local.json\n"
    assert (repo / "wiki/index.md").read_text() == "my index\n"
    assert (repo / ".beads/config.yaml").read_text() == "keep\n" and len(list((repo / ".beads").iterdir())) == 1
    assert index.load().by_path(repo).uuid == Manifest.load(repo).uuid
    assert "\nid = " not in (repo / "cl9.toml").read_text()
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file() and ".git/" not in str(p)}
    r = CliRunner().invoke(main, ["init", str(repo), "-t", "research"])
    assert r.exit_code != 0 and "doctor --fix" in r.output
    assert before == {p: p.read_bytes() for p in repo.rglob("*") if p.is_file() and ".git/" not in str(p)}
    assert len(index.load().projects) == 1


def test_init_declares_the_agent(repo, isolated):
    init(repo, session="abc", agent_args="--model sonnet --dangerously-skip-permissions")
    text = (repo / "cl9.toml").read_text()
    assert 'provider = "claude"' in text and 'args = ["--model", "sonnet", "--dangerously-skip-permissions"]' in text and "[master]" not in text
    assert Project.load(repo).agent.command()[1:] == ["--resume", "abc", "--model", "sonnet", "--dangerously-skip-permissions"]


def test_an_agent_without_flags_asks_as_usual(repo):
    init(repo)
    assert Manifest.load(repo).agent == AgentSpec()


def test_an_unknown_agent_never_starts(tmp_path):
    m = Manifest(name="d", type="research", agent=AgentSpec("gone"))
    assert any("agent.provider" in p for p in m.problems())
    with pytest.raises(PartError, match="unknown agent provider 'gone'"):
        Project(tmp_path, m).agent.start()


V3 = """standard = 3
uuid = "u"
id = 1
name = "d"
type = "research"

[master]
harness = "claude"          # claude | opencode
session = "S"
resume = {resume}
{profile}sandbox = ""

[screen]
manager = "tmux"

[storage]
provider = "git"

{more}[labels]
team = "x"
"""


@pytest.mark.parametrize(("resume", "profile", "more", "provider", "args"), [
    ('["claude", "--resume", "S"]', "", "", "claude", []),
    ('["claude", "--resume", "S", "--model", "Sonnet"]', "", "", "claude", ["--model", "Sonnet"]),
    ('["claude", "--resume", "S", "--model", "Sonnet"]', 'profile = "claude-yolo"\n', "", "claude", ["--dangerously-skip-permissions"]),
    ("[]", 'profile = "opencode"\n', "", "opencode", []),
    ("[]", 'profile = "own"\n', '[profiles."own"]\n"harness" = "claude"\n"args" = ["--model", "Sonnet", "--x"]\n\n', "claude", ["--model", "Sonnet", "--x"])])
def test_migration_4_every_agent_starts_as_it_did(tmp_path, monkeypatch, resume, profile, more, provider, args):
    from cl9.migrations import m0004
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "h"))
    (tmp_path / ".cl9").mkdir()
    f = tmp_path / ".cl9/project.toml"
    f.write_text(V3.format(resume=resume, profile=profile, more=more))
    m0004.run(tmp_path)
    m = Manifest.load(tmp_path)
    assert (m.standard, m.agent, m.labels, m.screen_manager) == (4, AgentSpec(provider, args), {"team": "x"}, "tmux")
    assert State.load(tmp_path).session == "S" and "session" not in f.read_text() and "master" not in f.read_text() and "profiles" not in f.read_text() and not m.problems()


def test_migration_4_again_changes_nothing_but_the_number(tmp_path, monkeypatch):
    from cl9.migrations import m0004
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "h"))
    m = Manifest(name="d", type="research", agent=AgentSpec(args=["--x"]))
    (tmp_path / ".cl9").mkdir()
    m.save(tmp_path)
    State("S").save(tmp_path)
    (tmp_path / "cl9.toml").rename(tmp_path / ".cl9/project.toml")
    before = (tmp_path / ".cl9/project.toml").read_text()
    m0004.run(tmp_path)
    assert (tmp_path / ".cl9/project.toml").read_text() == before.replace("standard = 6", "standard = 4") and State.load(tmp_path).session == "S"


def test_migration_4_says_what_it_cannot_convert(tmp_path, monkeypatch):
    from cl9.migrations import m0004
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "h"))
    (tmp_path / ".cl9").mkdir()
    f = tmp_path / ".cl9/project.toml"
    f.write_text(before := V3.format(resume="[]", profile='profile = "gone"\n', more=""))
    with pytest.raises(RuntimeError, match="unknown harness profile 'gone'"):
        m0004.run(tmp_path)
    assert f.read_text() == before


def test_init_makes_an_existing_claude_md_the_brief(repo):
    (repo / "CLAUDE.md").write_text("old brief\n")
    init(repo)
    text = (repo / "AGENTS.md").read_text()
    assert text.startswith("old brief") and section.has_pointer(text) and os.readlink(repo / "CLAUDE.md") == "AGENTS.md"


def test_dry_run_writes_nothing(repo):
    r = CliRunner().invoke(main, ["init", str(repo), "-t", "research", "--dry-run"])
    assert r.exit_code == 0, r.output
    assert not (repo / ".cl9").exists() and not (repo / "AGENTS.md").exists()


def test_fix_moves_claude_md_no_file_backup(repo):
    init(repo)
    (repo / "CLAUDE.md").unlink()
    (repo / "AGENTS.md").unlink()
    (repo / "CLAUDE.md").write_text("old brief\n")
    Project.load(repo).fix()
    assert os.readlink(repo / "CLAUDE.md") == "AGENTS.md"
    assert (repo / "AGENTS.md").read_text().startswith("old brief")
    assert not (repo / ".cl9/local/backups").exists()  # only the manifest is ever backed up


def test_pointer_in_both_briefs(repo):
    (repo / "AGENTS.md").write_text("a\n")
    (repo / "CLAUDE.md").write_text("c\n")
    init(repo)
    for n in ("AGENTS.md", "CLAUDE.md"):
        assert section.has_pointer((repo / n).read_text())


def test_fix_removes_legacy_section_and_regenerates(repo):
    init(repo)
    p = repo / "AGENTS.md"
    legacy = "<!-- BEGIN CL9 v:2.0.0a1 hash:abc123 -->\n## cl9 project\nReports to: X\n<!-- END CL9 -->\n"
    p.write_text(p.read_text() + "\n" + legacy)
    (repo / ".cl9/AGENTS.md").write_text("stale\n")
    assert "old cl9 section" in texts(repo) and ".cl9/AGENTS.md outdated" in texts(repo)
    Project.load(repo).fix()
    assert "BEGIN CL9" not in p.read_text() and section.has_pointer(p.read_text())
    assert "Reports to" in (repo / ".cl9/AGENTS.md").read_text()
    assert "old cl9 section" not in texts(repo) and ".cl9/AGENTS.md" not in texts(repo)


def test_unignored_cl9_is_an_error(repo):
    init(repo)
    (repo / ".gitignore").write_text("")
    assert "error" in sev(repo, "storage")


def test_fix_works_without_git(tmp_path):
    d = tmp_path / "plain"
    d.mkdir()
    init(d, storage="none")
    Project.load(d).fix()
    assert not sev(d, "storage") and not (d / ".git").exists()


def make(tmp_path, name, **kw):
    d = tmp_path / "elsewhere" / name
    d.mkdir(parents=True)
    init(d, name=name, type="domain", **kw)
    return d


def commit_all(d):
    """Commit everything but .cl9/ (git init if needed)."""
    git = ["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "rm", "-r", "-q", "--cached", "--ignore-unmatch", ".cl9"], check=True)  # never committed
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)


def fix(d, *args):
    r = CliRunner().invoke(main, ["doctor", str(d), "--fix", *args])
    assert "failed" not in r.output, r.output
    return r


def import_(d):
    r = CliRunner().invoke(main, ["registry", "import", str(d), "--yes"])
    assert r.exit_code == 0, r.output


def test_children_come_from_the_index(tmp_path):
    boss = make(tmp_path, "boss")
    parent_files = {p: p.read_bytes() for p in boss.rglob("*") if p.is_file()}
    kid = make(tmp_path / "other", "kid", parent="boss")
    assert parent_files == {p: p.read_bytes() for p in boss.rglob("*") if p.is_file()}  # child's init: parent unchanged
    assert "outdated" in texts(boss)
    fix(boss)
    assert "**kid**" in (boss / ".cl9/AGENTS.md").read_text()
    assert "Reports to: **boss**" in (kid / ".cl9/AGENTS.md").read_text()
    fix(kid)
    assert State.load(kid).parent_uuid == Manifest.load(boss).uuid
    assert "outdated" not in texts(boss)


def test_unregistered_folder_is_invisible(tmp_path):
    boss = make(tmp_path, "boss")
    kid = make(tmp_path, "kid", parent="boss")
    idx = index.Index()  # kid's registration is lost
    idx.register(Manifest.load(boss).uuid, boss)
    idx.save()
    assert projects.children_of(Manifest.load(boss)) == []
    assert [e.uuid for e, _ in projects.registered()] == [Manifest.load(boss).uuid]
    assert "not registered" in texts(kid, "project")
    fix(kid)
    assert projects.children_of(Manifest.load(boss)) == []  # `doctor` registers nothing
    import_(kid)
    assert [c.name for c in projects.children_of(Manifest.load(boss))] == ["kid"]


def test_doctor_moved_copied_symlinked(tmp_path):
    a = make(tmp_path, "a")
    uuid = Manifest.load(a).uuid
    link = tmp_path / "link"
    link.symlink_to(a)
    fix(link)  # via a symlinked path: same project, nothing changes
    assert [(e.uuid, e.path) for e in index.load().projects] == [(uuid, str(a.resolve()))]
    copy = tmp_path / "copy"
    shutil.copytree(a, copy)
    assert "duplicate identity" in texts(copy)
    fix(copy)
    assert index.load().by_uuid(uuid).path == str(a.resolve()) and len(index.load().projects) == 1
    shutil.rmtree(copy)
    moved = tmp_path / "moved"
    a.rename(moved)
    assert "moved" in texts(moved) and "cl9 import ." in texts(moved)
    fix(moved)
    assert [e.path for e in index.load().projects] == [str(a.resolve())]
    import_(moved)
    e = index.load().by_uuid(uuid)
    assert e.path == str(moved.resolve()) and len(index.load().projects) == 1


def test_duplicate_and_ambiguous_names_and_renamed_parent(tmp_path):
    p1 = make(tmp_path / "x", "twin")
    p2 = make(tmp_path / "y", "twin")
    kid = make(tmp_path, "kid", parent="twin")
    assert "also used" in texts(p1) and "also used" in texts(p2)
    assert "ambiguous" in texts(kid)
    pe, n = projects.parent_entry(Manifest.load(kid), "", projects.registered())
    assert n == 2 and pe is None  # nobody is picked
    solo = make(tmp_path, "solo")
    kid2 = make(tmp_path, "kid2", parent="solo")
    fix(kid2)
    m = Manifest.load(solo)
    m.name = "renamed"
    m.save(solo)
    pe, _ = projects.parent_entry(Manifest.load(kid2), State.load(kid2).parent_uuid, projects.registered())
    assert pe.uuid == m.uuid


def test_wiki_header_validation(repo):
    init(repo)
    (repo / "wiki" / "x.md").write_text("no header\n")
    assert "warn" in sev(repo, "wiki")


def test_manifest_problems_and_standard(repo):
    init(repo)
    p = repo / "cl9.toml"
    good = p.read_text()
    p.write_text(good.replace('type = "research"', 'type = "nope"'))
    assert "error" in sev(repo, "project")
    p.write_text(good.replace(f"standard = {STANDARD}", "standard = 0"))
    assert "migrations pending" in texts(repo)


def test_find_root_walks_up(repo):
    init(repo)
    (repo / "a" / "b").mkdir(parents=True)
    assert find_root(repo / "a" / "b") == repo.resolve()


def test_cli_doctor_tells_then_fix_does(repo):
    init(repo)
    (repo / "CLAUDE.md").unlink()
    r = CliRunner().invoke(main, ["doctor", str(repo)])
    assert "CLAUDE.md missing" in r.output and not (repo / "CLAUDE.md").is_symlink()
    r = CliRunner().invoke(main, ["doctor", str(repo), "--fix"])
    assert (repo / "CLAUDE.md").is_symlink(), r.output


def test_fix_yes_on_dirty_tree_keeps_uncommitted_changes(repo):
    init(repo)
    (repo / "notes.md").write_text("committed\n")
    (repo / "AGENTS.md").write_text("committed brief\n")  # without the pointer line
    (repo / ".gitignore").write_text("build/\n")  # without .cl9/
    commit_all(repo)
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=False, capture_output=True, text=True).stdout
    (repo / "notes.md").write_text("my uncommitted edit\n")  # tracked file modified
    (repo / "AGENTS.md").write_text("WIP brief\n")
    (repo / ".gitignore").write_text("build/\nWIP/\n")
    (repo / "junk.txt").write_text("x")  # untracked
    (repo / ".cl9/AGENTS.md").write_text("stale\n")  # outdated: needs repair
    r = CliRunner().invoke(main, ["doctor", str(repo), "--fix"])
    assert r.exit_code == 0 and "failed" not in r.output, r.output
    assert "Reports to" in (repo / ".cl9/AGENTS.md").read_text()
    assert (repo / "notes.md").read_text() == "my uncommitted edit\n"
    assert (repo / "junk.txt").read_text() == "x"
    brief = (repo / "AGENTS.md").read_text()
    assert brief.startswith("WIP brief\n") and section.has_pointer(brief)  # edit kept, pointer added
    ignore = (repo / ".gitignore").read_text()
    assert ignore.startswith("build/\nWIP/\n") and ".cl9/" in ignore
    now = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=False, capture_output=True, text=True).stdout
    assert now == head  # nothing committed
    r = CliRunner().invoke(main, ["doctor", str(repo), "--fix"])
    assert r.output == CliRunner().invoke(main, ["doctor", str(repo)]).output  # nothing done, only what is left


def test_fix_yes_outside_git(tmp_path):
    d = tmp_path / "plain"
    d.mkdir()
    init(d)
    (d / "CLAUDE.md").unlink()
    r = CliRunner().invoke(main, ["doctor", str(d), "--fix"])
    assert r.exit_code == 0 and "failed" not in r.output, r.output
    assert (d / "CLAUDE.md").is_symlink()


def test_manifest_is_backed_up_before_rewrite(repo):
    init(repo)
    mf = repo / "cl9.toml"
    m = Manifest.load(repo)
    m.uuid = ""  # the repair rewrites the manifest
    m.save(repo)
    before = mf.read_text()
    Project.load(repo).fix()
    (bdir,) = [d for d in (repo / ".cl9/local/backups").iterdir() if 'uuid = ""' in (d / "cl9.toml").read_text()]
    assert (bdir / "cl9.toml").read_text() == before
    assert mf.read_text() != before


def test_skill_install_openspec_layout(tmp_path):
    from cl9 import __version__, skills
    skills.install(tmp_path)
    a = tmp_path / ".agents/skills/cl9"
    c = tmp_path / ".claude/skills/cl9"
    assert (a / "SKILL.md").is_file() and not a.is_symlink()
    assert c.is_symlink() and os.readlink(c) == "../../.agents/skills/cl9"
    assert skills.installed_version(a) == __version__
    assert skills.status(tmp_path)[0] == "ok"
    skills.install(tmp_path)
    assert skills.status(tmp_path)[0] == "ok"


def test_bd_init_skipped_when_index_has_staged_changes(repo):
    (repo / "x.txt").write_text("x")
    subprocess.run(["git", "-C", str(repo), "add", "x.txt"], check=True)
    assert "staged files" in CliRunner().invoke(main, ["init", str(repo), "-t", "research", "--dry-run"]).output
    init(repo)
    assert not (repo / ".beads").exists() and "bd init would commit them" in texts(repo, "tasks")


def test_bd_init_skipped_when_its_integration_files_are_dirty(repo):
    (repo / "AGENTS.md").write_text("committed\n")
    commit_all(repo)
    (repo / "AGENTS.md").write_text("committed\nWIP\n")  # unstaged
    assert "uncommitted changes (AGENTS.md)" in CliRunner().invoke(main, ["init", str(repo), "-t", "research", "--dry-run"]).output
    init(repo)
    assert not (repo / ".beads").exists() and "bd init would commit them" in texts(repo, "tasks")
    assert (repo / "AGENTS.md").read_text().startswith("committed\nWIP\n")
    assert subprocess.run(["git", "-C", str(repo), "diff", "--quiet", "--", "AGENTS.md"], check=False).returncode == 1  # still uncommitted


def test_bd_init_in_a_plain_folder_creates_no_repository(tmp_path):
    d = tmp_path / "plain"
    d.mkdir()
    assert "creates a git repo" not in init(d, storage="none")[1] and not (d / ".git").exists()


def test_env_defaults_and_overrides(monkeypatch, tmp_path):
    from cl9 import env
    for v in ("CL9_HOME", "CL9_SKILL_HOME", "CL9_CLAUDE"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert env.home() == tmp_path / ".cl9" and env.skill_home() == tmp_path
    assert env.claude_cmd(["claude", "--resume", "x"]) == ["claude", "--resume", "x"]
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "h"))
    monkeypatch.setenv("CL9_SKILL_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("CL9_CLAUDE", "/x/fake")
    assert env.home() == tmp_path / "h" and env.skill_home() == tmp_path / "s"
    assert env.claude_cmd(["claude", "--resume", "x"]) == ["/x/fake", "--resume", "x"]


def test_skill_install_follows_skill_home(tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_SKILL_HOME", str(tmp_path / "s"))
    r = CliRunner().invoke(main, ["skill", "install"])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "s/.agents/skills/cl9/SKILL.md").is_file()
    assert (tmp_path / "s/.claude/skills/cl9").is_symlink()
    assert not (tmp_path / "home/.agents").exists()


def test_index_is_a_set_of_uuids(tmp_path, monkeypatch):
    from cl9 import index
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "h"))
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    idx = index.load()
    assert idx.projects == [] and not idx.old
    for i, d in enumerate([real, tmp_path / "b", tmp_path / "c"]):
        idx.register(f"u{i}", d)
    idx.save()
    idx = index.load()
    assert [e.uuid for e in idx.projects] == ["u0", "u1", "u2"] and not idx.old
    assert idx.by_uuid("u1").path == str((tmp_path / "b").resolve())
    assert idx.by_path(link).uuid == "u0"  # via a symlinked spelling
    assert idx.by_uuid("nope") is None and idx.by_uuid("") is None
    text = index.file().read_text()
    assert "\nid = " not in text and "next_id" not in text and "removed" not in text


STANDARD1 = """# cl9 project manifest
standard = 1
name = "old"
type = "research"
parent = "boss"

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
provider = "beads"
"""


def test_migrations_from_standard_1(tmp_path):
    boss = make(tmp_path, "boss")
    old = tmp_path / "old"
    old.mkdir()
    (old / ".cl9").mkdir()
    (old / ".cl9/project.toml").write_text(STANDARD1)
    (old / "wiki").mkdir()
    (old / "wiki/x.md").write_text("mine\n")
    assert "migrations pending" in texts(old)
    assert (old / ".cl9/project.toml").read_text() == STANDARD1
    fix(old)
    m = Manifest.load(old)
    assert (m.standard, State.load(old).parent_uuid) == (6, Manifest.load(boss).uuid) and m.uuid
    assert index.load().by_uuid(m.uuid) is None
    text = (old / "cl9.toml").read_text()
    assert text.replace(f'uuid = "{m.uuid}"\n', "") \
        == STANDARD1.replace("standard = 1", "standard = 6").replace(
            '[master]\nharness = "claude"\nsession = ""\nresume = []\nsandbox = ""\n', '[agent]\nprovider = "claude"\nargs = []\n') + '\n[storage]\nprovider = "none"\n'
    assert not (old / ".cl9/project.toml").exists()
    assert (old / "wiki/x.md").read_text() == "mine\n"
    before = (old / "cl9.toml").read_text(), index.file().read_text()
    fix(old)  # second run: no migration, no second registration
    assert before == ((old / "cl9.toml").read_text(), index.file().read_text())
    r = CliRunner().invoke(main, ["init", str(old), "-t", "research"])
    assert r.exit_code != 0 and "doctor --fix" in r.output


def test_providers_none_round_trip(repo, monkeypatch):
    def boom(root):
        raise AssertionError("bd must not run")

    monkeypatch.setattr(beads, "init", boom)
    r = CliRunner().invoke(main, ["init", str(repo), "-t", "research", "--tasks", "none",
                                  "--screen-manager", "tmux"])
    assert r.exit_code == 0, r.output
    m = Manifest.load(repo)
    assert (m.tasks_provider, m.screen_manager) == ("none", "tmux")
    assert not (repo / ".beads").exists()
    assert not sev(repo, "tasks")
    assert '[tasks]\nprovider = "none"' in (repo / "cl9.toml").read_text()
    Project(repo, m).tasks.fix()  # bd does not run here either


def test_corrupt_index_is_a_clean_error(isolated):
    index.file().parent.mkdir(parents=True, exist_ok=True)
    index.file().write_text("registered = \n")
    with pytest.raises(index.IndexCorrupt):
        index.load()


def test_migration_keeps_existing_uuid_without_duplicate_keys(tmp_path, isolated):
    import tomllib

    from cl9.migrations import m0002
    (tmp_path / ".cl9").mkdir()
    (tmp_path / ".cl9/project.toml").write_text('name = "old"\ntype = "project"\nstandard = 1\nuuid = "keep-me"\nid = 99\n')
    m0002.run(tmp_path)
    data = tomllib.loads((tmp_path / ".cl9/project.toml").read_text())
    assert data["uuid"] == "keep-me" and data["standard"] == 2 and not index.file().exists()  # the repairs register


def test_resume_command_uses_cl9_claude(tmp_path, monkeypatch):
    State("abc").save(tmp_path)
    m = Manifest(name="p", type="project")
    monkeypatch.setenv("CL9_CLAUDE", "/x/fake-claude")
    assert Project(tmp_path, m).agent.command() == ["/x/fake-claude", "--resume", "abc"]


def test_init_runs_cl9_bd(repo, monkeypatch):
    monkeypatch.setenv("CL9_BD", "/x/fake-bd")
    assert beads.init_cmd()[0] == "/x/fake-bd"
    assert "run /x/fake-bd init" in init(repo)[1]


def set_labels(d, text):
    f = d / "cl9.toml"
    f.write_text(f.read_text() + text)


def test_labels_selector_and_doctor(repo):
    init(repo)
    set_labels(repo, '\n[labels]\nstatus = "active"\narea = "home"\n')
    m = Manifest.load(repo)
    assert m.labels == {"status": "active", "area": "home"}
    assert m.selector_labels() == {"type": "research", "status": "active", "area": "home"}
    m.save(repo)
    assert Manifest.load(repo).labels == m.labels
    set_labels(repo, 'bad = 3\n')
    assert any("label `bad`" in p for p in Manifest.load(repo).problems())


def test_info_json_and_outside_project(repo, tmp_path, monkeypatch):
    init(repo)
    set_labels(repo, '\n[labels]\nstatus = "active"\n')
    (repo / "sub").mkdir()
    monkeypatch.chdir(repo / "sub")
    r = CliRunner().invoke(main, ["info", "--json"])
    d = json.loads(r.output)
    assert (d["uuid"], d["name"], d["path"]) == (Manifest.load(repo).uuid, "demo", str(repo.resolve()))
    assert d["labels"] == {"type": "research", "status": "active"}
    monkeypatch.chdir(tmp_path)
    r = CliRunner().invoke(main, ["info"])
    assert r.exit_code != 0 and "not in a cl9 project" in r.output


def test_doctor_json(repo):
    init(repo)
    r = CliRunner().invoke(main, ["doctor", str(repo), "--json"])
    d = json.loads(r.output)
    assert d["result"] in ("ok", "info", "warn", "error")
    assert all(set(f) == {"part", "severity", "text"} for f in d["findings"])
    assert r.exit_code == (1 if d["result"] == "error" else 0)


def test_argv_wraps_in_direnv_only_with_envrc(tmp_path, monkeypatch):
    argv = Project(tmp_path, start_manifest("none")).environment.argv
    monkeypatch.setattr(direnv.shutil, "which", lambda name, path=None: "/bin/direnv")
    assert argv(["ls", "-l"]) == ["ls", "-l"]
    (tmp_path / ".envrc").write_text("")
    assert argv(["ls", "-l"]) == ["direnv", "exec", str(tmp_path), "ls", "-l"]
    monkeypatch.setattr(direnv.shutil, "which", lambda name, path=None: None)
    assert argv(["ls"]) == ["ls"]


def test_run_exit_code_and_cwd(repo, monkeypatch):
    init(repo)
    (repo / "sub").mkdir()
    monkeypatch.chdir(repo / "sub")
    r = CliRunner().invoke(main, ["run", "--", "sh", "-c", "exit 3"])
    assert r.exit_code == 3
    r = CliRunner().invoke(main, ["run", "--", "pwd"])
    assert r.exit_code == 0 and r.output.strip() == str(repo.resolve())


def test_broadcast_passes_arguments_unchanged(tmp_path, monkeypatch):
    make(tmp_path, "a")
    calls, attach = [], process.attach
    monkeypatch.setattr(direnv, "attach", lambda argv, cwd, env: calls.append(argv) or attach(argv, cwd, env))
    r = CliRunner().invoke(main, ["broadcast", "--yes", "run", "--", "sh", "-c", "echo hi; echo there >&2"])
    assert r.exit_code == 0 and " a| hi\n" in r.output and " a| there\n" in r.output
    assert calls == [["sh", "-c", "echo hi; echo there >&2"]]


def commands(group, path=()):
    for name, c in group.commands.items():
        yield from commands(c, (*path, name)) if isinstance(c, click.Group) else [((*path, name), c)]


def test_which_commands_ask_and_which_have_json(tmp_path, isolated):
    """Tried on a project of an older standard, so that nothing happens but the question."""
    old = make(tmp_path, "old")
    f = old / ".cl9/project.toml"
    (old / "cl9.toml").rename(f)
    f.write_text(f.read_text().replace(f"standard = {STANDARD}", "standard = 2"))
    asks, has_json = set(), set()
    for path, c in commands(main.commands["broadcast"]):
        assert c.help, path
        args = [*path, *("x" for p in c.params if isinstance(p, click.Argument) and p.required)]
        if "changing command: confirm" in CliRunner().invoke(main, ["broadcast", *args]).output:
            asks.add(" ".join(path))
        if "has no --json" not in CliRunner().invoke(main, ["broadcast", "--json", "--yes", *args]).output:
            has_json.add(" ".join(path))
    assert asks == {"run", "send", "agent start", "agent stop", "agent restart", "agent pin", "agent reset", "activate", "deactivate", "msg reply", "task create", "secrets set", "snapshot create"}
    assert has_json == {"info", "doctor", "lint", "msg ls", "msg show", "task list", "wiki list", "presentation list"}
    assert "changing command: confirm" in CliRunner().invoke(main, ["broadcast", "doctor", "--fix"]).output
    assert "standard = 2" in f.read_text()


def test_one_project_failing_is_not_the_end_of_a_broadcast(tmp_path, monkeypatch):
    a, _ = make(tmp_path, "a"), make(tmp_path, "b")
    command = claude.ClaudeCode.command
    monkeypatch.setattr(claude.ClaudeCode, "command", lambda self: 1 / 0 if self.project.path == a else command(self))
    r = CliRunner().invoke(main, ["broadcast", "--json", "info"])
    assert r.exit_code == 1 and "Error: ZeroDivisionError" in r.stderr and "1 ok, 1 failed" in r.stderr
    assert [(e["exit"], bool(e["result"])) for e in json.loads(r.stdout)] == [(1, False), (0, True)]


def test_broadcast_refuses_what_it_cannot_do_everywhere(tmp_path):
    a = make(tmp_path, "a")
    for args in (["doctor", str(a)], ["1", "info"], ["info", "--nope"], ["nope"], ["msg", "show"]):
        r = CliRunner().invoke(main, ["broadcast", *args])
        assert r.exit_code == 2 and "projects:" not in r.output, args
    assert "Show this project" in CliRunner().invoke(main, ["broadcast", "info", "--help"]).output


def test_activate_deactivate_keep_other_labels(repo, monkeypatch):
    init(repo)
    f = repo / "cl9.toml"
    f.write_text(f.read_text() + "\n[labels]\nteam = \"x\"\n")
    monkeypatch.chdir(repo)
    assert CliRunner().invoke(main, ["activate"]).exit_code == 0
    assert Manifest.load(repo).labels == {"status": "active", "team": "x"}
    assert CliRunner().invoke(main, ["deactivate"]).exit_code == 0
    assert Manifest.load(repo).labels == {"status": "inactive", "team": "x"}
    assert "# cl9 project manifest" in f.read_text()
    assert list((repo / ".cl9/local/backups").glob("*/cl9.toml"))
    assert list((repo / ".cl9/local/backups").glob("*/cl9.toml"))

OLD_MANIFEST = """standard = 2
uuid = "11111111-1111-1111-1111-111111111111"
id = 1
name = "demo"
type = "research"
parent = ""
parent_uuid = ""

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
provider = "beads"

[labels]
team = "x"
"""


def test_screen_defaults_round_trip_and_types(repo):
    m, _ = init(repo, editor="nvim .")
    m.screen_wrap = ["caffeinate", "-i"]
    m.save(repo)
    m2 = Manifest.load(repo)
    assert (m2.screen_editor, m2.screen_wrap) == ("nvim .", ["caffeinate", "-i"])


def test_old_manifest_without_editor_and_wrap(repo):
    init(repo)
    p = repo / "cl9.toml"
    p.write_text(OLD_MANIFEST)
    m = Manifest.load(repo)
    assert (m.screen_editor, m.screen_wrap) == ("", [])
    assert not m.problems()
    assert "screen" not in texts(repo)
    m.save(repo)
    assert Manifest.load(repo).labels == {"team": "x"}


def test_wrong_wrap_type_is_reported_and_never_splatted(repo):
    init(repo)
    p = repo / "cl9.toml"
    p.write_text(re.sub(r"(?m)^wrap = .*$", 'wrap = "caffeinate"', p.read_text()))
    m = Manifest.load(repo)
    assert m.screen_wrap == []
    assert any("screen.wrap" in x for x in m.problems())
    assert "screen.wrap" in texts(repo)
    assert "c" not in Project(repo, m).agent.command()


def test_launch_argv_scenarios(tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_CLAUDE", "/x/claude")
    monkeypatch.setattr(direnv.shutil, "which", lambda name, path=None: "/bin/direnv")
    m = Manifest(name="d", type="research", agent=AgentSpec(args=["--model", "S"]),
                 screen_wrap=["caffeinate", "-i"])
    State("abc").save(tmp_path)
    p = Project(tmp_path, m)
    assert p.agent.command() == ["caffeinate", "-i", "/x/claude", "--resume", "abc", "--model", "S"]
    (tmp_path / ".envrc").write_text("")
    assert p.agent.command() == ["caffeinate", "-i", "direnv", "exec", str(tmp_path),
                                       "/x/claude", "--resume", "abc", "--model", "S"]
    p.state.session, m.agent.args, m.screen_wrap = "", [], []
    assert p.agent.command() == ["direnv", "exec", str(tmp_path), "/x/claude"]
    monkeypatch.setattr(direnv.shutil, "which", lambda name, path=None: None)
    assert p.agent.command() == ["/x/claude"]
    monkeypatch.delenv("CL9_CLAUDE")
    assert p.agent.command() == ["claude"]
    assert p.spec.screen_editor == ""
    m.screen_editor = "nvim ."
    editor = lambda: p.environment.argv(["sh", "-c", m.screen_editor])  # the same rule for the editor pane, once there is one
    assert editor() == ["sh", "-c", "nvim ."]
    monkeypatch.setattr(direnv.shutil, "which", lambda name, path=None: "/bin/direnv")
    assert editor() == ["direnv", "exec", str(tmp_path), "sh", "-c", "nvim ."]


def test_an_entry_that_is_removed_is_gone(tmp_path):
    a = make(tmp_path, "a")
    make(tmp_path, "kid", parent="a")
    uuid = Manifest.load(a).uuid
    idx = index.load()
    idx.projects = [e for e in idx.projects if e.uuid != uuid]
    idx.save()
    assert [m.name for _, m in projects.registered()] == ["kid"]
    fix(a)
    assert index.load().by_uuid(uuid) is None
    import_(a)  # the returning folder is registered again, under its own uuid
    assert index.load().by_uuid(uuid).path == str(a.resolve())


def test_global_doctor(tmp_path):
    a = make(tmp_path, "a")
    b = make(tmp_path, "b")
    c = make(tmp_path / "x", "c")
    d = make(tmp_path / "y", "c")  # duplicate name: warning only
    r = CliRunner().invoke(main, ["global", "doctor"])
    assert r.exit_code == 0 and "warn" in r.output
    shutil.rmtree(a)
    (b / "cl9.toml").unlink()
    before = index.file().read_text()
    r = CliRunner().invoke(main, ["global", "doctor", "--fix"])
    assert r.exit_code == 0 and "folder missing" in r.output and "manifest missing" in r.output, r.output
    assert index.file().read_text() == before and not (env.home() / "backups").exists()
    r = CliRunner().invoke(main, ["registry", "refresh"])
    assert r.exit_code == 0, r.output
    assert {e.path for e, _ in projects.registered()} == {str(c.resolve()), str(d.resolve())}
    assert len(index.load().projects) == 4
    with pytest.raises(click.ClickException, match="no project 'zzz'"):
        broadcast.named(("zzz",))


def run_hook(root, event, sid="s1"):
    extra = {"notification_type": "permission_prompt"} if event == "Notification" else {}
    payload = json.dumps({"session_id": sid, "hook_event_name": event, "cwd": str(root), **extra})
    return subprocess.run(["sh", str(root / ".cl9/hooks/status.sh")], input=payload, text=True, check=False,
                          capture_output=True, cwd="/", env=hook_env())


def pid_file(root):
    return root / ".cl9/master.pid"


def read_pid(root):
    return dict(ln.split("=", 1) for ln in pid_file(root).read_text().splitlines())


def hook_env(**kw):
    e = {k: v for k, v in os.environ.items() if k not in ("HC_TERMINAL_ID", "TMUX_PANE", "CL9_CLAUDE")}
    return {**e, **kw}


def hook(root, event, sid="s1", ntype=None, **env):
    payload = json.dumps({"session_id": sid, "hook_event_name": event, **({"notification_type": ntype} if ntype else {})})
    return subprocess.run(["sh", str(root / ".cl9/hooks/status.sh")], input=payload, text=True, check=False,
                          capture_output=True, env=hook_env(**env))


def test_hook_writes_master_pid_for_the_master_only(repo):
    init(repo, session="s1")
    for event, state in [("SessionStart", "started"), ("UserPromptSubmit", "working"), ("Stop", "idle"),
                         ("UserPromptSubmit", "working"), ("StopFailure", "idle"), ("UserPromptSubmit", "working"), ("Interrupt", "idle"),
                         ("Notification", "blocked"), ("SessionEnd", "ended")]:
        assert run_hook(repo, event).returncode == 0
        rec = read_pid(repo)
        assert list(rec) == ["session", "pid", "started", "terminal", "state", "since"]
        assert rec["started"] == claude.started_of(os.getpid())
        assert rec["session"] == "s1" and rec["state"] == state and rec["terminal"] == "-"
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", rec["since"])
        assert rec["pid"] == str(os.getpid())  # $PPID: the process that spawned the hook
    before = pid_file(repo).read_text()
    assert run_hook(repo, "PreToolUse").returncode == 0 and pid_file(repo).read_text() == before
    assert run_hook(repo, "Stop", sid="other").returncode == 0 and pid_file(repo).read_text() == before
    assert [p.name for p in pid_file(repo).parent.iterdir() if p.name.startswith(".master")] == []  # no temp files
    assert not (repo / ".cl9/sessions").exists()


def test_hook_does_nothing_without_a_master_session(repo):
    init(repo)
    assert run_hook(repo, "SessionStart").returncode == 0 and not pid_file(repo).exists()


def test_hook_terminal_and_since(repo):
    init(repo, session="s1")
    hook(repo, "SessionStart", TMUX_PANE="%3")
    assert read_pid(repo)["terminal"] == "tmux:%3"
    hook(repo, "SessionStart", TMUX_PANE="%3", HC_TERMINAL_ID="t9")
    assert read_pid(repo)["terminal"] == "tmux:%3"  # the pane wins over an inherited Herdr id
    hook(repo, "SessionStart", HC_TERMINAL_ID="t9")
    assert read_pid(repo)["terminal"] == "herdr:t9"
    pid_file(repo).write_text(f"session=s1\npid={os.getpid()}\nstarted={claude.started_of(os.getpid())}\n"
                              "terminal=-\nstate=idle\nsince=2000-01-01T00:00:00Z\n")
    hook(repo, "Stop")
    assert read_pid(repo)["since"] == "2000-01-01T00:00:00Z"  # same pid, same state: since stays
    hook(repo, "UserPromptSubmit")
    assert read_pid(repo)["since"] != "2000-01-01T00:00:00Z"


def write_rec(repo, pid, started, state="idle", session="s1", terminal="tmux:%1"):
    pid_file(repo).write_text(f"session={session}\npid={pid}\nstarted={started}\nterminal={terminal}\nstate={state}\nsince=x\n")


def test_hook_second_live_master_leaves_the_file_and_warns(repo):
    init(repo, session="s1")
    sleeper = subprocess.Popen(["sleep", "30"])
    try:
        write_rec(repo, sleeper.pid, claude.started_of(sleeper.pid))
        before = pid_file(repo).read_text()
        r = hook(repo, "SessionStart")
        assert pid_file(repo).read_text() == before
        assert r.stdout.count("\n") == 1 and f"pid {sleeper.pid}" in r.stdout and "tmux:%1" in r.stdout
        r = hook(repo, "Stop")
        assert pid_file(repo).read_text() == before and r.stdout == ""
        # pid reused by another process (same program, other start time): it does not hold the file
        write_rec(repo, sleeper.pid, "Thu Jan  1 00:00:00 2000")
        hook(repo, "Stop")
        assert read_pid(repo)["pid"] == str(os.getpid())
        # no usable start time on record: a live pid still holds the file (the case of one that cannot be read is
        # test_running_check_unreadable_start_time_counts_as_running)
        write_rec(repo, sleeper.pid, "")
        before = pid_file(repo).read_text()
        hook(repo, "Stop")
        assert pid_file(repo).read_text() == before
        # an ended record does not hold it, even with a live pid and matching start time
        write_rec(repo, sleeper.pid, claude.started_of(sleeper.pid), state="ended")
        hook(repo, "SessionStart")
        assert read_pid(repo)["pid"] == str(os.getpid()) and read_pid(repo)["state"] == "started"
    finally:
        sleeper.kill()
        sleeper.wait()


def test_hook_own_pid_updates_after_ended(repo):
    init(repo, session="s1")
    hook(repo, "SessionEnd")
    assert read_pid(repo)["state"] == "ended"
    hook(repo, "SessionStart")  # the same process resumes the master session
    assert read_pid(repo)["state"] == "started" and read_pid(repo)["pid"] == str(os.getpid())


def test_hook_ignores_a_compaction(repo):
    init(repo, session="s1")
    run_hook(repo, "UserPromptSubmit")
    before = pid_file(repo).read_text()
    payload = json.dumps({"session_id": "s1", "hook_event_name": "SessionStart", "source": "compact"})
    subprocess.run(["sh", str(repo / ".cl9/hooks/status.sh")], input=payload, text=True, check=True, env=hook_env())
    assert pid_file(repo).read_text() == before and "state=working" in before


def test_hook_notification_blocks_only_for_questions(repo):
    init(repo, session="s1")
    pid_file(repo).write_text(f"session=s1\npid={os.getpid()}\nstarted={claude.started_of(os.getpid())}\n"
                              "terminal=-\nstate=idle\nsince=2000-01-01T00:00:00Z\n")
    before = pid_file(repo).read_text()
    for nt in ("idle_prompt", "auth_success", "agent_needs_input", None):  # no type: nothing changes either
        assert hook(repo, "Notification", ntype=nt).returncode == 0
        assert pid_file(repo).read_text() == before
    hook(repo, "Notification", ntype="permission_prompt")
    assert read_pid(repo)["state"] == "blocked"
    hook(repo, "Stop")
    hook(repo, "Notification", ntype="elicitation_dialog")
    assert read_pid(repo)["state"] == "blocked"


def test_hook_stale_file_is_taken_over(repo):
    init(repo, session="s1")
    gone = subprocess.Popen(["true"])
    gone.wait()
    pid_file(repo).write_text(f"session=s1\npid={gone.pid}\nterminal=-\nstate=idle\nsince=x\n")
    run_hook(repo, "Stop")
    assert read_pid(repo)["pid"] == str(os.getpid())


def test_status_hook_garbage_input_exits_zero(repo):
    init(repo, session="s1")
    r = subprocess.run(["sh", str(repo / ".cl9/hooks/status.sh")], input="not json", text=True, check=False)
    assert r.returncode == 0 and not pid_file(repo).exists()


def test_running_check(repo):
    m, _ = init(repo, session="s1")
    sleeper = subprocess.Popen(["sleep", "30"])
    try:
        assert Project(repo, m).agent.status() is None  # no file
        started = claude.started_of(sleeper.pid)
        assert started
        write_rec(repo, sleeper.pid, started)
        rec = Project(repo, m).agent.status()
        assert rec and (rec.pid, rec.terminal, rec.state) == (sleeper.pid, "tmux:%1", "idle")
        write_rec(repo, sleeper.pid, "Thu Jan  1 00:00:00 2000")
        assert Project(repo, m).agent.status() is None  # alive, other start time: pid reuse, even by the same program
        write_rec(repo, sleeper.pid, started, state="ended")
        assert Project(repo, m).agent.status() is None  # session left inside a live process
        write_rec(repo, sleeper.pid, started, session="other")
        assert Project(repo, m).agent.status() is None  # the file names another session
        write_rec(repo, sleeper.pid, started)
        sleeper.kill()
        sleeper.wait()
        assert Project(repo, m).agent.status() is None  # dead
    finally:
        sleeper.kill()
    pid_file(repo).write_text("garbage")
    assert claude.read_master_pid(repo) is None


def test_running_check_unreadable_start_time_counts_as_running(repo, monkeypatch):
    m, _ = init(repo, session="s1")
    sleeper = subprocess.Popen(["sleep", "30"])
    try:
        write_rec(repo, sleeper.pid, "Thu Jan  1 00:00:00 2000")
        monkeypatch.setattr(claude, "started_of", lambda pid: "")
        assert Project(repo, m).agent.status() is not None
        with monkeypatch.context() as mp:
            mp.setattr(claude.os, "kill", lambda pid, sig: (_ for _ in ()).throw(PermissionError()))
            assert Project(repo, m).agent.status() is not None  # EPERM: alive
    finally:
        sleeper.kill()
        sleeper.wait()


def test_info_master_state(repo, monkeypatch):
    monkeypatch.chdir(repo)
    init(repo)
    d = json.loads(CliRunner().invoke(main, ["info", "--json"]).output)
    assert d["master"] == {"session": None, "state": None, "since": None, "pid": None, "terminal": None}
    assert "master -" in CliRunner().invoke(main, ["info"]).output
    State("s1").save(repo)
    assert "master stopped" in CliRunner().invoke(main, ["info"]).output
    sleeper = subprocess.Popen(["sleep", "30"])
    try:
        pid_file(repo).write_text(f"session=s1\npid={sleeper.pid}\nterminal=tmux:%1\nstate=idle\nsince=2026-12-24T10:00:00Z\n")
        d = json.loads(CliRunner().invoke(main, ["info", "--json"]).output)
        assert d["master"] == {"session": "s1", "state": "idle", "since": "2026-12-24T10:00:00Z",
                               "pid": sleeper.pid, "terminal": "tmux:%1"}
        assert "master idle" in CliRunner().invoke(main, ["info"]).output
    finally:
        sleeper.kill()
        sleeper.wait()
    assert "master stopped" in CliRunner().invoke(main, ["info"]).output


def test_status_command_refuses_unsafe_root(tmp_path):
    bad = tmp_path / "a$b"
    bad.mkdir()
    with pytest.raises(claude.SettingsError):
        claude.command(bad)


def start_manifest(manager):
    return Manifest(name="p", type="research", uuid="abcd-1", screen_manager=manager,
                    agent=AgentSpec())


def test_screen_adapter_selection(tmp_path):
    screen = lambda manager: Project(tmp_path, start_manifest(manager)).screen
    assert isinstance(screen("tmux"), tmux.Tmux)
    assert isinstance(screen("herdr"), herdr.Herdr)
    for manager in ("none", "bogus"):
        with pytest.raises(ScreenError, match="no screen manager configured"):
            screen(manager).run(["x"])


def test_tmux_argv(tmp_path, monkeypatch):
    State("S").save(tmp_path)
    p = Project(tmp_path, start_manifest("tmux"))
    monkeypatch.setenv("CL9_TMUX", "sock")
    monkeypatch.setenv("CL9_CLAUDE", "/x/fake")
    t = tmux.Tmux(p)
    assert t._run_argv(p.agent.command()) == ["tmux", "-f", "/dev/null", "-L", "sock", "new-session", "-d", "-s", "p-abcd", "-c", str(tmp_path),
                                         "--", "/x/fake", "--resume", "S"]
    assert not hasattr(t, "running")
    pre = ["tmux", "-f", "/dev/null", "-L", "sock"]
    assert t._send_argvs("%3") == [
        [*pre, "load-buffer", "-b", f"cl9-send-{os.getpid()}", "-"], [*pre, "paste-buffer", "-b", f"cl9-send-{os.getpid()}", "-p", "-d", "-t", "%3"],
        [*pre, "send-keys", "-t", "%3", "Enter"]]
    assert t._send_argvs("%4")[0][-2] == f"cl9-send-{os.getpid()}"  # per sending process, whatever the pane
    monkeypatch.delenv("CL9_TMUX")
    assert tmux.Tmux._argv("ls") == ["tmux", "-f", "/dev/null", "ls"]  # unset: the default server
    monkeypatch.delenv("CL9_TMUX_CONF")
    assert tmux.Tmux._argv("ls") == ["tmux", "ls"]


def test_herdr_argv(tmp_path, monkeypatch):
    State("S").save(tmp_path)
    m = start_manifest("herdr")
    p = Project(tmp_path, m)
    launch = p.agent.command
    monkeypatch.setenv("CL9_HC", "/x/hc")
    monkeypatch.setenv("CL9_CLAUDE", "/x/fake")
    h = herdr.Herdr(p)
    assert h._run_argv(launch()) == ["/x/hc", "run", "--bg", "--no-parent", "--outlive-parent", "--keep", "--name",
                                         "p-abcd", "--cwd", str(tmp_path), "--label", "cl9.project=abcd-1", "--label",
                                         "herdr.space=cl9 · p", "--label", "herdr.tab=p-master", "--",
                                         "/x/fake", "--resume", "S"]
    assert h._run_argv(["/x/fake", "--session-id", "N"])[-3:] == ["/x/fake", "--session-id", "N"]
    m.screen_space = "work"
    assert h._run_argv(launch())[12:16] == ["--label", "herdr.space=cl9 · work", "--label", "herdr.tab=work-master"]
    m.screen_space, m.name = "", "HeinrichHartmann.com"
    assert h._run_argv(launch())[12:16] == ["--label", "herdr.space=cl9 · heinrichhartmann-com", "--label",
                                                "herdr.tab=heinrichhartmann-com-master"]
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "home"))
    (tmp_path / "home" / "node.toml").write_text('[screen]\nmark = ""\n')
    assert "herdr.space=heinrichhartmann-com" in herdr.Herdr(Project(tmp_path, m))._run_argv(launch())
    assert not hasattr(h, "running")
    assert h._send_argv("t9", "a\nb") == ["/x/hc", "send", "t9", "a\nb"]


def test_terminal_adapter_selection(tmp_path):
    p = Project(tmp_path, start_manifest("none"))
    t, ident = p.screen_at("tmux:%3")
    assert isinstance(t, tmux.Tmux) and ident == "%3"
    h, ident = p.screen_at("herdr:t9")
    assert isinstance(h, herdr.Herdr) and ident == "t9"
    assert p.screen_at("-") is None and p.screen_at("zellij:1") is None and p.screen_at("tmux:") is None


def test_msg_ids_and_header_roundtrip(tmp_path, monkeypatch):
    from cl9 import msgs
    monkeypatch.delenv("CL9_MSG_ID", raising=False)
    assert re.fullmatch(r"\d{8}-\d{4}-[0-9a-f]{4}", msgs.new_id())
    monkeypatch.setenv("CL9_MSG_ID", "shared-1")
    assert msgs.new_id() == "shared-1"
    monkeypatch.setenv("CL9_MSG_ID", "../x")
    with pytest.raises(click.ClickException):
        msgs.new_id()
    with pytest.raises(click.ClickException):
        msgs.sent_path(tmp_path, "a/b")
    msgs.write(tmp_path / "f", {"msg": "m1", "status": "partial"}, "body\n---\nmore\n\n")
    assert (tmp_path / "f").read_text() == "---\nmsg: m1\nstatus: partial\n---\nbody\n---\nmore\n"
    assert msgs.read(tmp_path / "f") == ({"msg": "m1", "status": "partial"}, "body\n---\nmore")
    assert msgs.read(tmp_path / "none") is None


class FakeScreen:
    def __init__(self):
        self.sent, self.fail = [], None

    def send(self, terminal, text):
        if self.fail is not None:
            raise self.fail
        self.sent.append((terminal, text))


def test_send_guard_clause_and_files(repo, monkeypatch):
    init(repo, name="demo", type="research", session="S", screen_manager="tmux")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("CL9_MSG_ID", "m1")
    fake = FakeScreen()
    live = subprocess.Popen(["sleep", "30"])
    monkeypatch.setattr(Project, "screen_at", lambda self, t: (fake, "%1") if t.startswith("tmux:") else None)

    def record(state, terminal="tmux:%1"):
        pid_file(repo).write_text(f"session=S\npid={live.pid}\nterminal={terminal}\nstate={state}\nsince=x\n")

    def run(*a, input=None):
        return CliRunner().invoke(main, list(a), input=input)

    try:
        assert run("send", "\n\n").exit_code != 0 and fake.sent == []
        assert "the agent is not running: `cl9 agent start`" in run("send", "x").output
        record("idle", terminal="-")
        assert "master not in a screen manager" in run("send", "x").output
        record("working")
        r = run("send", "x")
        assert r.exit_code != 0 and "working" in r.output and fake.sent == [] and not (repo / ".cl9/msgs/m1.sent").exists()
        record("started")
        r = run("send", "--force", "line1\nline2 \t\n\n")
        assert r.exit_code == 0 and r.output.strip() == "m1"
        assert fake.sent == [("%1", "line1\nline2 (reply with `cl9-gate reply m1`)")]
        assert (repo / ".cl9/msgs/m1.sent").read_text().endswith("---\nline1\nline2\n")
        assert json.loads(run("msg", "show", "m1", "--json").output) == {
            "msg": "m1", "sent": True, "replied": False, "status": None, "reply": None}
        n = len(fake.sent)
        r = run("send", "--force", "again")
        assert r.exit_code != 0 and "already sent" in r.output and len(fake.sent) == n
        monkeypatch.setenv("CL9_MSG_ID", "m2")
        fake.fail = ScreenError("step 1", reached=False)
        assert run("send", "--force", "x").exit_code != 0 and not (repo / ".cl9/msgs/m2.sent").exists()
        fake.fail = ScreenError("step 3", reached=True)
        r = run("send", "--force", "x")
        assert r.exit_code != 0 and "delivery uncertain" in r.output and (repo / ".cl9/msgs/m2.sent").exists()
        assert run("msg", "reply", "nope").exit_code != 0 and run("msg", "reply", "../x").exit_code != 0
        assert not (repo / ".cl9/msgs/nope.reply.md").exists()
        assert run("msg", "reply", "m1", "--status", "partial", input="hello\n").exit_code == 0
        s = json.loads(run("msg", "show", "m1", "--json").output)
        assert (s["replied"], s["status"], s["reply"]) == (True, "partial", "hello")
        assert run("msg", "reply", "m1", input="more\n---\nand more\n").exit_code == 0 and run("msg", "reply", "m1", input="last\n").exit_code == 0
        s = json.loads(run("msg", "show", "m1", "--json").output)
        assert s["status"] == "done"  # of the latest
        assert re.fullmatch(r"hello\n\n--- \S+Z done ---\nmore\n---\nand more\n\n--- \S+Z done ---\nlast", s["reply"])
        assert json.loads(run("msg", "ls", "--json").output)[0]["replied"] is True
    finally:
        live.kill()
        live.wait()


def test_nested_git_repo_is_not_dirt(repo):
    init(repo)
    commit_all(repo)
    (repo / "vendor").mkdir()
    (repo / "vendor" / "keep.txt").write_text("k\n")  # tracked parent: nested repo is listed on its own
    commit_all(repo)
    nested = repo / "vendor" / "lib"
    nested.mkdir()
    subprocess.run(["git", "init", "-q", str(nested)], check=True)
    (nested / "f.txt").write_text("x\n")
    assert Project.load(repo).storage.changes() == []
    assert "uncommitted" not in texts(repo, "storage")
    (repo / "stray.txt").write_text("x\n")  # ordinary untracked file still counts
    assert Project.load(repo).storage.changes() == ["stray.txt"]


def test_nested_git_dir_file_and_odd_names(repo):
    init(repo)
    commit_all(repo)
    (repo / "vendor").mkdir()
    (repo / "vendor" / "keep.txt").write_text("k\n")
    commit_all(repo)
    odd = repo / "vendor" / "lib é x"
    odd.mkdir()
    subprocess.run(["git", "init", "-q", str(odd)], check=True)
    (odd / "f.txt").write_text("x\n")
    wt = repo / "wt"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "--detach", str(wt)], check=True)
    assert (wt / ".git").is_file()
    assert Project.load(repo).storage.changes() == []
    (repo / "a.txt").write_text("x\n")
    (repo / "b.txt").write_text("x\n")
    assert Project.load(repo).storage.changes() == ["a.txt", "b.txt"]


def test_pin_and_reset(repo, monkeypatch):
    init(repo, session="old")
    monkeypatch.chdir(repo)
    run = lambda *a: CliRunner().invoke(main, ["agent", *a])
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    assert run("pin").exit_code == 1 and "not called from an agent's session" in run("pin").output
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "new")
    monkeypatch.chdir(repo.parent)
    CliRunner().invoke(main, ["broadcast", "--yes", "agent", "pin"])
    assert State.load(repo).session == "old"  # not from another folder
    monkeypatch.chdir(repo)
    before = (repo / "cl9.toml").read_bytes()
    r = run("pin")
    assert r.exit_code == 0 and "before it was old" in r.output and State.load(repo).session == "new"
    assert "already" in run("pin").output and (repo / "cl9.toml").read_bytes() == before
    write_rec(repo, os.getpid(), claude.started_of(os.getpid()), session="new")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "third")
    for what in ("pin", "reset"):  # not under a running agent
        assert run(what).exit_code == 1 and "cl9 agent stop" in run(what).output
    pid_file(repo).unlink()
    assert run("reset").exit_code == 0 and State.load(repo) == State("")


def test_hook_tells_another_conversation_how_to_become_the_agent(repo):
    init(repo, session="s1")
    say = lambda ev, sid, **more: subprocess.run(["sh", str(repo / ".cl9/hooks/status.sh")], text=True, check=True, capture_output=True, env=hook_env(),
                                                 input=json.dumps({"session_id": sid, "hook_event_name": ev, **more})).stdout
    text = say("SessionStart", "other", source="clear")
    assert "cl9 agent pin" in text and "go to s1" in text and not pid_file(repo).exists()
    assert say("UserPromptSubmit", "other") == say("Stop", "other") == say("SessionStart", "other", source="compact") == ""  # once, not at every turn
    assert say("SessionStart", "s1") == "" and pid_file(repo).exists()
    State("").save(repo)
    assert "nobody yet" in say("SessionStart", "other")


def test_herdr_names_its_space(tmp_path, monkeypatch, capsys):
    """Herdr keeps a space's name; start and `doctor --fix` set the one cl9 wants (#227)."""
    m = start_manifest("herdr")
    p = Project(tmp_path, m)
    h = herdr.Herdr(p)
    calls = []
    where = {"now": "🐰 p / 1"}

    def capture(argv, input=None, timeout=None):
        calls.append(argv)
        if argv[1] == "ls":
            out = {"terminals": [{"address": "t1", "name": "p-abcd"}]}
        elif argv[1] == "get":
            out = {"labels": {"herdr.space": "old p", "where": where["now"]}}
        else:
            where["now"] = f"{argv[-1]} / 1"
            out = {"ok": True}
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(out), stderr="")

    monkeypatch.setattr(herdr, "capture", capture)
    monkeypatch.setattr(terminals, "capture", capture)
    assert [d.text for d in h.diff()] == ["the Herdr space shows '🐰 p', not 'cl9 · p': `cl9 doctor --fix`"]
    h.fix()
    assert ["herdr-app", "do", "space.rename", "--id", "old p", "--name", "cl9 · p"] in calls
    assert h.diff() == []
    calls.clear()
    h.fix()
    assert not [c for c in calls if c[0] == "herdr-app"]  # named right: left alone


def test_herdr_names_a_new_space_once_it_is_placed(tmp_path, monkeypatch):
    """A terminal just started has no space for a moment, then Herdr names it after the folder: start waits and renames."""
    h = herdr.Herdr(Project(tmp_path, start_manifest("herdr")))
    calls, gets = [], []

    def capture(argv, input=None, timeout=None):
        calls.append(argv)
        if argv[1] == "ls":
            out = {"terminals": [{"address": "t1", "name": "p-abcd"}]}
        elif argv[1] == "get":
            gets.append(1)
            out = {"labels": {"herdr.space": "cl9 · p", **({"where": "folder / 1"} if len(gets) > 2 else {})}}
        else:
            out = {"ok": True}
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(out), stderr="")

    monkeypatch.setattr(herdr, "capture", capture)
    monkeypatch.setattr(terminals, "capture", capture)
    monkeypatch.setattr(herdr.time, "sleep", lambda s: None)
    h._rename(wait=herdr.PLACED)
    assert ["herdr-app", "do", "space.rename", "--id", "cl9 · p", "--name", "cl9 · p"] in calls
