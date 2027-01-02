"""A project has a uuid and a name, and no number (ADR 0026): saying which project, the migration of a project, and the
one-time conversion of a machine."""

import json
import re
import subprocess
import tomllib
from datetime import timedelta

import click
import pytest
from click.testing import CliRunner
from test_schedule import BEFORE, DUE, MSG, A, B, C, fleet, rounds  # noqa: F401 - `fleet` is a fixture

from cl9 import daemon, global_doctor, index, projects, schedule
from cl9.cli import main
from cl9.manifest import AgentSpec, Manifest, ManifestError
from cl9.migrations import m0005
from cl9.project import Project
from cl9.providers import herdr

# ---- saying which project (§1) ------------------------------------------------------------------

MATH = "b0a1c2d3-0000-4000-8000-000000000001"
PENNY = "77c2aaaa-0000-4000-8000-000000000002"
TWIN = "b0a1ffff-0000-4000-8000-000000000003"


def reg(*rows: tuple[str, str]) -> projects.Registered:
    return [(index.Entry(uuid, f"/p/{uuid}"), Manifest(name, "research") if name else None) for uuid, name in rows]


@pytest.mark.parametrize(("which", "found"), [
    ("math", MATH), ("MATH", MATH), ("77c2", PENNY), ("77C2AAAA", PENNY), ("b0a1c", MATH), (PENNY.upper(), PENNY)])
def test_a_name_or_the_beginning_of_a_uuid(which, found):
    assert projects.resolve(which, reg((MATH, "Math"), (PENNY, "Penny"), (TWIN, "Other"))).uuid == found


@pytest.mark.parametrize(("which", "why"), [
    ("b0a1", "fits several"),  # two uuids begin so
    ("77c", "at least 4"), ("nobody", "no project"), ("1", "no project"), ("", "no project")])
