import json
import os
import re
import shutil
import stat
import subprocess
import sys

import click
import pytest
from click.testing import CliRunner

from cl9 import beads, broadcast, doctor, env, index, projects, section, status, steps
from cl9.actions import execute
from cl9.cli import main
from cl9.init import AlreadyInitialised, plan
from cl9.manifest import STANDARD, Main, Manifest, find_root


def sev(findings, check):
    return {f.severity for f in findings if f.check == check}


def init(root, **kw):
    kw.setdefault("name", "demo")
    kw.setdefault("type", "research")
    m, acts = plan(root, **kw)
    execute(root, acts)
    return m, acts


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "cl9home"))
    monkeypatch.setenv("CL9_SKILL_HOME", str(tmp_path / "skills"))
    monkeypatch.setenv("CL9_TMUX", "cl9-unit-never-started")  # no unit test may reach the default tmux or a real hc
    monkeypatch.setenv("CL9_TMUX_CONF", "/dev/null")
    monkeypatch.setenv("CL9_HC", "/nonexistent/hc")
    monkeypatch.setenv("CL9_GH", "/nonexistent/gh")
    monkeypatch.setenv("CL9_TD", "/nonexistent/td")
    monkeypatch.setattr(beads, "init", lambda root: (root / ".beads").mkdir())
    monkeypatch.setattr(beads, "available", lambda: True)


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / "demo"
    d.mkdir()
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    return d


def test_init_creates_standard(repo):
    m, acts = init(repo)
    created = {a.path for a in acts if a.kind in ("create", "link", "run")}
    assert created >= {".cl9/project.toml", ".cl9/AGENTS.md", "AGENTS.md", "CLAUDE.md", "wiki/index.md",
                       "wiki/schemas/page.schema.json", ".beads/"}
    assert os.readlink(repo / "CLAUDE.md") == "AGENTS.md"
    assert ".cl9/" in (repo / ".gitignore").read_text().splitlines()
    m = Manifest.load(repo)
    assert (m.name, m.type, m.standard) == ("demo", "research", STANDARD)
    brief = (repo / "AGENTS.md").read_text()
    assert brief.count(".cl9/AGENTS.md") == 1 and "Reports to" not in brief
    assert "Reports to" in (repo / ".cl9/AGENTS.md").read_text()
    assert "warn" not in sev(doctor.run(repo), "section")
    assert "error" not in sev(doctor.run(repo), "git")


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
    assert index.load().by_path(repo).id == 1
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file() and ".git/" not in str(p)}
    with pytest.raises(AlreadyInitialised):
        plan(repo, name="demo", type="research")
    r = CliRunner().invoke(main, ["init", str(repo), "-t", "research"])
    assert r.exit_code != 0 and "doctor --fix" in r.output
    assert before == {p: p.read_bytes() for p in repo.rglob("*") if p.is_file() and ".git/" not in str(p)}
    assert len(index.load().projects) == 1


def test_init_session_resume(repo):
    init(repo, session="abc", resume_args="--model Sonnet")
    assert Manifest.load(repo).main.resume == ["claude", "--resume", "abc", "--model", "Sonnet"]


def test_init_with_only_claude_md_does_not_create_agents(repo):
    (repo / "CLAUDE.md").write_text("old brief\n")
    init(repo)
    assert not (repo / "AGENTS.md").exists()
    text = (repo / "CLAUDE.md").read_text()
    assert text.startswith("old brief") and section.has_pointer(text)


def test_dry_run_writes_nothing(repo):
    r = CliRunner().invoke(main, ["init", str(repo), "-t", "research", "--dry-run"])
    assert r.exit_code == 0, r.output
    assert not (repo / ".cl9").exists() and not (repo / "AGENTS.md").exists()


def test_fix_moves_claude_md_no_file_backup(repo):
    (repo / "CLAUDE.md").write_text("old brief\n")
    init(repo)
    m = Manifest.load(repo)
    bdir = execute(repo, steps.plan(repo, m, steps.FIX_STEPS))
    assert os.readlink(repo / "CLAUDE.md") == "AGENTS.md"
    assert (repo / "AGENTS.md").read_text().startswith("old brief")
    assert bdir is None  # only the manifest is ever backed up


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
    assert "warn" in sev(doctor.run(repo), "section")
    m = Manifest.load(repo)
    execute(repo, steps.plan(repo, m, steps.FIX_STEPS))
    assert "BEGIN CL9" not in p.read_text() and section.has_pointer(p.read_text())
    assert "Reports to" in (repo / ".cl9/AGENTS.md").read_text()
    assert "warn" not in sev(doctor.run(repo), "section")


def test_unignored_cl9_is_an_error(repo):
    init(repo)
    (repo / ".gitignore").write_text("")
    assert "error" in sev(doctor.run(repo), "git")


