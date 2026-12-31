"""broadcast on a throw-away portfolio (fixtures have no .envrc, so no direnv)."""

import json
import re
import shutil
import tomllib

from conftest import playground


def label(project, text):
    f = project / "cl9.toml"
    f.write_text(f.read_text() + "\n[labels]\n" + text)


def uuid(project):
    return tomllib.loads((project / "cl9.toml").read_text())["uuid"]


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
    three = json.loads(sandbox.cl9("broadcast", "-p", f"KID,{uuid(play)[:4]}", "--json", "info").stdout)
    assert [(e["name"], e["uuid"]) for e in three] == [("kid", uuid(kid)), ("playground", uuid(play))]


def test_changing_commands_stop_or_keep_going(sandbox):
    portfolio(sandbox)
    r = sandbox.cl9("broadcast", "--yes", "run", "--", "false", check=False)
    assert r.returncode == 1 and "1 failed, 0 skipped, 2 not run" in r.stdout
    r = sandbox.cl9("broadcast", "--yes", "--keep-going", "run", "--", "false", check=False)
    assert r.returncode == 1 and "3 failed, 0 skipped, 0 not run" in r.stdout
    r = sandbox.cl9("broadcast", "--yes", "run", "--", "sh", "-c", "echo hi")
    assert r.stdout.count("| hi") == 3 and " boss| hi" in r.stdout


def test_nothing_runs_on_bad_requests(sandbox):
    portfolio(sandbox)
    touch = ["run", "--", "touch", "ran.txt"]
    for args in (["--yes", "99", *touch], ["--yes", "-p", "boss,nobody", *touch], ["--yes", "-p", "", *touch], ["--yes", "-p", "boss,", *touch], ["--yes", "broadcast", "info"], ["--json", "--yes", *touch], touch):
        assert sandbox.cl9("broadcast", *args, check=False).returncode != 0, args
    assert not list(sandbox.projects.glob("*/ran.txt"))


def test_doctor_keeps_going_and_skips_old_standard(sandbox):
    boss, kid, play = portfolio(sandbox)
    short = {p: uuid(p)[:4] for p in (boss, kid, play)}
    m = boss / ".cl9/project.toml"
    (boss / "cl9.toml").rename(m)
    m.write_text(m.read_text().replace("standard = 6", "standard = 1"))
    assert f"{short[boss]} boss| skipped: needs `cl9 doctor --fix`" in sandbox.cl9("broadcast", "info", check=False).stdout
    r = sandbox.cl9("broadcast", "doctor", check=False)
    assert f"{short[boss]} boss| result:" in r.stdout  # doctor is never skipped
    assert re.search(rf"{short[play]} playground\| .*ideas\.md", r.stdout)  # doctor ran in the later projects too
    assert f"{short[kid]} kid| result:" in r.stdout
    for p in (boss, kid, sandbox.projects / "playground"):
        sandbox.git(p, "add", "-A")
        sandbox.git(p, "rm", "-r", "-q", "--cached", "--ignore-unmatch", ".cl9")  # never committed
        sandbox.git(p, "commit", "-q", "--allow-empty", "-m", "before doctor --fix")
    sandbox.cl9("broadcast", "--yes", "--keep-going", "doctor", "--fix")
    m = boss / "cl9.toml"
    assert "standard = 6" in m.read_text()
    kid_uuid = uuid(kid)
    kid_manifest = kid / "cl9.toml"
    kid_manifest.unlink()
    ls = json.loads(sandbox.cl9("list", "--json").stdout)
    assert len(ls) == 3 and ls[0] == {"uuid": kid_uuid, "project": "(manifest missing)", "agent": None, "outdated": False, "path": str(kid.resolve())}
    r = sandbox.cl9("broadcast", "info", check=False)
    assert f"{kid_uuid[:4]} (manifest missing)| skipped: manifest missing" in r.stdout


def test_activate_selects_by_label(sandbox):
    portfolio(sandbox)
    active = lambda: [e["name"] for e in json.loads(sandbox.cl9("broadcast", "-l", "status=active", "--json", "info").stdout)]
    sandbox.cl9("broadcast", "--yes", "-p", "boss,kid", "activate")
    assert active() == ["boss", "kid"]
    sandbox.cl9("broadcast", "--yes", "-p", "kid", "deactivate")
    assert active() == ["boss"]
    sandbox.cl9("broadcast", "--yes", "-p", "kid", "deactivate")
    assert active() == ["boss"]

def test_info_shows_screen_launch_argv(sandbox):
    p = sandbox.project("wrapped", envrc=True)
    f = p / "cl9.toml"
    f.write_text(f.read_text().replace('wrap = []', 'wrap = ["caffeinate"]').replace('editor = ""', 'editor = "true"'))
    s = json.loads(sandbox.cl9("info", "--json", cwd=p).stdout)["screen"]
    assert (s["wrap"], s["editor"]) == (["caffeinate"], "true")
    assert s["launch"][0] == "caffeinate" and s["launch"][-1].endswith("fake-claude")  # direnv in between if installed


def test_global_doctor_removes_stale_entries(sandbox):
    _, kid, _ = portfolio(sandbox)
    gone = uuid(kid)
    shutil.rmtree(kid)
    r = sandbox.cl9("global", "doctor", check=False)
    assert r.returncode == 1 and re.search(rf"error\s+{gone[:4]}\s", r.stdout) and str(kid.resolve()) in r.stdout
    assert sandbox.cl9("global", "doctor", "--fix", check=False).returncode == 1
    assert not (sandbox.cl9_home / "backups").exists()
    assert sandbox.cl9("global", "doctor", "--fix", "--yes").returncode == 0
    assert len(list((sandbox.cl9_home / "backups").iterdir())) == 1
    assert " kid|" not in sandbox.cl9("broadcast", "info").stdout
    assert [d["project"] for d in json.loads(sandbox.cl9("list", "--json").stdout)] == ["boss", "playground"]
    assert gone not in (sandbox.cl9_home / "index.toml").read_text()
    r = sandbox.cl9("broadcast", "-p", gone, "info", check=False)
    assert r.returncode != 0 and "no project" in r.stderr
    sandbox.cl9("global", "doctor", "--fix", "--yes")  # second run: no-op, no new backup
    assert len(list((sandbox.cl9_home / "backups").iterdir())) == 1


def test_global_doctor_uuid_mismatch(sandbox):
    _, kid, _ = portfolio(sandbox)
    m = kid / "cl9.toml"
    m.write_text(re.sub(r'uuid = "[^"]*"', 'uuid = "other"', m.read_text()))
    assert sandbox.cl9("global", "doctor", check=False).returncode == 1
    sandbox.cl9("global", "doctor", "--fix", "--yes")
    assert sandbox.cl9("global", "doctor").returncode == 0