def test_it_must_fit_exactly_one(which, why, tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_HOME", str(tmp_path))  # the message reads the registry
    with pytest.raises(LookupError, match=why):
        projects.resolve(which, reg((MATH, "Math"), (PENNY, "Penny"), (TWIN, "Other")))


def test_shared_names_and_a_name_that_is_a_uuid_prefix():
    twins = reg((MATH, "Twin"), (PENNY, "twin"))
    with pytest.raises(LookupError) as e:
        projects.resolve("twin", twins)
    assert "b0a1  Twin" in str(e.value) and "77c2  twin" in str(e.value)  # what fits is listed
    with pytest.raises(LookupError, match="fits several"):
        projects.resolve("77c2", reg((MATH, "77c2"), (PENNY, "Penny")))
    assert projects.resolve("b0a1c", reg((MATH, "b0a1c"), (PENNY, "Penny"))).uuid == MATH  # one project, twice over
    assert projects.resolve(MATH, reg((MATH, "a"), (PENNY, MATH))).uuid == MATH  # a whole uuid always wins


def test_lists_show_more_where_four_are_not_unique():
    three = reg((MATH, "Math"), (TWIN, "x"), (PENNY, ""))
    assert [projects.short(e.uuid, three) for e, _ in three] == ["b0a1c", "b0a1f", "77c2"]
    assert projects.short(PENNY, reg((PENNY, "p"), (MATH, "77c2"))) == "77c2a"  # 4 would name the other one


def test_broadcast_takes_projects_with_p(fleet):  # noqa: F811
    run = lambda *args: CliRunner().invoke(main, ["broadcast", *args])
    r = run("-p", f"Alpha,{C[:4]}", "--json", "info")
    assert [e["uuid"] for e in json.loads(r.stdout)] == [A, C], r.output
    assert [e["name"] for e in json.loads(run("-p", "beta", "-p", "alpha", "--json", "info").stdout)] == ["alpha", "beta"]
    assert [e["name"] for e in json.loads(run("-p", "gamma,alpha", "-l", "routine=daily", "--json", "info").stdout)] == ["alpha"]
    for bad in ("alpha,nobody", "", " ", "alpha,", "1"):
        r = run("-p", bad, "info")
        assert r.exit_code == 1 and "projects:" not in r.output and "no project" in r.output, bad
    assert run("1", "info").exit_code == 2  # numbers are not understood
    assert "alpha" in CliRunner().invoke(main, ["list"]).output and "UUID" in CliRunner().invoke(main, ["list"]).output


@pytest.mark.parametrize("to", ["1", "1,4", "alpha", f"{A},2", A[:8]])
def test_the_schedule_takes_no_names_and_no_numbers(fleet, to):  # noqa: F811
    fleet.cron(morning="30 7 * * *")
    with schedule.file().open("a") as f:
        f.write(f'[wrong]\ncron = "30 7 * * *"\nto = "{to}"\ntext = "x"\n')
    rounds(BEFORE, DUE)
    assert "wrong" in schedule.load().problems and fleet.sent_to() == ["alpha", "beta"]


def test_terminal_names(tmp_path, monkeypatch):
    name = lambda n: Project(tmp_path, Manifest(n, "research", uuid=MATH, agent=AgentSpec())).screen._name()
    assert (name("Math"), name("My.site: a b"), name("..."), name("a_b-1")) == ("math-b0a1", "my-site--a-b-b0a1", "cl9-b0a1", "a_b-1-b0a1")
    assert len(name("x" * 80)) == 32 and name("x" * 80).endswith("-b0a1")  # Herdr's limit


def test_herdr_finds_an_open_terminal_by_the_label(tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_HC", "/x/hc")
    listed = [{"name": "cl9-7", "address": "t1"}, {"name": "cl9-8", "address": "other/t2"}, {"name": "reviewer", "address": "t3"},
              {"name": None, "address": "t4"}, {"name": "old-name-b0a1", "address": "t5"}]
    seen = []

    def capture(argv, **kw):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, json.dumps({"terminals": listed}), "")

    monkeypatch.setattr(herdr, "capture", capture)
    screen = Project(tmp_path, Manifest("Math", "research", uuid=MATH)).screen
    assert screen.terminals() == ["cl9-7", "old-name-b0a1"]
    assert seen == [["/x/hc", "ls", "--json", "--label", f"cl9.project={MATH}"]]


def test_an_empty_text_names_no_project(fleet, monkeypatch):  # noqa: F811
    m = Manifest.load(fleet.root / "gamma")
    m.name = ""  # it must not be what an empty text fits
    m.save(fleet.root / "gamma")
    monkeypatch.chdir(fleet.root / "alpha")
    for args in (["broadcast", "-p", "", "info"], ["task", "create", "x", "--to", ""]):
        r = CliRunner().invoke(main, args)
        assert r.exit_code == 1 and "an empty text" in r.output, (args, r.output)
    assert CliRunner().invoke(main, ["broadcast", "--yes", "task", "create", "x", "--to", ""]).exit_code == 2
    r = CliRunner().invoke(main, ["broadcast", "-l", "", "info"])
    assert r.exit_code == 2 and "projects:" not in r.output


@pytest.mark.parametrize("wrong", ["name = 7", "name = 2026-12-30", "apiVersion = inf"])
def test_one_broken_manifest_stops_nothing_for_the_others(fleet, wrong):  # noqa: F811
    f = fleet.root / "gamma/cl9.toml"
    key = wrong.split()[0]
    f.write_text(re.sub(rf"^{key} = .*$", wrong, f.read_text(), count=1, flags=re.MULTILINE))
    with pytest.raises(ManifestError):
        Manifest.load(fleet.root / "gamma")
    run = lambda *args: CliRunner().invoke(main, list(args))
    r = run("list")
    assert r.exit_code == 0 and "alpha" in r.output and "(manifest missing)" in r.output, r.output
    r = run("broadcast", "-p", "alpha", "info")
    assert r.exit_code == 0 and "1 ok" in r.output, r.output
    r = run("global", "doctor")  # it tells about the broken one
    assert r.exit_code == 0 and "manifest missing or unreadable" in r.output, r.output
    fleet.cron(morning="30 7 * * *")
    rounds(BEFORE, DUE)
    assert fleet.sent_to() == ["alpha", "beta"]
    assert run("cron", "list").exit_code == 0


# ---- a project (§3 step 2) ----------------------------------------------------------------------

def test_migration_5_removes_the_number_and_nothing_else(tmp_path):
    (tmp_path / ".cl9").mkdir()
    f = tmp_path / ".cl9/project.toml"
    f.write_text('# mine\nstandard = 4\nuuid = "u"\nid = 7                 # slot in the index (cl9 list)\nname = "d"\n\n[labels]\nid = "mine"\n')
    m0005.run(tmp_path)
    assert f.read_text() == '# mine\nstandard = 5\nuuid = "u"\nname = "d"\n\n[labels]\nid = "mine"\n'


# ---- the machine (§3 step 1) --------------------------------------------------------------------

GONE = "dddddddd-0000-4000-8000-000000000000"
AT = "2027-01-04T06:30:00Z"


def record(result, msg=MSG):
    return {"result": result, "time": AT, "msg": msg, "detail": ""}


def old_machine(fleet):  # noqa: F811
    """As standard 4 left it: numbers in the index, in the manifests and in cl9d's records. alpha was removed once (number 1)
    and registered again (number 4); 3 is gamma; 5 was removed; 9 is in no index."""
    rows = [(1, A, "alpha", AT), (2, B, "beta", ""), (3, C, "gamma", ""), (4, A, "alpha", ""), (5, GONE, "gone", AT)]
    index.file().write_text("next_id = 6\n" + "".join(
        f'\n[[project]]\nid = {n}\nuuid = "{u}"\npath = "{fleet.root / d}"\n' + (f'removed = "{r}"\n' if r else "")
        for n, u, d, r in rows))
    fleet.cron(morning="30 7 * * *")
    waiting = [{"entry": "morning", "project": p, "due": AT} for p in (1, 2, 9)]
    results = {"morning": {"1": record("waiting"), "4": record("sent"), "2": record("waiting"), "3": record("uncertain"),
                           "5": record("sent"), "9": record("waiting")}}
    schedule.state_file().parent.mkdir(exist_ok=True)
    schedule.state_file().write_text(json.dumps(
        {"handled": {"morning": {"cron": "30 7 * * *", "at": AT}}, "waiting": waiting, "results": results, "last_round": AT}))


def files():
    return index.file().read_text(), schedule.state_file().read_text()


def convert():
    return CliRunner().invoke(main, ["global", "doctor", "--fix"])


def check_converted(fleet):  # noqa: F811
    idx = index.load()
    assert not idx.old and sorted(e.uuid for e in idx.projects) == sorted([A, B, C])
    state = schedule.load_state()
    assert [(w.project, w.msg) for w in state.waiting] == [(B, MSG)]  # alpha's was sent under its other number
    assert {p: r["result"] for p, r in state.results["morning"].items()} == {A: "sent", B: "waiting", C: "uncertain", GONE: "sent"}
    assert state.handled["morning"]["at"] == AT
    for t in (DUE + timedelta(minutes=1), DUE + timedelta(minutes=2)):
        rounds(t)
    assert fleet.sent_to() == ["beta"]  # what waited goes out once, nothing that went out goes again


def test_conversion(fleet):  # noqa: F811
    old_machine(fleet)
    before = files()
    report = CliRunner().invoke(main, ["global", "doctor"])
    assert report.exit_code == 1 and "still has project numbers" in report.output and files() == before
    r = convert()
    assert r.exit_code == 0, r.output
    assert "unknown project number 9" in r.output and f"2    {B}  beta" in r.output
    (backup,) = (index.file().parent / "backups").iterdir()
    assert ((backup / "index.toml").read_text(), (backup / "cron.json").read_text()) == before
    check_converted(fleet)
    after = index.file().read_text()
    assert convert().exit_code == 0 and index.file().read_text() == after  # repeatable
    assert len(list((index.file().parent / "backups").iterdir())) == 1


@pytest.mark.parametrize("dies_at", ["records", "index"])
def test_interrupted_conversion_is_run_again(fleet, monkeypatch, dies_at):  # noqa: F811
    old_machine(fleet)

    class Killed(BaseException):
        pass

    def die(*a, **kw):
        raise Killed

    with monkeypatch.context() as m:
        m.setattr(schedule, "save_state", die) if dies_at == "records" else m.setattr(index.Index, "save", die)
        with pytest.raises(Killed):
            global_doctor.convert()
    assert index.load().old  # the numbers are there as long as something may need them
    assert convert().exit_code == 0
    check_converted(fleet)


def test_conversion_with_only_the_index_old(fleet):  # noqa: F811
    old_machine(fleet)
    schedule.state_file().unlink()
    assert convert().exit_code == 0 and not index.load().old and not schedule.state_file().exists()


@pytest.mark.parametrize("lost", ["missing", "without numbers"])
def test_conversion_refuses_an_index_that_cannot_translate(fleet, lost):  # noqa: F811
    old_machine(fleet)
    index.file().unlink()
    if lost == "without numbers":
        index.Index([index.Entry(A, str(fleet.root / "alpha"))]).save()
    files_now = lambda: (index.file().read_text() if index.file().exists() else None, schedule.state_file().read_text())
    before = files_now()
    r = convert()
    assert r.exit_code == 1 and "restore index.toml" in r.output and "Nothing was changed" in r.output, r.output
    assert files_now() == before and not (index.file().parent / "backups").exists()


def test_conversion_refuses_while_cl9d_runs(fleet):  # noqa: F811
    old_machine(fleet)
    before = files()
    with daemon.locked():
        r = convert()
    assert r.exit_code == 1 and "stop it first" in r.output and files() == before
    assert not (index.file().parent / "backups").exists()


def test_conversion_leaves_unreadable_records_alone(fleet):  # noqa: F811
    old_machine(fleet)
    schedule.state_file().write_text("{")
    before = files()
    r = convert()
    assert r.exit_code == 1 and "nothing was changed" in r.output and files() == before


def test_cl9d_refuses_records_with_numbers(fleet):  # noqa: F811
    old_machine(fleet)
    before = files()
    with pytest.raises(click.ClickException, match="cl9 global doctor --fix"):
        daemon.run()
    with pytest.raises(schedule.StateOld):
        rounds(DUE + timedelta(minutes=1))  # also no round: not set aside as broken, and nothing sent
    r = CliRunner().invoke(main, ["cron", "list"])
    assert r.exit_code == 1 and "project numbers" in r.output
    assert files() == before and fleet.typed == []


def test_an_index_with_numbers_is_read_and_not_written(fleet, tmp_path):  # noqa: F811
    old_machine(fleet)
    before = index.file().read_text()
    assert [m.name for _, m in projects.registered() if m] == ["alpha", "beta", "gamma"]  # removed ones are not projects
    with pytest.raises(index.IndexOld):
        index.load().save()
    # `doctor --fix`: in a registered project, in an unregistered one, and in one that has moved
    new = tmp_path / "new"
    new.mkdir()
    (new / ".cl9").mkdir()
    (new / ".cl9/project.toml").write_text('standard = 4\nname = "new"\ntype = "research"\n\n[tasks]\nprovider = "none"\n\n'
                                           '[storage]\nprovider = "none"\n')  # where standard 4 had it
    (fleet.root / "beta").rename(tmp_path / "moved")
    for root in (fleet.root / "alpha", new, tmp_path / "moved"):
        r = CliRunner().invoke(main, ["doctor", str(root), "--fix"])
        assert r.exit_code == 0 and "failed" not in r.output, r.output
    assert "not registered here" not in r.output or "cl9 import ." in r.output
    assert tomllib.loads((new / "cl9.toml").read_text())["metadata"]["uuid"]
    other = tmp_path / "other"
    other.mkdir()
    r = CliRunner().invoke(main, ["init", str(other), "-t", "research"])
    assert r.exit_code == 1 and "cl9 global doctor --fix" in r.output and not list(other.iterdir())
    r = CliRunner().invoke(main, ["global", "doctor", "--fix"])  # converts, and removes nothing
    assert "rewrote the index" in r.output and str(fleet.root / "beta") in r.output
    assert index.file().read_text() != before and {A, C} <= {e.uuid for e in index.load().projects}