def test_fix_undoes_beads_hooks(repo):
    init(repo)
    hooks = repo / ".beads" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "pre-commit").write_text("#!/bin/sh\n# beads\n")
    (hooks / "pre-commit.backup").write_text("#!/bin/sh\necho mine\n")
    subprocess.run(["git", "-C", str(repo), "config", "core.hooksPath", ".beads/hooks"], check=True)
    assert "warn" in sev(doctor.run(repo), "tasks")
    m = Manifest.load(repo)
    bdir = execute(repo, steps.plan(repo, m, steps.FIX_STEPS))
    r = subprocess.run(["git", "-C", str(repo), "config", "--get", "core.hooksPath"], capture_output=True, check=False)
    assert r.returncode == 1
    restored = repo / ".git" / "hooks" / "pre-commit"
    assert "mine" in restored.read_text() and restored.stat().st_mode & stat.S_IXUSR
    assert (hooks / "pre-commit").exists()  # beads files untouched
    assert bdir is None


def test_execute_works_without_git(tmp_path):  # the engine only; the CLI refuses --yes without git
    d = tmp_path / "plain"
    d.mkdir()
    init(d, storage="none")
    m = Manifest.load(d)
    execute(d, steps.plan(d, m, steps.FIX_STEPS))
    assert not sev(doctor.run(d), "git") and not (d / ".git").exists()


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
    r = CliRunner().invoke(main, ["doctor", str(d), "--fix", "--yes", *args])
    assert "failed" not in r.output, r.output
    return r


def test_children_come_from_the_index(tmp_path):
    boss = make(tmp_path, "boss")
    parent_files = {p: p.read_bytes() for p in boss.rglob("*") if p.is_file()}
    kid = make(tmp_path / "other", "kid", parent="boss")
    assert parent_files == {p: p.read_bytes() for p in boss.rglob("*") if p.is_file()}  # child's init: parent unchanged
    assert any("outdated" in f.message for f in doctor.run(boss))
    fix(boss)
    assert "**kid**" in (boss / ".cl9/AGENTS.md").read_text()
    assert "Reports to: **boss**" in (kid / ".cl9/AGENTS.md").read_text()
    fix(kid)
    assert Manifest.load(kid).parent_uuid == Manifest.load(boss).uuid
    assert not any("outdated" in f.message for f in doctor.run(boss))


def test_unregistered_folder_is_invisible(tmp_path):
    boss = make(tmp_path, "boss")
    kid = make(tmp_path, "kid", parent="boss")
    idx = index.Index()  # kid's registration is lost
    idx.register(Manifest.load(boss).uuid, boss)
    idx.save()
    assert projects.children_of(Manifest.load(boss)) == []
    assert [e.id for e, _ in projects.registered()] == [1]
    assert any(f.check == "index" and "not registered" in f.message for f in doctor.run(kid))
    fix(kid)
    assert [c.name for c in projects.children_of(Manifest.load(boss))] == ["kid"]


def test_doctor_moved_copied_symlinked(tmp_path):
    a = make(tmp_path, "a")
    uuid = Manifest.load(a).uuid
    link = tmp_path / "link"
    link.symlink_to(a)
    fix(link)  # via a symlinked path: same project, nothing changes
    assert [(e.id, e.path) for e in index.load().projects] == [(1, str(a.resolve()))]
    copy = tmp_path / "copy"
    shutil.copytree(a, copy)
    assert any("duplicate identity" in f.message for f in doctor.run(copy))
    fix(copy)
    assert index.load().by_uuid(uuid).path == str(a.resolve()) and len(index.load().projects) == 1
    shutil.rmtree(copy)
    moved = tmp_path / "moved"
    a.rename(moved)
    assert any("moved" in f.message for f in doctor.run(moved))
    fix(moved)
    e = index.load().by_uuid(uuid)
    assert (e.id, e.path) == (1, str(moved.resolve())) and len(index.load().projects) == 1


def test_duplicate_and_ambiguous_names_and_renamed_parent(tmp_path):
    p1 = make(tmp_path / "x", "twin")
    p2 = make(tmp_path / "y", "twin")
    kid = make(tmp_path, "kid", parent="twin")
    assert any("also used" in f.message for f in doctor.run(p1)) and any("also used" in f.message for f in doctor.run(p2))
    assert any("ambiguous" in f.message for f in doctor.run(kid))
    pe, n = projects.parent_entry(Manifest.load(kid), projects.registered())
    assert n == 2 and pe.id == 1  # lowest id
    solo = make(tmp_path, "solo")
    kid2 = make(tmp_path, "kid2", parent="solo")
    fix(kid2)
    m = Manifest.load(solo)
    m.name = "renamed"
    m.save(solo)
    pe, _ = projects.parent_entry(Manifest.load(kid2), projects.registered())
    assert pe.uuid == m.uuid


def test_wiki_header_validation(repo):
    init(repo)
    (repo / "wiki" / "x.md").write_text("no header\n")
    assert "warn" in sev(doctor.run(repo), "wiki")


