import json
import tomllib


def gh(sandbox, name):
    return json.loads((sandbox.github / f"{name}.json").read_text())


def calls(sandbox):
    f = sandbox.github / "calls"
    return f.read_text().splitlines() if f.exists() else []


def new(sandbox, name, *args):
    p = sandbox.projects / name
    p.mkdir()
    sandbox.cl9("init", p, "-t", "project", "--tasks-provider", "none", *args)
    return p


def test_init_on_github_then_visibility_and_pages_from_the_manifest(sandbox):
    p = sandbox.projects / "game"
    p.mkdir()
    out = sandbox.cl9("init", p, "-t", "project", "--storage", "github").stdout  # with beads: bd's commit is pushed
    assert "create private repo game" in out
    assert gh(sandbox, "game") == {"full_name": "me/game", "visibility": "private", "has_pages": False}
    assert sandbox.git(p, "status", "-sb").stdout.startswith("## ") and "origin/" in sandbox.git(p, "status", "-sb").stdout
    m = p / ".cl9/project.toml"
    assert tomllib.loads(m.read_text())["storage"] == {"provider": "github", "visibility": "private", "pages": False}
    assert "managed with `gh`" in (p / ".cl9/AGENTS.md").read_text()
    assert "nothing to fix" in sandbox.cl9("doctor", p, "--fix").stdout

    m.write_text(m.read_text().replace('visibility = "private"', 'visibility = "public"').replace("pages = false", "pages = true"))
    assert "game is private, the manifest says public" in sandbox.cl9("doctor", p, check=False).stdout
    sandbox.cl9("doctor", p, "--fix", "--yes", check=False)
    assert gh(sandbox, "game") == {"full_name": "me/game", "visibility": "public", "has_pages": True}


def test_default_is_git_and_none_makes_no_repo(sandbox):
    a, b = new(sandbox, "a"), new(sandbox, "b", "--storage", "none")
    assert (a / ".git").is_dir() and not (b / ".git").exists()
    assert "local only" in sandbox.cl9("doctor", a, check=False).stdout
    assert " git " not in sandbox.cl9("doctor", b, check=False).stdout
    assert calls(sandbox) == []


def test_doctor_fix_puts_a_declared_project_on_github(sandbox):
    p = sandbox.project("late")
    m = p / ".cl9/project.toml"
    m.write_text(m.read_text().replace('provider = "git"', 'provider = "github"'))
    assert "not on GitHub" in sandbox.cl9("doctor", p, check=False).stdout
    sandbox.cl9("doctor", p, "--fix", "--yes", check=False)
    assert gh(sandbox, "late")["visibility"] == "private"
    assert sandbox.run(["git", "-C", sandbox.github / "late.git", "log", "--oneline", "--all"]).stdout.count("\n") == 2


def test_migration_records_what_is_there_and_changes_nothing_on_github(sandbox):
    local, pub = sandbox.project("local"), sandbox.project("pub")
    sandbox.run([sandbox.env["CL9_GH"], "repo", "create", "pub", "--public", "--source", pub, "--remote", "origin", "--push"])
    for p in (local, pub):
        m = p / ".cl9/project.toml"
        m.write_text(m.read_text().split("\n[storage]")[0].replace("standard = 3", "standard = 2"))
    before = len(calls(sandbox))
    sandbox.cl9("broadcast", "--yes", "--keep-going", "doctor", "--fix", "--yes", check=False)
    found = [tomllib.loads((p / ".cl9/project.toml").read_text()) for p in (local, pub)]
    assert [(d["standard"], d["storage"]) for d in found] == [(3, {"provider": "git"}), (3, {"provider": "github"})]
    assert set(calls(sandbox)[before:]) == {"api repos/me/pub"}  # read only
    assert gh(sandbox, "pub")["visibility"] == "public"


def test_github_unreachable_changes_nothing(sandbox):
    p = new(sandbox, "x", "--storage", "github")
    broken = {"CL9_GH": "/nonexistent/gh"}
    assert "could not check" in sandbox.cl9("doctor", p, check=False, env=broken).stdout
    assert "skip" in sandbox.cl9("doctor", p, "--fix", "--yes", check=False, env=broken).stdout
