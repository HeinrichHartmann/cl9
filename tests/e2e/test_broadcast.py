"""broadcast on a throw-away portfolio (fixtures have no .envrc, so no direnv)."""

import json
import re
import shutil

from conftest import playground


def label(project, text):
    f = project / ".cl9/project.toml"
    f.write_text(f.read_text() + "\n[labels]\n" + text)


def portfolio(sandbox):
    boss = sandbox.project("boss", type="domain")
    kid = sandbox.project("kid", parent="boss")
    play = playground(sandbox)
    return boss, kid, play


def test_label_selection(sandbox):
    boss, kid, play = portfolio(sandbox)
    label(boss, 'status = "active"\n')
    label(play, 'status = "active"\n')
    label(kid, 'status = "inactive"\n')
    out = json.loads(sandbox.cl9("broadcast", "-l", "status=active", "--json", "info").stdout)
    assert [(e["name"], e["exit"], e["result"]["labels"]["status"]) for e in out] == [("boss", 0, "active"),
                                                                                    ("playground", 0, "active")]
    assert [e["name"] for e in json.loads(sandbox.cl9("broadcast", "-l", "type=domain", "--json", "info").stdout)] == ["boss"]
    assert [e["id"] for e in json.loads(sandbox.cl9("broadcast", "--json", "2,3", "info").stdout)] == [2, 3]


def test_changing_commands_stop_or_keep_going(sandbox):
    portfolio(sandbox)
    r = sandbox.cl9("broadcast", "--yes", "run", "--", "false", check=False)
    assert r.returncode == 1 and "1 failed, 0 skipped, 2 not run" in r.stdout
    r = sandbox.cl9("broadcast", "--yes", "--keep-going", "run", "--", "false", check=False)
    assert r.returncode == 1 and "3 failed, 0 skipped, 0 not run" in r.stdout
    r = sandbox.cl9("broadcast", "--yes", "run", "--", "sh", "-c", "echo hi")
    assert r.stdout.count("| hi") == 3 and "1 boss| hi" in r.stdout


def test_nothing_runs_on_bad_requests(sandbox):
    portfolio(sandbox)
    touch = ["run", "--", "touch", "ran.txt"]
    for args in (["--yes", "99", *touch], ["--yes", "broadcast", "info"], ["--json", "--yes", *touch], touch):
        assert sandbox.cl9("broadcast", *args, check=False).returncode != 0, args
    assert not list(sandbox.projects.glob("*/ran.txt"))


def test_doctor_keeps_going_and_skips_old_standard(sandbox):
    boss, kid, _ = portfolio(sandbox)
    m = boss / ".cl9/project.toml"
    m.write_text(m.read_text().replace("standard = 4", "standard = 1"))
    assert "1 boss| skipped: needs `cl9 doctor --fix`" in sandbox.cl9("broadcast", "info", check=False).stdout
    r = sandbox.cl9("broadcast", "doctor", check=False)
    assert "1 boss| result:" in r.stdout  # doctor is never skipped
    assert re.search(r"3 playground\| .*ideas\.md", r.stdout)  # doctor ran in the later projects too
    assert "2 kid| result:" in r.stdout
    for p in (boss, kid, sandbox.projects / "playground"):
        sandbox.git(p, "add", "-A")
        sandbox.git(p, "rm", "-r", "-q", "--cached", "--ignore-unmatch", ".cl9")  # never committed
        sandbox.git(p, "commit", "-q", "--allow-empty", "-m", "before doctor --fix")
    sandbox.cl9("broadcast", "--yes", "--keep-going", "doctor", "--fix")
    assert "standard = 4" in m.read_text()
    kid_manifest = kid / ".cl9/project.toml"
    kid_manifest.unlink()
    ls = json.loads(sandbox.cl9("list", "--json").stdout)
    assert len(ls) == 3 and ls[1] == {"id": 2, "project": "(manifest missing)", "agent": None, "outdated": False, "path": str(kid.resolve())}
    r = sandbox.cl9("broadcast", "info", check=False)
    assert "2 (manifest missing)| skipped: manifest missing" in r.stdout


def test_activate_selects_by_label(sandbox):
    portfolio(sandbox)
    sandbox.cl9("broadcast", "--yes", "1,2", "activate")
    out = json.loads(sandbox.cl9("broadcast", "-l", "status=active", "--json", "info").stdout)
    assert [e["id"] for e in out] == [1, 2]
    sandbox.cl9("broadcast", "--yes", "2", "deactivate")
    out = json.loads(sandbox.cl9("broadcast", "-l", "status=active", "--json", "info").stdout)
    assert [e["id"] for e in out] == [1]
    sandbox.cl9("broadcast", "--yes", "2", "deactivate")
    out = json.loads(sandbox.cl9("broadcast", "-l", "status=active", "--json", "info").stdout)
    assert [e["id"] for e in out] == [1]

def test_info_shows_screen_launch_argv(sandbox):
    p = sandbox.project("wrapped", envrc=True)
    f = p / ".cl9/project.toml"
    f.write_text(f.read_text().replace('wrap = []', 'wrap = ["caffeinate"]').replace('editor = ""', 'editor = "true"'))
    s = json.loads(sandbox.cl9("info", "--json", cwd=p).stdout)["screen"]
    assert (s["wrap"], s["editor"]) == (["caffeinate"], "true")
    assert s["launch"][0] == "caffeinate" and s["launch"][-1].endswith("fake-claude")  # direnv in between if installed


def test_global_doctor_tombstones(sandbox):
    _, kid, _ = portfolio(sandbox)
    shutil.rmtree(kid)
    r = sandbox.cl9("global", "doctor", check=False)
    assert r.returncode == 1 and re.search(r"error\s+2\s", r.stdout) and str(kid.resolve()) in r.stdout
    assert sandbox.cl9("global", "doctor", "--fix", check=False).returncode == 1
    assert not (sandbox.cl9_home / "backups").exists()
    assert sandbox.cl9("global", "doctor", "--fix", "--yes").returncode == 0
    assert len(list((sandbox.cl9_home / "backups").iterdir())) == 1
    assert "2 kid|" not in sandbox.cl9("broadcast", "info").stdout
    assert [d["id"] for d in json.loads(sandbox.cl9("list", "--json").stdout)] == [1, 3]
    assert json.loads(sandbox.cl9("list", "--all", "--json").stdout)[1]["agent"] == "removed"
    r = sandbox.cl9("broadcast", "2", "info", check=False)
    assert r.returncode != 0 and "unknown project id: 2" in r.stderr
    sandbox.cl9("global", "doctor", "--fix", "--yes")  # second run: no-op, no new backup
    assert len(list((sandbox.cl9_home / "backups").iterdir())) == 1
    assert sandbox.project("fresh") and json.loads(sandbox.cl9("broadcast", "--json", "4", "info").stdout)[0]["id"] == 4


def test_global_doctor_uuid_mismatch(sandbox):
    _, kid, _ = portfolio(sandbox)
    m = kid / ".cl9/project.toml"
    m.write_text(re.sub(r'uuid = "[^"]*"', 'uuid = "other"', m.read_text()))
    assert sandbox.cl9("global", "doctor", check=False).returncode == 1
    sandbox.cl9("global", "doctor", "--fix", "--yes")
    assert sandbox.cl9("global", "doctor").returncode == 0