def test_manifest_problems_and_standard(repo):
    init(repo)
    p = repo / ".cl9" / "project.toml"
    good = p.read_text()
    p.write_text(good.replace('type = "research"', 'type = "nope"'))
    assert "error" in sev(doctor.run(repo), "manifest")
    p.write_text(good.replace(f"standard = {STANDARD}", "standard = 0"))
    assert any("migrations pending" in x.message for x in doctor.run(repo))


def test_find_root_walks_up(repo):
    init(repo)
    (repo / "a" / "b").mkdir(parents=True)
    assert find_root(repo / "a" / "b") == repo.resolve()


def test_cli_fix_plan_then_yes(repo):
    init(repo)
    (repo / "CLAUDE.md").unlink()
    r = CliRunner().invoke(main, ["doctor", str(repo), "--fix"])
    assert "plan only" in r.output and not (repo / "CLAUDE.md").is_symlink()
    r = CliRunner().invoke(main, ["doctor", str(repo), "--fix", "--yes"])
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
    r = CliRunner().invoke(main, ["doctor", str(repo), "--fix", "--yes"])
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
    r = CliRunner().invoke(main, ["doctor", str(repo), "--fix", "--yes"])
    assert "nothing to fix" in r.output, r.output


def test_fix_yes_outside_git(tmp_path):
    d = tmp_path / "plain"
    d.mkdir()
    init(d)
    (d / "CLAUDE.md").unlink()
    r = CliRunner().invoke(main, ["doctor", str(d), "--fix", "--yes"])
    assert r.exit_code == 0 and "failed" not in r.output, r.output
    assert (d / "CLAUDE.md").is_symlink()


def test_manifest_is_backed_up_before_rewrite(repo):
    init(repo)
    mf = repo / ".cl9/project.toml"
    m = Manifest.load(repo)
    m.id = 99  # mismatched with the index: the plan rewrites the manifest
    m.save(repo)
    before = mf.read_text()
    bdir = execute(repo, steps.plan(repo, Manifest.load(repo), steps.FIX_STEPS))
    assert bdir is not None and (bdir / ".cl9/project.toml").read_text() == before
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
    _, acts = plan(repo, name="demo", type="research")
    assert any(a.path == ".beads/" and a.kind == "skip" and "staged files" in a.note for a in acts)


def test_bd_init_skipped_when_its_integration_files_are_dirty(repo):
    (repo / "AGENTS.md").write_text("committed\n")
    commit_all(repo)
    (repo / "AGENTS.md").write_text("committed\nWIP\n")  # unstaged
    _, acts = plan(repo, name="demo", type="research")
    skip = [a for a in acts if a.path == ".beads/"]
    assert len(skip) == 1 and skip[0].kind == "skip" and "uncommitted changes (AGENTS.md)" in skip[0].note, skip
    assert (repo / "AGENTS.md").read_text().startswith("committed\nWIP\n")
    assert subprocess.run(["git", "-C", str(repo), "diff", "--quiet", "--", "AGENTS.md"], check=False).returncode == 1  # still uncommitted


def test_bd_init_note_says_it_creates_a_git_repo(tmp_path):
    d = tmp_path / "plain"
    d.mkdir()
    _, acts = plan(d, name="demo", type="research", storage="none")
    assert any(a.path == ".beads/" and a.kind == "run" and "creates a git repo" in a.note for a in acts)


def test_env_defaults_and_overrides(monkeypatch, tmp_path):
    from cl9 import env
    for v in ("CL9_HOME", "CL9_SKILL_HOME", "CL9_CLAUDE", "CL9_BIN"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert env.home() == tmp_path / ".cl9" and env.skill_home() == tmp_path
    assert env.claude_cmd(["claude", "--resume", "x"]) == ["claude", "--resume", "x"]
    assert env.cl9_bin() == [sys.executable, "-m", "cl9"]
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "h"))
    monkeypatch.setenv("CL9_SKILL_HOME", str(tmp_path / "s"))
    monkeypatch.setenv("CL9_CLAUDE", "/x/fake")
    monkeypatch.setenv("CL9_BIN", "/x/cl9")
    assert env.home() == tmp_path / "h" and env.skill_home() == tmp_path / "s"
    assert env.claude_cmd(["claude", "--resume", "x"]) == ["/x/fake", "--resume", "x"]
    assert env.cl9_bin() == ["/x/cl9"]


def test_skill_install_follows_skill_home(tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_SKILL_HOME", str(tmp_path / "s"))
    r = CliRunner().invoke(main, ["skill", "install"])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "s/.agents/skills/cl9/SKILL.md").is_file()
    assert (tmp_path / "s/.claude/skills/cl9").is_symlink()
    assert not (tmp_path / "home/.agents").exists()


