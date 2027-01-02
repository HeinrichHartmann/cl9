import json
import tomllib


def gh(sandbox, name):
    return json.loads((sandbox.github / f"{name}.json").read_text())


def calls(sandbox):
    f = sandbox.github / "calls"
    return f.read_text().splitlines() if f.exists() else []


def fixes_nothing(sandbox, p):
    """`--fix` prints what it does, then what is left: here only the latter."""
    return sandbox.cl9("doctor", p, "--fix", check=False).stdout == sandbox.cl9("doctor", p, check=False).stdout


def new(sandbox, name, *args):
    p = sandbox.projects / name
    p.mkdir()
    sandbox.cl9("init", p, "-t", "project", "--tasks", "none", *args)
    return p


def test_init_on_github_then_visibility_and_pages_from_the_manifest(sandbox):
    p = sandbox.projects / "game"
    p.mkdir()
    out = sandbox.cl9("init", p, "-t", "project", "--storage", "github", "--tasks", "beads").stdout  # with beads: bd's commit is pushed
    assert "create private repo game" in out
    assert (gh(sandbox, "game")["visibility"], gh(sandbox, "game")["has_pages"]) == ("private", False)
    assert not (p / "site").exists()
    assert sandbox.git(p, "status", "-sb").stdout.startswith("## ") and "origin/" in sandbox.git(p, "status", "-sb").stdout
    m = p / "cl9.toml"
    assert tomllib.loads(m.read_text())["spec"]["storage"] == {"provider": "github", "visibility": "private", "pages": False}
    assert "managed with `gh`" in (p / ".cl9/AGENTS.md").read_text()
    assert fixes_nothing(sandbox, p)

    m.write_text(m.read_text().replace('visibility = "private"', 'visibility = "public"').replace("pages = false", "pages = true"))
    assert "game is private, the manifest says public" in sandbox.cl9("doctor", p, check=False).stdout
    sandbox.cl9("doctor", p, "--fix", check=False)
    assert (gh(sandbox, "game")["visibility"], gh(sandbox, "game")["has_pages"]) == ("public", True)


def test_default_is_git_and_none_makes_no_repo(sandbox):
    a, b = new(sandbox, "a"), new(sandbox, "b", "--storage", "none")
    assert (a / ".git").is_dir() and not (b / ".git").exists()
    assert "local only" in sandbox.cl9("doctor", a, check=False).stdout
    assert " git " not in sandbox.cl9("doctor", b, check=False).stdout
    assert calls(sandbox) == []


def test_doctor_fix_puts_a_declared_project_on_github(sandbox):
    p = sandbox.project("late")
    m = p / "cl9.toml"
    m.write_text(m.read_text().replace('provider = "git"', 'provider = "github"'))
    assert "not on GitHub" in sandbox.cl9("doctor", p, check=False).stdout
    sandbox.cl9("doctor", p, "--fix", check=False)
    assert gh(sandbox, "late")["visibility"] == "private"
    assert sandbox.run(["git", "-C", sandbox.github / "late.git", "log", "--oneline", "--all"]).stdout.count("\n") == 2


def test_migration_records_what_is_there_and_changes_nothing_on_github(sandbox):
    local, pub = sandbox.project("local"), sandbox.project("pub")
    sandbox.run([sandbox.env["CL9_GH"], "repo", "create", "pub", "--public", "--source", pub, "--remote", "origin", "--push"])
    for p in (local, pub):
        m = p / ".cl9/project.toml"
        (p / "cl9.toml").rename(m)
        d = tomllib.loads(m.read_text())["metadata"]
        m.write_text(f'standard = 2\nuuid = "{d["uuid"]}"\nname = "{d["name"]}"\ntype = "{d["labels"]["type"]}"\n\n[tasks]\nprovider = "none"\n')
    before = len(calls(sandbox))
    sandbox.cl9("broadcast", "--yes", "--keep-going", "doctor", "--fix", check=False)
    found = [tomllib.loads((p / "cl9.toml").read_text()) for p in (local, pub)]
    assert [(d["apiVersion"], d["spec"]["storage"]) for d in found] == [("cl9/v7", {"provider": "git"}), ("cl9/v7", {"provider": "github"})]
    assert set(calls(sandbox)[before:]) == {"api repos/me/pub"}  # read only
    assert gh(sandbox, "pub")["visibility"] == "public"


