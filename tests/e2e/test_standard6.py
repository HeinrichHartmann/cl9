"""Standard 6: `cl9.toml` is the manifest and the one project marker (ADR 0030), and the migration to it."""

import json
import shutil
import stat
import tomllib

import pytest

from cl9.migrations import m0006

SECRETS = ("RESTIC_PASSWORD", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
PARENT = "11111111-2222-3333-4444-555555555555"
BACKUP = """
[backup]
provider = "restic"      # none | restic; `cl9 backup`
location = "/srv/backups"
exclude = ["trash"]
"""


def manifest5(uuid, tasks='provider = "none"', more="", parent_uuid=""):
    return f"""# cl9 project manifest (see `cl9 doctor`)
standard = 5
uuid = "{uuid}"             # identity, never changes
name = "old"
type = "development"            # development | project
parent = ""             # advisory: who this project reports to
parent_uuid = "{parent_uuid}"

[agent]
provider = "claude"          # claude | opencode
args = []

[tasks]
{tasks}

[storage]
provider = "git"         # github | git | none

[secrets]
provider = "envdir"      # none | envdir; envdir: one file each in secrets/
{more}"""


def standard5(sandbox, **put):
    """A project as standard 5 left it: registered, its manifest in `.cl9/`, committed otherwise."""
    p = sandbox.project("old")
    uuid = tomllib.loads((p / "cl9.toml").read_text())["metadata"]["uuid"]
    (p / ".cl9/project.toml").write_text(manifest5(uuid, **put))
    (p / "cl9.toml").unlink()
    sandbox.git(p, "add", "-A")
    sandbox.git(p, "commit", "-q", "-m", "as standard 5", "--allow-empty")
    return p


def give_secrets(p, prefix="BACKUP_"):
    (p / "secrets").mkdir(exist_ok=True)
    (p / "secrets/.gitignore").write_text("*\n")
    for name in SECRETS:
        (p / "secrets" / f"{prefix}{name}").write_text(f"value of {name}")
        (p / "secrets" / f"{prefix}{name}").chmod(0o400)


def everything(folder):
    return {f.relative_to(folder).as_posix(): f.read_bytes() for f in folder.rglob("*")
            if f.is_file() and ".git" not in f.relative_to(folder).parts}


def state(p):
    return json.loads((p / ".cl9/state.json").read_text())


def test_a_project_with_everything(sandbox):
    p = standard5(sandbox, tasks='provider = "todoist"\nproject = "123"      # id of the project there', more=BACKUP,
                  parent_uuid=PARENT)
    give_secrets(p)
    for name in ("trash/x", "sub/trash/kept"):
        (p / name).parent.mkdir(parents=True, exist_ok=True)
        (p / name).write_text(name)
    (p / ".cl9/state.json").write_text(json.dumps({"agent": {"session": "S"}, "other": 1}))
    before = (p / ".cl9/project.toml").read_text()

    r = sandbox.cl9("doctor", cwd=p, check=False)
    assert "standard 5 < 7" in r.stdout and "cl9.toml missing" not in r.stdout and "Todoist project" not in r.stdout
    r = sandbox.cl9("activate", cwd=p, check=False)
    assert r.returncode == 1 and "cl9 doctor --fix" in r.stderr
    assert (p / ".cl9/project.toml").read_text() == before

    r = sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert "moved from `exclude` to .resticignore: trash" in r.stdout
    assert "`trash` now leaves out more than trash in the project's folder, also: sub/trash; " in r.stderr, r.stderr
    text = (p / "cl9.toml").read_text()
    data = tomllib.loads(text)
    assert not (p / ".cl9/project.toml").exists() and data["apiVersion"] == "cl9/v7" and "parent_uuid" not in text
    assert data["spec"]["snapshot"] == {"provider": "restic", "location": "/srv/backups"} and "backup" not in data
    assert (p / ".resticignore").read_text().splitlines()[1:] == ["trash"]
    assert data["spec"]["tasks"] == {"provider": "todoist"} and "# identity, never changes" in text
    assert state(p) == {"agent": {"session": "S"}, "other": 1, "tasks": {"project": "123"}, "parent_uuid": PARENT}
    for name in SECRETS:
        f = p / "secrets" / f"SNAPSHOT_{name}"
        assert f.read_text() == f"value of {name}" and stat.S_IMODE(f.stat().st_mode) == 0o400
        assert not (p / "secrets" / f"BACKUP_{name}").exists()
    listed = sandbox.cl9("secrets", "list", cwd=p).stdout.split()
    assert sorted(listed) == sorted(f"SNAPSHOT_{n}" for n in SECRETS)
    assert [f.read_text() for f in p.glob(".cl9/local/backups/*/.cl9/project.toml")] == [before]

    after = everything(p)
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert {k: v for k, v in everything(p).items() if k != ".cl9/local/snapshot.json"} == after


def test_a_project_with_nothing_to_carry_and_the_commit(sandbox):
    p = standard5(sandbox)
    r = sandbox.cl9("doctor", "--fix", cwd=p)
    assert "cl9.toml is not committed" in r.stdout
    assert (data := tomllib.loads((p / "cl9.toml").read_text()))["apiVersion"] == "cl9/v7" and "snapshot" not in data["spec"]
    assert "tasks" not in state(p) and "parent_uuid" not in state(p)
    sandbox.git(p, "add", "cl9.toml")
    sandbox.git(p, "commit", "-q", "-m", "manifest")
    assert "cl9.toml is not committed" not in sandbox.cl9("doctor", cwd=p).stdout

    (p / ".gitignore").write_text((p / ".gitignore").read_text() + "cl9.toml\n")
    sandbox.git(p, "rm", "-q", "--cached", "cl9.toml")
    assert "cl9.toml is ignored by git" in sandbox.cl9("doctor", cwd=p, check=False).stdout


def test_the_migration_goes_on_after_a_failure(sandbox):
    """Stopped just before the move: the text is new, the place old."""
    p = standard5(sandbox, more=BACKUP)
    give_secrets(p, "SNAPSHOT_")
    old = p / ".cl9/project.toml"
    old.write_text(old.read_text().replace("standard = 5", "standard = 6").replace("[backup]", "[snapshot]"))
    assert "standard 5 < 7" in sandbox.cl9("doctor", cwd=p, check=False).stdout
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert not old.exists() and tomllib.loads((p / "cl9.toml").read_text())["spec"]["snapshot"]["location"] == "/srv/backups"
    text = (p / "cl9.toml").read_text()
    sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert (p / "cl9.toml").read_text() == text and not old.exists()


@pytest.mark.parametrize("what", ["manifests", "secrets"])
def test_both_names_are_refused(sandbox, what):
    p = standard5(sandbox, more=BACKUP)
    if what == "manifests":
        (p / "cl9.toml").write_text((p / ".cl9/project.toml").read_text())
        said = "has both cl9.toml and .cl9/project.toml"
    else:
        give_secrets(p)
        give_secrets(p, "SNAPSHOT_")
        said = "both the old and the new name"
    before = everything(p)
    r = sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert r.returncode == 1 and said in r.stdout + r.stderr
    assert {k: v for k, v in everything(p).items() if not k.startswith(".cl9/local/")} == before


def test_init_on_an_older_project_is_refused(sandbox):
    p = standard5(sandbox)
    r = sandbox.cl9("init", p, "-t", "development", check=False)
    assert r.returncode == 1 and "already a cl9 project" in r.stderr and not (p / "cl9.toml").exists()


def test_a_clone_is_set_up_from_its_manifest(sandbox):
    p = sandbox.project("origin")
    clone = sandbox.projects / "clone"
    sandbox.run(["git", "clone", "-q", p, clone])
    shutil.rmtree(p)
    sandbox.cl9("doctor", "--fix", cwd=clone, check=False)
    sandbox.cl9("registry", "import", ".", "--yes", cwd=clone)
    assert (clone / ".cl9/AGENTS.md").is_file() and str(clone.resolve()) in sandbox.cl9("registry", "list", "--json").stdout


def around(sandbox, where):
    """A folder with a project in `where` below it."""
    outer = sandbox.projects / "outer"
    inner = outer / where
    inner.mkdir(parents=True)
    sandbox.cl9("init", inner, "-t", "development", "--tasks", "none")
    return outer, inner


def test_init_around_a_project_is_refused(sandbox):
    outer, inner = around(sandbox, "deep/inner")
    sandbox.env["CL9_HOME"] = str(sandbox.root / "another-home")  # found without the registry too
    before = everything(outer), sorted(outer.rglob("*"))
    for extra in ((), ("--dry-run",), ("--storage", "none")):
        r = sandbox.cl9("init", outer, "-t", "development", *extra, check=False)
        assert r.returncode == 1 and f"nested cl9 projects are not supported: {inner.resolve()} is a cl9 project" in r.stderr
    assert (everything(outer), sorted(outer.rglob("*"))) == before


def test_what_is_ignored_or_rebuilt_is_not_looked_into(sandbox):
    outer = sandbox.projects / "outer"
    for where in ("node_modules/pkg", ".venv/pkg", "vendor/pkg"):
        (outer / where).mkdir(parents=True)
        (outer / where / "cl9.toml").write_text("")
    sandbox.git(outer, "init", "-q")
    (outer / ".gitignore").write_text("vendor/\n")
    sandbox.cl9("init", outer, "-t", "development", "--tasks", "none")
    assert "nested" not in sandbox.cl9("doctor", cwd=outer, check=False).stdout


def test_a_registered_project_counts_wherever_it_is(sandbox):
    outer = sandbox.projects / "outer"
    (outer / "vendor").mkdir(parents=True)
    sandbox.git(outer, "init", "-q")
    (outer / ".gitignore").write_text("vendor/\n")
    sandbox.cl9("init", outer / "vendor", "-t", "development", "--tasks", "none")
    r = sandbox.cl9("init", outer, "-t", "development", check=False)
    assert r.returncode == 1 and "nested cl9 projects are not supported" in r.stderr and not (outer / "cl9.toml").exists()


def test_doctor_reports_a_project_around_another(sandbox):
    outer = sandbox.projects / "outer"
    outer.mkdir()
    sandbox.cl9("init", outer, "-t", "development", "--tasks", "none")
    (outer / "inner").mkdir()
    (outer / "inner/cl9.toml").write_text("")
    before = everything(outer)
    r = sandbox.cl9("doctor", "--fix", cwd=outer, check=False)
    assert r.returncode == 1 and "nested cl9 projects are not supported" in r.stdout
    assert everything(outer) == before
    assert "nested" not in sandbox.cl9("doctor", cwd=outer, check=False).stdout  # plain doctor does not walk the tree


def test_doctor_reports_a_registered_project_inside(sandbox):
    outer = sandbox.projects / "outer"
    outer.mkdir()
    sandbox.cl9("init", outer, "-t", "development", "--tasks", "none")
    other = sandbox.project("other")
    shutil.move(other, outer / "moved")
    index = sandbox.cl9_home / "index.toml"
    index.write_text(index.read_text().replace(str(other.resolve()), str((outer / "moved").resolve())))
    r = sandbox.cl9("doctor", cwd=outer, check=False)
    assert r.returncode == 1 and "nested cl9 projects are not supported" in r.stdout


def test_a_worktree_of_the_project_is_no_project_inside_it(sandbox):
    p = sandbox.project("main")
    sandbox.git(p, "worktree", "add", "-q", "--detach", p / "trees/one")
    assert (p / "trees/one/cl9.toml").is_file()
    assert "nested" not in sandbox.cl9("doctor", cwd=p, check=False).stdout


def test_a_command_in_a_worktree_acts_on_the_project(sandbox):
    p = sandbox.project("main", tasks_provider="beads")
    tree = p / ".claude/worktrees/x"
    sandbox.git(p, "worktree", "add", "-q", "--detach", tree)
    assert (tree / "cl9.toml").is_file()
    (p / ".beads/list.json").write_text('[{"id": "main-1", "title": "seen from the worktree", "status": "open"}]')  # not committed
    assert "seen from the worktree" in sandbox.cl9("task", "list", cwd=tree).stdout
    info = json.loads(sandbox.cl9("info", "--json", cwd=tree).stdout)
    assert info["path"] == str(p.resolve())
    r = sandbox.cl9("doctor", cwd=tree, check=False)
    assert r.stdout.splitlines()[0] == str(p.resolve()) and "nested" not in r.stdout
    r = sandbox.cl9("init", tree, "-t", "development", check=False)
    assert r.returncode == 1 and "is a git worktree" in r.stderr
    assert not (tree / ".cl9").exists()


def test_a_submodule_is_still_a_project(sandbox):
    sub = sandbox.projects / "sub"
    (sub / ".git").parent.mkdir()
    (sub / ".git").write_text("gitdir: ../main/.git/modules/sub\n")
    (sub / "cl9.toml").write_text("")
    r = sandbox.cl9("init", sandbox.projects, "-t", "development", check=False)
    assert r.returncode == 1 and f"{sub.resolve()} is a cl9 project" in r.stderr


def test_a_cache_folder_is_not_walked_into(sandbox):
    outer = sandbox.projects / "outer"  # no git: nothing is ignored
    for where in (".cache", "target", "dist", ".tox", ".terraform"):
        (outer / where / "a/b/c").mkdir(parents=True)
        (outer / where / "a/b/c/cl9.toml").write_text("")
    sandbox.cl9("init", outer, "-t", "development", "--tasks", "none")


@pytest.mark.parametrize("written", ['exclude = ["trash/", "a]b", "trash"]  # ["no"]', 'exclude = [\n  "trash",  # ]\n  \'a]b\',\n]'])
def test_the_excludes_move_into_resticignore_once(tmp_path, written):
    (tmp_path / ".cl9").mkdir()
    (tmp_path / ".cl9/project.toml").write_text(f'standard = 5\nname = "p"\n\n[backup]\nprovider = "restic"\n{written}\nlocation = "/srv/b"\n')
    (tmp_path / ".resticignore").write_text("trash\n!dist\n")
    m0006.run(tmp_path)
    assert tomllib.loads((tmp_path / "cl9.toml").read_text())["snapshot"] == {"provider": "restic", "location": "/srv/b"}
    assert (tmp_path / ".resticignore").read_text() == "trash\na]b\n!dist\n"


def test_the_move_warns_where_a_line_now_matches_deeper(tmp_path, capsys):
    (tmp_path / ".cl9").mkdir()
    excluded = '["trash", "web/out", "*.log", "tmp", "gone"]'
    (tmp_path / ".cl9/project.toml").write_text(f'standard = 5\nname = "p"\n\n[backup]\nprovider = "restic"\nexclude = {excluded}\n')
    (tmp_path / ".resticignore").write_text("!keep/tmp\n")
    for name in ("trash/trash/x", "sub/trash/kept", "web/out/a", "apps/web/out/b", "a.log", "deep/er/b.log", "tmp/t", "keep/tmp/t",
                 ".git/trash/x", ".cl9/local/trash/x", "lib/gone"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(name)
    m0006.run(tmp_path)
    said = capsys.readouterr()
    assert [ln.rsplit(": ", 1)[1] for ln in said.out.splitlines()] == ["trash", "web/out", "*.log", "tmp", "gone"]
    warned = {ln.split("`")[1]: ln.split("also: ")[1].split(";")[0] for ln in said.err.splitlines()}
    assert warned == {"trash": "sub/trash", "web/out": "apps/web/out", "*.log": "deep/er/b.log", "gone": "lib/gone"}


@pytest.mark.parametrize(("section", "kept"), [
    ('[isolation]\nprovider = "none"      # none | nono | unix-user\n', False),
    ('[isolation]\nprovider = "none"\npreset = "project"\n\n', False),
    ('[isolation]\nprovider = "nono"\n', True),
    ('[isolation]\nprovider = "unix-user"\n', True)])
@pytest.mark.parametrize("last", [False, True])
def test_isolation_none_is_no_longer_declared(tmp_path, capsys, section, kept, last):
    (tmp_path / ".cl9").mkdir()
    head, tail = 'standard = 5\nname = "p"\n\n', '# about the agent\n[agent]\nprovider = "claude"\n'
    (tmp_path / ".cl9/project.toml").write_text(head + (tail + "\n" + section.rstrip("\n") if last else section + tail))
    m0006.run(tmp_path)
    text = (tmp_path / "cl9.toml").read_text()
    assert ("isolation" in tomllib.loads(text)) is kept and "# about the agent\n[agent]" in text
    said = capsys.readouterr().out.splitlines()
    assert said == ([] if kept else ['  p: removed [isolation] provider = "none" from the manifest: this node\'s default applies'])