def test_index_ids_uuid_lookup_and_no_reuse(tmp_path, monkeypatch):
    from cl9 import index
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "h"))
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    dirs = [real] + [tmp_path / n for n in ("b", "c")]
    idx = index.load()
    assert idx.projects == [] and idx.next_id == 1
    for i, d in enumerate(dirs):
        idx.register(f"u{i}", d)
    idx.save()
    idx = index.load()
    assert [e.id for e in idx.projects] == [1, 2, 3]
    assert idx.by_uuid("u1").path == str(dirs[1].resolve())
    assert idx.by_path(link).uuid == "u0"  # via a symlinked spelling
    assert idx.by_uuid("nope") is None and idx.by_uuid("") is None
    # remove entry 2 by editing the file: id 2 stays taken
    text = (tmp_path / "h/index.toml").read_text()
    head, _, rest = text.partition("[[project]]\nid = 2")
    (tmp_path / "h/index.toml").write_text(head + "[[project]]\nid = 3" + rest.split("[[project]]\nid = 3", 1)[1])
    idx = index.load()
    assert [e.id for e in idx.projects] == [1, 3]
    assert idx.register("u9", tmp_path / "d").id == 4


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
    assert any("migrations pending" in f.message for f in doctor.run(old))
    r = CliRunner().invoke(main, ["doctor", str(old), "--fix"])
    assert "plan only" in r.output and (old / ".cl9/project.toml").read_text() == STANDARD1
    fix(old)
    m = Manifest.load(old)
    assert (m.standard, m.id, m.parent_uuid) == (3, 2, Manifest.load(boss).uuid) and m.uuid
    assert index.load().by_uuid(m.uuid).path == str(old.resolve())
    text = (old / ".cl9/project.toml").read_text()
    assert text.replace(f'uuid = "{m.uuid}"\nid = 2\n', "").replace(f'\nparent_uuid = "{m.parent_uuid}"', "") \
        == STANDARD1.replace("standard = 1", "standard = 3") + '\n[storage]\nprovider = "none"\n'
    assert (old / "wiki/x.md").read_text() == "mine\n"
    before = (old / ".cl9/project.toml").read_text(), index.file().read_text()
    fix(old)  # second run: no migration, no second registration
    assert before == ((old / ".cl9/project.toml").read_text(), index.file().read_text())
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
    assert "tasks" not in {f.check for f in doctor.run(repo)}
    assert 'provider = "none"' in (repo / ".cl9/project.toml").read_text()
    assert not steps.plan(repo, m, [steps.beads_store, steps.beads_hooks])


def test_index_save_without_registered_roundtrips(isolated):
    index.file().parent.mkdir(parents=True, exist_ok=True)
    index.file().write_text('next_id = 2\n\n[[project]]\nid = 1\nuuid = "u1"\npath = "/x"\n')
    index.load().save()
    assert [e.uuid for e in index.load().projects] == ["u1"]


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
    for a in m0002.plan(tmp_path):
        a.apply()
    data = tomllib.loads((tmp_path / ".cl9/project.toml").read_text())
    assert data["uuid"] == "keep-me" and data["standard"] == 2 and data["id"] == index.load().by_uuid("keep-me").id


def test_resume_command_uses_cl9_claude(monkeypatch):
    m = Manifest(name="p", type="project")
    m.main.resume = ["claude", "--resume", "abc"]
    monkeypatch.setenv("CL9_CLAUDE", "/x/fake-claude")
    assert m.resume_command() == ["/x/fake-claude", "--resume", "abc"]
    assert 'resume = ["claude"' in m.to_toml()


def test_init_runs_cl9_bd(repo, monkeypatch):
    monkeypatch.setenv("CL9_BD", "/x/fake-bd")
    assert beads.init_cmd()[0] == "/x/fake-bd"
    _, acts = plan(repo, name="p", type="project")
    assert any(a.kind == "run" and a.note.startswith("/x/fake-bd init") for a in acts)


def set_labels(d, text):
    f = d / ".cl9/project.toml"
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
    assert (d["id"], d["name"], d["path"]) == (1, "demo", str(repo.resolve()))
    assert d["labels"] == {"type": "research", "status": "active"}
    monkeypatch.chdir(tmp_path)
    r = CliRunner().invoke(main, ["info"])
    assert r.exit_code != 0 and "not in a cl9 project" in r.output


def test_doctor_json(repo):
    init(repo)
    r = CliRunner().invoke(main, ["doctor", str(repo), "--json"])
    d = json.loads(r.output)
    assert d["result"] in ("ok", "info", "warn", "error")
    assert all(set(f) == {"severity", "check", "message", "fix"} for f in d["findings"])
    assert r.exit_code == (1 if d["result"] == "error" else 0)


def test_project_argv_wraps_in_direnv_only_with_envrc(tmp_path, monkeypatch):
    monkeypatch.setattr(env.shutil, "which", lambda name: "/bin/direnv")
    assert env.project_argv(tmp_path, ["ls", "-l"]) == ["ls", "-l"]
    (tmp_path / ".envrc").write_text("")
    assert env.project_argv(tmp_path, ["ls", "-l"]) == ["direnv", "exec", str(tmp_path), "ls", "-l"]
    monkeypatch.setattr(env.shutil, "which", lambda name: None)
    assert env.project_argv(tmp_path, ["ls"]) == ["ls"]