def test_github_unreachable_changes_nothing(sandbox):
    p = new(sandbox, "x", "--storage", "github")
    broken = {"CL9_GH": "/nonexistent/gh"}
    assert "could not check" in sandbox.cl9("doctor", p, check=False, env=broken).stdout
    before = calls(sandbox)
    assert "could not check" in sandbox.cl9("doctor", p, "--fix", check=False, env=broken).stdout and calls(sandbox) == before


WORKFLOW = ".github/workflows/cl9-pages.yml"


def website(sandbox, name, value="true"):
    """A project on GitHub whose manifest then declares `pages`."""
    p = new(sandbox, name, "--storage", "github")
    pages(p, "false", value)
    return p


def pages(p, old, value):
    m = p / "cl9.toml"
    m.write_text(m.read_text().replace(f"pages = {old}", f"pages = {value}"))


def set_gh(sandbox, name, **kw):
    (sandbox.github / f"{name}.json").write_text(json.dumps({**gh(sandbox, name), **kw}))


def test_website_from_declared_to_live(sandbox):
    p = website(sandbox, "w")
    out = sandbox.cl9("doctor", p, check=False).stdout
    assert "site/index.html missing" in out and f"{WORKFLOW} missing" in out
    sandbox.cl9("doctor", p, "--fix", check=False)
    assert "<h1>w</h1>" in (p / "site/index.html").read_text() and "path: site" in (p / WORKFLOW).read_text()
    assert gh(sandbox, "w")["build_type"] == "workflow"
    assert "`site/` is public" in (p / ".cl9/AGENTS.md").read_text()
    out = sandbox.cl9("doctor", p, check=False).stdout
    assert "2 files not committed, so not published" in out and "never deployed" in out
    sandbox.git(p, "add", "site", ".github")
    sandbox.git(p, "commit", "-qm", "site")

    set_gh(sandbox, "w", run="failure")
    assert "last deploy: failure" in sandbox.cl9("doctor", p, check=False).stdout
    set_gh(sandbox, "w", run="success")
    out = sandbox.cl9("doctor", p, "-v", check=False).stdout
    assert "deploy" not in out and "not published" not in out  # live: nothing to say


def test_website_workflow_is_kept_current_and_the_site_is_not_touched(sandbox):
    p = website(sandbox, "w")
    sandbox.cl9("doctor", p, "--fix", check=False)
    current = (p / WORKFLOW).read_text()
    (p / WORKFLOW).write_text("old\n")
    (p / "site/index.html").write_text("mine\n")
    assert f"{WORKFLOW} outdated" in sandbox.cl9("doctor", p, check=False).stdout
    sandbox.cl9("doctor", p, "--fix", check=False)
    assert (p / WORKFLOW).read_text() == current and (p / "site/index.html").read_text() == "mine\n"

    pages(p, "true", "false")
    sandbox.cl9("doctor", p, "--fix", check=False)
    assert not (p / WORKFLOW).exists() and (p / "site/index.html").exists() and not gh(sandbox, "w")["has_pages"]


def test_website_never_replaces_the_projects_own_deployment(sandbox):
    p = website(sandbox, "own")
    own = p / ".github/workflows/deploy.yml"
    own.parent.mkdir(parents=True)
    own.write_text("- uses: actions/deploy-pages@v4\n")
    set_gh(sandbox, "own", has_pages=True, build_type="workflow")
    assert "deploy.yml deploys Pages" in sandbox.cl9("doctor", p, check=False).stdout
    assert "deploy.yml deploys Pages" in sandbox.cl9("doctor", p, "--fix", check=False).stdout
    assert not (p / WORKFLOW).exists() and not (p / "site").exists()


def test_website_moves_pages_from_a_branch_to_the_workflow(sandbox):
    p = website(sandbox, "b")
    set_gh(sandbox, "b", has_pages=True, build_type="legacy")
    assert "Pages from a branch -> from the workflow" in sandbox.cl9("doctor", p, "--fix", check=False).stdout
    assert gh(sandbox, "b")["build_type"] == "workflow"