def test_run_exit_code_and_cwd(repo, monkeypatch, capfd):
    init(repo)
    (repo / "sub").mkdir()
    monkeypatch.chdir(repo / "sub")
    r = CliRunner().invoke(main, ["run", "--", "sh", "-c", "exit 3"])
    assert r.exit_code == 3
    r = CliRunner().invoke(main, ["run", "--", "pwd"])
    assert r.exit_code == 0 and capfd.readouterr().out.strip() == str(repo.resolve())


def test_broadcast_passes_arguments_unchanged(tmp_path, monkeypatch):
    make(tmp_path, "a")
    calls = []

    class Done:
        stdout = iter(["hi\n"])
        wait = lambda self: 0

    monkeypatch.setattr(broadcast, "run_one", lambda argv, root, merge, extra_env: calls.append(argv) or Done())
    r = CliRunner().invoke(main, ["broadcast", "--yes", "run", "--", "sh", "-c", "echo hi"])
    assert r.exit_code == 0 and "1 a| hi" in r.output
    assert calls == [[*env.cl9_bin(), "run", "--", "sh", "-c", "echo hi"]]


def test_command_tree_matches_broadcast_tables():
    def walk(cmd, path=()):
        for c in getattr(cmd, "commands", {}).values():
            yield (*path, c.name), c
            yield from walk(c, (*path, c.name))

    tree = {p: c for p, c in walk(main)}
    assert broadcast.READ_ONLY.keys() <= tree.keys() and broadcast.JSON <= tree.keys()
    for name, c in tree.items():
        if name in (("broadcast",), ("list",)):  # about all projects by themselves, not to be broadcast
            continue
        has_json = any("--json" in o.opts for o in c.params if isinstance(o, click.Option))
        assert has_json == (name in broadcast.JSON), name
        assert c.help, name


def test_activate_deactivate_keep_other_labels(repo, monkeypatch):
    init(repo)
    f = repo / ".cl9/project.toml"
    f.write_text(f.read_text() + "\n[labels]\nteam = \"x\"\n")
    monkeypatch.chdir(repo)
    assert CliRunner().invoke(main, ["activate"]).exit_code == 0
    assert Manifest.load(repo).labels == {"status": "active", "team": "x"}
    assert CliRunner().invoke(main, ["deactivate"]).exit_code == 0
    assert Manifest.load(repo).labels == {"status": "inactive", "team": "x"}
    assert "# cl9 project manifest" in f.read_text()
    assert list((repo / ".cl9/local/backups").glob("*/.cl9/project.toml"))
    assert list((repo / ".cl9/local/backups").glob("*/.cl9/project.toml"))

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
    p = repo / ".cl9/project.toml"
    p.write_text(OLD_MANIFEST)
    m = Manifest.load(repo)
    assert (m.screen_editor, m.screen_wrap) == ("", [])
    assert not m.problems()
    assert not [f for f in doctor.run(repo) if "screen" in f.message]
    m.save(repo)
    assert Manifest.load(repo).labels == {"team": "x"}


def test_wrong_wrap_type_is_reported_and_never_splatted(repo):
    init(repo)
    p = repo / ".cl9/project.toml"
    p.write_text(re.sub(r"(?m)^wrap = .*$", 'wrap = "caffeinate"', p.read_text()))
    m = Manifest.load(repo)
    assert m.screen_wrap == []
    assert any("screen.wrap" in x for x in m.problems())
    assert any("screen.wrap" in x.message for x in doctor.run(repo))
    assert "c" not in m.launch_argv(repo)


def test_launch_argv_scenarios(tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_CLAUDE", "/x/claude")
    monkeypatch.setattr(env.shutil, "which", lambda name: "/bin/direnv")
    m = Manifest(name="d", type="research", main=Main(session="abc", resume=["claude", "--resume", "abc", "--model", "S"]),
                 screen_wrap=["caffeinate", "-i"])
    assert m.launch_argv(tmp_path) == ["caffeinate", "-i", "/x/claude", "--resume", "abc", "--model", "S"]
    (tmp_path / ".envrc").write_text("")
    assert m.launch_argv(tmp_path) == ["caffeinate", "-i", "direnv", "exec", str(tmp_path),
                                       "/x/claude", "--resume", "abc", "--model", "S"]
    m.main.session, m.screen_wrap = "", []
    assert m.launch_argv(tmp_path) == ["direnv", "exec", str(tmp_path), "/x/claude"]
    monkeypatch.setattr(env.shutil, "which", lambda name: None)
    assert m.launch_argv(tmp_path) == ["/x/claude"]
    monkeypatch.delenv("CL9_CLAUDE")
    assert m.launch_argv(tmp_path) == ["claude"]
    assert m.editor_argv(tmp_path) == []
    m.screen_editor = "nvim ."
    assert m.editor_argv(tmp_path) == ["sh", "-c", "nvim ."]
    monkeypatch.setattr(env.shutil, "which", lambda name: "/bin/direnv")
    assert m.editor_argv(tmp_path) == ["direnv", "exec", str(tmp_path), "sh", "-c", "nvim ."]


def test_tombstones_in_index(tmp_path):
    a = make(tmp_path, "a")
    kid = make(tmp_path, "kid", parent="a")
    uuid = Manifest.load(a).uuid
    idx = index.load()
    idx.by_uuid(uuid).removed = "2026-01-01T00:00:00+00:00"
    idx.save()
    idx = index.load()
    assert idx.projects[0].removed and not idx.projects[1].removed and idx.next_id == 3
    assert "removed" not in (index.file().read_text().split("[[project]]")[2])  # omitted when empty
    assert idx.by_uuid(uuid) is None and idx.by_path(a) is None
    assert [e.id for e, _ in projects.registered()] == [2]
    assert projects.parent_entry(Manifest.load(kid), projects.registered())[0] is None
    assert projects.identity_state(a.resolve(), Manifest.load(a), idx)[0] == "unregistered"
    fix(a)  # the returning folder gets a new id; entry 1 stays tombstoned
    idx = index.load()
    assert idx.by_uuid(uuid).id == 3 and idx.projects[0].removed and idx.next_id == 4


def test_global_doctor(tmp_path):
    a = make(tmp_path, "a")
    b = make(tmp_path, "b")
    make(tmp_path / "x", "c")
    make(tmp_path / "y", "c")  # duplicate name: warning only
    r = CliRunner().invoke(main, ["global", "doctor"])
    assert r.exit_code == 0 and "warn" in r.output
    shutil.rmtree(a)
    (b / ".cl9/project.toml").unlink()
    r = CliRunner().invoke(main, ["global", "doctor", "--fix"])
    assert r.exit_code == 1 and "tombstone" in r.output and "removed" not in index.file().read_text()
    assert not (env.home() / "backups").exists()
    r = CliRunner().invoke(main, ["global", "doctor", "--fix", "--yes"])
    assert r.exit_code == 0, r.output
    (backup,) = (env.home() / "backups").iterdir()
    assert "removed" not in (backup / "index.toml").read_text()
    assert [e.id for e in index.load().projects if e.removed] == [1, 2]
    r = CliRunner().invoke(main, ["global", "doctor", "--fix", "--yes"])
    assert r.exit_code == 0 and len(list((env.home() / "backups").iterdir())) == 1
    assert "removed" in CliRunner().invoke(main, ["list", "--all"]).output
    with pytest.raises(click.ClickException, match="unknown project id: 1"):
        broadcast.select([1], None)
    assert [t.id for t in broadcast.select([], None)] == [3, 4]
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
                         ("Notification", "blocked"), ("SessionEnd", "ended")]:
        assert run_hook(repo, event).returncode == 0
        rec = read_pid(repo)
        assert list(rec) == ["session", "pid", "started", "terminal", "state", "since"]
        assert rec["started"] == status.started_of(os.getpid())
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
    pid_file(repo).write_text(f"session=s1\npid={os.getpid()}\nstarted={status.started_of(os.getpid())}\n"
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
        write_rec(repo, sleeper.pid, status.started_of(sleeper.pid))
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
        # no usable start time on record: a live pid still holds the file (the ps-prints-nothing case in
        # Python is test_running_check_unreadable_start_time_counts_as_running; the hook cannot fake ps without PATH)
        write_rec(repo, sleeper.pid, "")
        before = pid_file(repo).read_text()
        hook(repo, "Stop")
        assert pid_file(repo).read_text() == before
        # an ended record does not hold it, even with a live pid and matching start time
        write_rec(repo, sleeper.pid, status.started_of(sleeper.pid), state="ended")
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


def test_hook_manifest_line_match_tolerates_whitespace(repo):
    init(repo)
    f = repo / ".cl9/project.toml"
    f.write_text(f.read_text().replace('session = ""', '  session\t=\t"s1"  # who'))
    hook(repo, "Stop")
    assert read_pid(repo)["session"] == "s1"


def test_hook_notification_blocks_only_for_questions(repo):
    init(repo, session="s1")
    pid_file(repo).write_text(f"session=s1\npid={os.getpid()}\nstarted={status.started_of(os.getpid())}\n"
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
        assert status.master_pid(repo, m) is None  # no file
        started = status.started_of(sleeper.pid)
        assert started
        write_rec(repo, sleeper.pid, started)
        rec = status.master_pid(repo, m)
        assert rec and (rec.pid, rec.terminal, rec.state, rec.started) == (sleeper.pid, "tmux:%1", "idle", started)
        write_rec(repo, sleeper.pid, "Thu Jan  1 00:00:00 2000")
        assert status.master_pid(repo, m) is None  # alive, other start time: pid reuse, even by the same program
        write_rec(repo, sleeper.pid, started, state="ended")
        assert status.master_pid(repo, m) is None  # session left inside a live process
        write_rec(repo, sleeper.pid, started, session="other")
        assert status.master_pid(repo, m) is None  # the file names another session
        write_rec(repo, sleeper.pid, started)
        sleeper.kill()
        sleeper.wait()
        assert status.master_pid(repo, m) is None  # dead
    finally:
        sleeper.kill()
    pid_file(repo).write_text("garbage")
    assert status.read_master_pid(repo) is None


def test_running_check_unreadable_start_time_counts_as_running(repo, monkeypatch):
    m, _ = init(repo, session="s1")
    sleeper = subprocess.Popen(["sleep", "30"])
    try:
        write_rec(repo, sleeper.pid, "Thu Jan  1 00:00:00 2000")
        monkeypatch.setattr(status, "started_of", lambda pid: "")
        assert status.master_pid(repo, m) is not None
        with monkeypatch.context() as mp:
            mp.setattr(status.os, "kill", lambda pid, sig: (_ for _ in ()).throw(PermissionError()))
            assert status.master_pid(repo, m) is not None  # EPERM: alive
    finally:
        sleeper.kill()
        sleeper.wait()


def test_info_master_state(repo, monkeypatch):
    monkeypatch.chdir(repo)
    init(repo)
    d = json.loads(CliRunner().invoke(main, ["info", "--json"]).output)
    assert d["master"] == {"session": None, "state": None, "since": None, "pid": None, "terminal": None}
    assert "master -" in CliRunner().invoke(main, ["info"]).output
    (repo / ".cl9/project.toml").write_text((repo / ".cl9/project.toml").read_text().replace('session = ""', 'session = "s1"'))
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
    with pytest.raises(status.SettingsError):
        status.command(bad)


def start_manifest(manager):
    return Manifest(name="p", type="research", uuid="U-1", id=7, screen_manager=manager,
                    main=Main(session="S", resume=["claude", "--resume", "S"]))


def test_screen_adapter_selection():
    from cl9 import screen
    assert isinstance(screen.adapter(start_manifest("tmux")), screen.Tmux)
    assert isinstance(screen.adapter(start_manifest("herdr")), screen.Herdr)
    assert screen.adapter(start_manifest("none")) is None
    assert screen.adapter(start_manifest("bogus")) is None


def test_tmux_argv(tmp_path, monkeypatch):
    from cl9 import screen
    m = start_manifest("tmux")
    monkeypatch.setenv("CL9_TMUX", "sock")
    monkeypatch.setenv("CL9_CLAUDE", "/x/fake")
    t = screen.Tmux()
    assert t.start_argv(m, tmp_path) == ["tmux", "-f", "/dev/null", "-L", "sock", "new-session", "-d", "-s", "cl9-7", "-c", str(tmp_path),
                                         "--", "/x/fake", "--resume", "S"]
    assert not hasattr(t, "running")
    pre = ["tmux", "-f", "/dev/null", "-L", "sock"]
    assert t.send_argvs("%3") == [
        [*pre, "load-buffer", "-b", f"cl9-send-{os.getpid()}", "-"], [*pre, "paste-buffer", "-b", f"cl9-send-{os.getpid()}", "-p", "-d", "-t", "%3"],
        [*pre, "send-keys", "-t", "%3", "Enter"]]
    assert t.send_argvs("%4")[0][-2] == f"cl9-send-{os.getpid()}"  # per sending process, whatever the pane
    monkeypatch.delenv("CL9_TMUX")
    assert screen.Tmux.argv("ls") == ["tmux", "-f", "/dev/null", "ls"]  # unset: the default server
    monkeypatch.delenv("CL9_TMUX_CONF")
    assert screen.Tmux.argv("ls") == ["tmux", "ls"]


def test_herdr_argv(tmp_path, monkeypatch):
    from cl9 import screen
    m = start_manifest("herdr")
    monkeypatch.setenv("CL9_HC", "/x/hc")
    monkeypatch.setenv("CL9_CLAUDE", "/x/fake")
    h = screen.Herdr()
    assert h.start_argv(m, tmp_path) == ["/x/hc", "run", "--bg", "--no-parent", "--outlive-parent", "--keep", "--name",
                                         "cl9-7", "--cwd", str(tmp_path), "--label", "cl9.project=U-1", "--label",
                                         "herdr.space=p", "--label", "herdr.tab=p-master", "--",
                                         "/x/fake", "--resume", "S"]
    assert h.start_argv(m, tmp_path, ["/x/fake", "--session-id", "N"])[-3:] == ["/x/fake", "--session-id", "N"]
    m.screen_space = "work"
    assert h.start_argv(m, tmp_path)[12:16] == ["--label", "herdr.space=work", "--label", "herdr.tab=work-master"]
    m.screen_space, m.name = "", "HeinrichHartmann.com"
    assert h.start_argv(m, tmp_path)[12:16] == ["--label", "herdr.space=heinrichhartmann-com", "--label",
                                                "herdr.tab=heinrichhartmann-com-master"]
    assert not hasattr(h, "running")
    assert h.send_argv("t9", "a\nb") == ["/x/hc", "send", "t9", "a\nb"]


def test_terminal_adapter_selection():
    from cl9 import screen
    t, ident = screen.for_terminal("tmux:%3")
    assert isinstance(t, screen.Tmux) and ident == "%3"
    h, ident = screen.for_terminal("herdr:t9")
    assert isinstance(h, screen.Herdr) and ident == "t9"
    assert screen.for_terminal("-") is None and screen.for_terminal("zellij:1") is None and screen.for_terminal("tmux:") is None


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


def test_broadcast_tables_by_tuple():
    assert broadcast.table_key(["msg", "ls"]) == ("msg", "ls") and broadcast.table_key(["msg", "reply", "x"]) == ("msg",)
    assert broadcast.read_only(["info"]) and broadcast.read_only(["msg", "show", "x"])
    assert not broadcast.read_only(["doctor", "--fix"]) and not broadcast.read_only(["msg", "reply", "x"])
    assert not broadcast.read_only(["send", "hi"])


class FakeScreen:
    def __init__(self):
        self.sent, self.fail = [], None

    def send(self, terminal, text):
        if self.fail is not None:
            raise self.fail
        self.sent.append((terminal, text))


def test_send_guard_clause_and_files(repo, monkeypatch):
    from cl9 import screen
    init(repo, name="demo", type="research", session="S", screen_manager="tmux")
    monkeypatch.chdir(repo)
    monkeypatch.setenv("CL9_MSG_ID", "m1")
    fake = FakeScreen()
    live = subprocess.Popen(["sleep", "30"])
    monkeypatch.setattr(screen, "for_terminal", lambda t: (fake, "%1") if t.startswith("tmux:") else None)

    def record(state, terminal="tmux:%1"):
        pid_file(repo).write_text(f"session=S\npid={live.pid}\nterminal={terminal}\nstate={state}\nsince=x\n")

    def run(*a, input=None):
        return CliRunner().invoke(main, list(a), input=input)

    try:
        assert run("send", "\n\n").exit_code != 0 and fake.sent == []
        assert "master not running; `cl9 start`" in run("send", "x").output
        record("idle", terminal="-")
        assert "master not in a screen manager" in run("send", "x").output
        record("working")
        r = run("send", "x")
        assert r.exit_code != 0 and "working" in r.output and fake.sent == [] and not (repo / ".cl9/msgs/m1.sent").exists()
        record("started")
        r = run("send", "--force", "line1\nline2 \t\n\n")
        assert r.exit_code == 0 and r.output.strip() == "m1"
        assert fake.sent == [("%1", "line1\nline2 (reply with `cl9 msg reply m1`)")]
        assert (repo / ".cl9/msgs/m1.sent").read_text().endswith("---\nline1\nline2\n")
        assert json.loads(run("msg", "show", "m1", "--json").output) == {
            "msg": "m1", "sent": True, "replied": False, "status": None, "reply": None}
        n = len(fake.sent)
        r = run("send", "--force", "again")
        assert r.exit_code != 0 and "already sent" in r.output and len(fake.sent) == n
        monkeypatch.setenv("CL9_MSG_ID", "m2")
        fake.fail = screen.ScreenError("step 1", reached=False)
        assert run("send", "--force", "x").exit_code != 0 and not (repo / ".cl9/msgs/m2.sent").exists()
        fake.fail = screen.ScreenError("step 3", reached=True)
        r = run("send", "--force", "x")
        assert r.exit_code != 0 and "delivery uncertain" in r.output and (repo / ".cl9/msgs/m2.sent").exists()
        assert run("msg", "reply", "nope").exit_code != 0 and run("msg", "reply", "../x").exit_code != 0
        assert not (repo / ".cl9/msgs/nope.reply.md").exists()
        assert run("msg", "reply", "m1", "--status", "partial", input="hello\n").exit_code == 0
        s = json.loads(run("msg", "show", "m1", "--json").output)
        assert (s["replied"], s["status"], s["reply"]) == (True, "partial", "hello")
        assert json.loads(run("msg", "ls", "--json").output)[0]["replied"] is True
    finally:
        live.kill()
        live.wait()


def test_nested_git_repo_is_not_dirt(repo):
    from cl9.gitstate import GitState
    init(repo)
    commit_all(repo)
    (repo / "vendor").mkdir()
    (repo / "vendor" / "keep.txt").write_text("k\n")  # tracked parent: nested repo is listed on its own
    commit_all(repo)
    nested = repo / "vendor" / "lib"
    nested.mkdir()
    subprocess.run(["git", "init", "-q", str(nested)], check=True)
    (nested / "f.txt").write_text("x\n")
    assert GitState.read(repo).dirty == 0
    assert not any("uncommitted" in f.message for f in doctor.check_git(repo, Manifest.load(repo), GitState.read(repo)))
    (repo / "stray.txt").write_text("x\n")  # ordinary untracked file still counts
    assert GitState.read(repo).dirty == 1


def test_nested_git_dir_file_and_odd_names(repo):
    from cl9.gitstate import GitState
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
    assert GitState.dirt(repo) == []
    (repo / "a.txt").write_text("x\n")
    (repo / "b.txt").write_text("x\n")
    assert len(GitState.dirt(repo)) == 2
