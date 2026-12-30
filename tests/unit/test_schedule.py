"""The schedule (ADR 0018): one test per scenario of `scheduled-prompts`, at fixed times in a fixed zone, without sleeping.
The rounds are the daemon's, `cl9 send` is the real one; only the terminal is not: what would be typed is recorded."""

import json
import os
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from click.testing import CliRunner

from cl9 import audit, daemon, index, schedule
from cl9.cli import main
from cl9.manifest import AgentSpec, Manifest
from cl9.parts import ScreenError
from cl9.project import Project
from cl9.providers import claude, process, terminals
from cl9.providers.claude import ClaudeCode
from cl9.providers.tmux import Tmux
from cl9.state import State

BERLIN = ZoneInfo("Europe/Berlin")
A, B, C = (f"{c * 8}-0000-4000-8000-000000000000" for c in "abc")  # alpha, beta, gamma
NOBODY = "99999999-0000-4000-8000-000000000000"
UUIDS = {"alpha": A, "beta": B, "gamma": C}
NUMBERS = {"1": A, "2": B, "3": C, "9": NOBODY}  # how the entries below name them for short
SEND = Tmux.send


def at(*args) -> datetime:
    return datetime(*args, tzinfo=BERLIN)


class Fleet:
    """Three indexed projects in a temp CL9_HOME; 1 and 2 have the label routine=daily."""

    def __init__(self, root: Path):
        self.root = root
        self.typed: list[tuple[str, str]] = []  # (project, text)
        idx = index.Index()
        for name in ("alpha", "beta", "gamma"):
            path = root / name
            (path / ".cl9").mkdir(parents=True)
            labels = {} if name == "gamma" else {"routine": "daily"}
            Manifest(name=name, type="research", uuid=UUIDS[name], labels=labels, tasks_provider="none",
                     storage="none", screen_manager="tmux", agent=AgentSpec()).save(path)
            State(f"S-{name}").save(path)
            idx.register(UUIDS[name], path)
        idx.save()

    def agent(self, name: str, state: str | None = "idle") -> None:
        """What the status hook would have written; None: nobody runs."""
        record = self.root / name / ".cl9/master.pid"
        if state is None:
            return record.unlink(missing_ok=True)
        record.write_text(f"session=S-{name}\npid={os.getpid()}\nterminal=tmux:%{name}\nstate={state}\nsince=x\n")

    def cron(self, **entries: str) -> None:
        """name -> cron, or `cron | to`; the text is the name."""
        out = ""
        for name, value in entries.items():
            cron, _, to = value.partition(" | ")
            to = ",".join(NUMBERS.get(x, x) for x in to.split(","))
            out += f'[{name}]\ncron = "{cron}"\nto = "{to or "routine=daily"}"\ntext = "do {name}"\n\n'
        schedule.file().parent.mkdir(exist_ok=True)
        schedule.file().write_text(out)

    def msgs(self, name: str) -> list[str]:
        return sorted(p.name for p in (self.root / name / ".cl9/msgs").glob("*.sent"))

    def result(self, entry: str, project: str) -> str | None:
        return schedule.load_state().results.get(entry, {}).get(project, {}).get("result")

    def audit(self) -> list[dict]:
        return [json.loads(ln) for ln in audit.file().read_text().splitlines()]

    def sent_to(self) -> list[str]:
        return [name for name, _ in self.typed]


@pytest.fixture
def fleet(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CL9_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CL9_TMUX", "cl9-unit-never-started")  # no unit test may reach the default tmux or a real hc
    monkeypatch.setenv("CL9_TMUX_CONF", "/dev/null")
    monkeypatch.setenv("CL9_HC", "/nonexistent/hc")
    monkeypatch.setenv("CL9_LAUNCHCTL", "/nonexistent/launchctl")
    monkeypatch.setenv("CL9_LAUNCH_AGENTS", str(tmp_path / "launch-agents"))
    f = Fleet(tmp_path)
    monkeypatch.setattr(Tmux, "send", lambda self, terminal, text: f.typed.append((terminal[1:], text)))
    for name in ("alpha", "beta", "gamma"):
        f.agent(name)
    return f


def rounds(*times: datetime, scheduler: daemon.Scheduler | None = None) -> daemon.Scheduler:
    scheduler = scheduler or daemon.Scheduler()
    for t in times:
        scheduler.round(t, threading.Event())
    return scheduler


# Monday 2027-01-04; 7:30 in Berlin is 6:30 UTC
BEFORE, DUE = at(2027, 1, 4, 7, 0), at(2027, 1, 4, 7, 30)
MSG = "morning-20270104-0630"


def test_one_entry_is_wrong(fleet):
    fleet.cron(morning="30 7 * * *")
    with schedule.file().open("a") as f:
        for name, cron, to, more in (("bad-cron", "30 25 * * *", "all", ""), ("six-fields", "0 30 7 * * *", "all", ""),
                                     ("bad-to", "30 7 * * *", "everybody", ""), ("bad-key", "30 7 * * *", "all", 'when = "now"\n'),
                                     ('"bad name"', "30 7 * * *", "all", "")):
            f.write(f'[{name}]\ncron = "{cron}"\nto = "{to}"\ntext = "x"\n{more}')
        f.write('[no-text]\ncron = "30 7 * * *"\nto = "all"\n')
    rounds(BEFORE, DUE)
    assert fleet.sent_to() == ["alpha", "beta"]
    r = CliRunner().invoke(main, ["cron", "list"])
    assert r.exit_code == 0, r.output
    for name, why in (("bad-cron", "cron"), ("six-fields", "five fields"), ("bad-to", "`to`"), ("bad-key", "unknown key: when"),
                      ("bad name", "not an entry"), ("no-text", "`text`")):
        line = next(ln for ln in r.output.splitlines() if ln.startswith(f"{name}: "))
        assert "does not run" in line and why in line


def test_the_file_cannot_be_parsed(fleet):
    fleet.cron(morning="30 7 * * *")
    rounds(BEFORE)
    schedule.file().write_text("[morning\n")
    rounds(DUE)
    assert fleet.typed == []
    assert "invalid TOML" in daemon.overview(DUE)["error"]
    r = CliRunner().invoke(main, ["cron", "list"])
    assert r.exit_code == 1 and "invalid TOML" in r.output


def test_a_missing_file_is_an_empty_schedule(fleet):
    rounds(BEFORE, DUE)
    assert fleet.typed == [] and daemon.overview(DUE)["entries"] == [] and daemon.overview(DUE)["error"] is None


def test_label(fleet):
    fleet.cron(morning="30 7 * * *")
    rounds(BEFORE, DUE)
    assert fleet.typed == [(n, f"do morning (reply with `cl9 msg reply {MSG}`)") for n in ("alpha", "beta")]
    assert fleet.msgs("alpha") == fleet.msgs("beta") == [f"{MSG}.sent"] and fleet.msgs("gamma") == []


def test_ids_and_all(fleet):
    fleet.cron(some="30 7 * * * | 1,3", every="30 7 * * * | all")
    rounds(BEFORE, DUE, DUE + timedelta(seconds=30))
    assert sorted(fleet.sent_to()) == ["alpha", "alpha", "beta", "gamma", "gamma"]


def test_label_added_later(fleet):
    fleet.cron(morning="30 7 * * *")
    rounds(BEFORE, DUE)
    m = Manifest.load(fleet.root / "gamma")
    m.labels["routine"] = "daily"
    m.save(fleet.root / "gamma")
    fleet.typed.clear()
    rounds(DUE + timedelta(days=1))
    assert fleet.sent_to() == ["alpha", "beta", "gamma"]


def test_nobody(fleet):
    fleet.cron(nobody="30 7 * * * | routine=weekly")
    rounds(BEFORE, DUE)
    assert fleet.typed == []
    assert "no project matches" in CliRunner().invoke(main, ["cron", "list"]).output


def test_unknown_id(fleet, capsys):
    fleet.cron(morning="30 7 * * * | 1,9")
    rounds(BEFORE, DUE)
    assert fleet.sent_to() == ["alpha"] and f"unknown project: {NOBODY}" in capsys.readouterr().out
    r = CliRunner().invoke(main, ["cron", "list"])
    assert r.exit_code == 0 and f"unknown project: {NOBODY}" in r.output
    broadcast = CliRunner().invoke(main, ["broadcast", "-p", f"alpha,{NOBODY}", "info"])  # there it stays an error
    assert broadcast.exit_code == 1 and f"no project '{NOBODY}'" in broadcast.output


@pytest.mark.parametrize("day", [at(2027, 3, 28), at(2027, 10, 31)], ids=["forward", "back"])
def test_clock_change_in_the_daemons_rounds(fleet, monkeypatch, day):
    """With the zone the daemon reads itself: a fixed offset would fire twice when the clocks go back."""
    monkeypatch.setenv("TZ", "Europe/Berlin")
    fleet.cron(night="30 2 * * * | 1")
    scheduler, t = daemon.Scheduler(), (day - timedelta(hours=2)).astimezone(UTC)
    while t < day.astimezone(UTC) + timedelta(hours=8):
        rounds(t.astimezone(schedule.local_zone()), scheduler=scheduler)
        t += timedelta(minutes=5)
    assert fleet.sent_to() == ["alpha"]


def test_a_clock_that_is_set_back_repeats_nothing(fleet):
    fleet.cron(morning="30 7 * * * | 1")
    rounds(BEFORE, DUE, at(2027, 1, 4, 7, 0), at(2027, 1, 4, 7, 30), at(2027, 1, 3, 8, 0), DUE)
    assert fleet.sent_to() == ["alpha"]


@pytest.mark.parametrize("content", ["{", '{"handled": [], "waiting": [], "results": {}}',
                                     '{"handled": {"morning": {}}, "waiting": [], "results": {}}'])
def test_an_unreadable_state_file_is_set_aside(fleet, capsys, content):
    fleet.cron(morning="30 7 * * * | 1")
    schedule.state_file().parent.mkdir()
    schedule.state_file().write_text(content)
    rounds(BEFORE, DUE)
    assert fleet.sent_to() == ["alpha"] and "set aside as cron.unreadable" in capsys.readouterr().out
    assert schedule.state_file().with_suffix(".unreadable").read_text() == content


def test_started_counts_as_ready(fleet):
    fleet.cron(morning="30 7 * * * | 1")
    fleet.agent("alpha", "started")
    rounds(BEFORE, DUE)
    assert fleet.sent_to() == ["alpha"]


@pytest.mark.parametrize(("then", "kept"), [
    (f'[morning]\ncron = "30 7 * * *"\nto = "{B}"\ntext = "x"\n', False),  # corrected: the project is not selected any more
    (f'[morning]\ncron = "31 7 * * *"\nto = "{A}"\ntext = "x"\n', False),
    ("", False),  # removed
    ("[", True),  # the file cannot be read: kept, and not sent
], ids=["to", "cron", "removed", "unreadable"])
def test_a_waiting_prompt_follows_the_schedule(fleet, capsys, then, kept):
    fleet.cron(morning="30 7 * * * | 1")
    fleet.agent("alpha", None)
    s = rounds(BEFORE, DUE)
    schedule.file().write_text(then)
    fleet.agent("alpha")
    rounds(DUE + timedelta(seconds=30), scheduler=s)
    assert fleet.typed == [] and bool(schedule.load_state().waiting) is kept
    assert fleet.result("morning", A) == ("waiting" if kept else None)
    assert ("dropped morning-20270104-0630" in capsys.readouterr().out) is not kept


def test_a_broken_project(fleet, monkeypatch):
    status = ClaudeCode.status

    def broken(self):
        if self.project.spec.name == "alpha":
            raise RuntimeError("boom")
        return status(self)

    fleet.cron(morning="30 7 * * * | 1,2")
    monkeypatch.setattr(ClaudeCode, "status", broken)
    rounds(BEFORE, DUE)
    assert fleet.sent_to() == ["beta"] and fleet.result("morning", A) == "failed"
    assert [(e["event"], e["project"]) for e in fleet.audit()] == [("due", A), ("due", B), ("failed", A), ("sent", B)]


@pytest.mark.parametrize("to", ["1,2", "routine=daily"], ids=["uuids", "label"])
def test_an_unreadable_manifest_keeps_the_prompt(fleet, to):
    fleet.cron(morning=f"30 7 * * * | {to}")
    fleet.agent("alpha", None)
    s = rounds(BEFORE, DUE)
    manifest = fleet.root / "alpha/.cl9/project.toml"
    good = manifest.read_bytes()
    manifest.write_bytes(b"\xff\xfe")
    fleet.agent("alpha")
    rounds(DUE + timedelta(minutes=1), scheduler=s)
    assert fleet.sent_to() == ["beta"] and fleet.result("morning", A) == "waiting"
    assert "manifest missing or unreadable" in CliRunner().invoke(main, ["cron", "list"]).output
    manifest.write_bytes(good)
    rounds(DUE + timedelta(minutes=2), scheduler=s)
    assert fleet.sent_to() == ["beta", "alpha"]


def test_an_unexpected_error_after_recording_is_uncertain(fleet, monkeypatch):
    def fail(self, terminal, text):
        raise RuntimeError("boom")

    fleet.cron(morning="30 7 * * * | 1")
    monkeypatch.setattr(Tmux, "send", fail)
    rounds(BEFORE, DUE, DUE + timedelta(seconds=30))
    assert fleet.result("morning", A) == "uncertain" and schedule.load_state().waiting == []


def test_every_command_of_a_round_has_a_timeout(fleet, monkeypatch):
    def hang(argv, **kw):
        assert kw["timeout"] == 10
        raise process.Timeout(argv, kw["timeout"])

    fleet.cron(morning="30 7 * * * | 1")
    monkeypatch.setattr(Tmux, "send", SEND)
    monkeypatch.setattr(terminals, "capture", hang)
    rounds(BEFORE, DUE)
    assert fleet.result("morning", A) == "uncertain" and fleet.msgs("alpha") == [f"{MSG}.sent"]
    monkeypatch.setattr(claude, "capture", hang)
    assert claude.started_of(os.getpid()) == ""


def test_launching_an_agent_has_no_timeout(fleet, monkeypatch):
    """`cl9 start` would take a slow launch for a failed one and forget the agent."""
    seen = []
    monkeypatch.setattr(terminals, "capture", lambda argv, **kw: seen.append(kw["timeout"]) or subprocess.CompletedProcess(argv, 0, "", ""))
    Tmux(Project.load(fleet.root / "alpha")).run(["claude"])
    assert seen == [None]


def test_a_stale_last_round_is_told(fleet):
    fleet.cron(morning="30 7 * * *")
    rounds(at(2020, 1, 6, 7, 0))
    with daemon.locked():
        r = CliRunner().invoke(main, ["cron", "list"])
        assert "the daemon's last round was 2020-01-06" in r.stderr
        status = CliRunner().invoke(main, ["daemon", "status"]).output
        assert "last round: 2020-01-06" in status and "too long ago" in status
        state = schedule.load_state()
        state.last_round = schedule.stamp(datetime.now(UTC))
        schedule.save_state(state)
        assert "last round" not in CliRunner().invoke(main, ["cron", "list"]).stderr
        assert "too long ago" not in CliRunner().invoke(main, ["daemon", "status"]).output


def test_a_new_or_changed_entry_is_not_due_for_the_past(fleet):
    fleet.cron(morning="30 7 * * *")
    rounds(DUE + timedelta(minutes=1))  # new
    fleet.cron(morning="45 7 * * *")
    rounds(at(2027, 1, 4, 8, 0))  # changed, and 7:45 has passed
    assert fleet.typed == []
    rounds(at(2027, 1, 5, 7, 45))
    assert fleet.sent_to() == ["alpha", "beta"]


def test_restart(fleet):
    fleet.cron(morning="30 7 * * *")
    rounds(BEFORE, DUE)
    rounds(DUE + timedelta(minutes=1))  # another daemon
    assert fleet.sent_to() == ["alpha", "beta"]


def test_asleep(fleet):
    fleet.cron(morning="30 7 * * *")
    s = rounds(at(2027, 1, 4, 7, 0))
    rounds(at(2027, 1, 4, 9, 0), at(2027, 1, 4, 9, 0, 30), scheduler=s)
    assert fleet.sent_to() == ["alpha", "beta"]


def test_asleep_over_the_weekend(fleet):
    fleet.cron(morning="30 7 * * *")
    s = rounds(at(2027, 1, 1, 7, 0))
    rounds(at(2027, 1, 4, 8, 0), at(2027, 1, 4, 8, 0, 30), scheduler=s)
    assert fleet.sent_to() == ["alpha", "beta"] and fleet.msgs("alpha") == [f"{MSG}.sent"]


def test_too_late(fleet):
    fleet.cron(morning="30 7 * * *")
    rounds(BEFORE, at(2027, 1, 4, 10, 31))
    assert fleet.typed == [] and fleet.result("morning", A) == fleet.result("morning", B) == "outdated"


@pytest.mark.parametrize("day", [at(2027, 3, 28), at(2027, 10, 31)], ids=["forward", "back"])
@pytest.mark.parametrize("step", [30, 600])
def test_clock_change(fleet, day, step):
    entries = schedule.parse(f'[night]\ncron = "30 2 * * *"\nto = "{A}"\ntext = "x"\n')
    state, t, due = schedule.State(), (day - timedelta(hours=2)).astimezone(UTC), []
    while t < day.astimezone(UTC) + timedelta(hours=8):
        schedule.advance(state, entries, t.astimezone(BERLIN), lambda to: ([A], [], []))
        due += [w.due for w in state.waiting]
        state.waiting = []
        t += timedelta(seconds=step)
    assert len(due) == 1, due


def test_idle(fleet):
    fleet.cron(morning="30 7 * * * | 1")
    rounds(BEFORE, DUE)
    assert fleet.result("morning", A) == "sent"
    assert json.loads((CliRunner().invoke(main, ["broadcast", "--json", "-p", "alpha", "msg", "show", MSG])).stdout)[0]["result"]["sent"]


def test_working(fleet):
    fleet.cron(morning="30 7 * * * | 1")
    fleet.agent("alpha", "working")
    rounds(BEFORE, DUE)
    assert fleet.sent_to() == ["alpha"] and fleet.result("morning", A) == "sent"


def test_a_question_is_open(fleet):
    fleet.cron(morning="30 7 * * * | 1")
    fleet.agent("alpha", "blocked")
    s = rounds(BEFORE, DUE, DUE + timedelta(minutes=5))
    assert fleet.typed == [] and fleet.msgs("alpha") == [] and fleet.result("morning", A) == "waiting"
    fleet.agent("alpha")
    rounds(DUE + timedelta(minutes=10), DUE + timedelta(minutes=11), scheduler=s)
    assert fleet.sent_to() == ["alpha"] and fleet.result("morning", A) == "sent"


@pytest.mark.parametrize("record", [None, "session=S-alpha\npid={pid}\nstarted=another time\nterminal=tmux:%alpha\nstate=idle\n"],
                         ids=["no report yet", "record of an earlier process"])
def test_not_ready_then_ready(fleet, record):
    fleet.cron(morning="30 7 * * *")
    fleet.agent("alpha", None)
    if record:
        (fleet.root / "alpha/.cl9/master.pid").write_text(record.format(pid=os.getpid()))
    s = rounds(BEFORE, DUE, DUE + timedelta(seconds=30))
    assert fleet.sent_to() == ["beta"] and fleet.msgs("alpha") == [] and fleet.result("morning", A) == "waiting"
    fleet.agent("alpha")  # its hook reports
    rounds(DUE + timedelta(minutes=1), DUE + timedelta(minutes=2), scheduler=s)
    assert fleet.sent_to() == ["beta", "alpha"]


def test_a_newer_prompt_replaces_a_waiting_one(fleet):
    fleet.cron(hourly="0 * * * * | 1")
    fleet.agent("alpha", None)
    s = rounds(at(2027, 1, 4, 6, 30), at(2027, 1, 4, 7, 0), at(2027, 1, 4, 8, 0))
    assert [w.msg for w in schedule.load_state().waiting] == ["hourly-20270104-0700"]
    fleet.agent("alpha")
    rounds(at(2027, 1, 4, 8, 1), at(2027, 1, 4, 8, 2), scheduler=s)
    assert fleet.msgs("alpha") == ["hourly-20270104-0700.sent"]


def test_outdated(fleet):
    fleet.cron(morning="30 7 * * * | 1")
    fleet.agent("alpha", None)
    s = rounds(BEFORE, DUE, at(2027, 1, 4, 10, 30))
    assert fleet.result("morning", A) == "waiting"  # 3 hours: still in time
    fleet.agent("alpha")
    rounds(at(2027, 1, 4, 10, 30, 1), at(2027, 1, 4, 10, 31), scheduler=s)
    assert fleet.typed == [] and fleet.msgs("alpha") == []
    assert fleet.result("morning", A) == "outdated" and schedule.load_state().waiting == []


def test_two_entries_at_the_same_time(fleet):
    fleet.cron(one="30 7 * * * | 1", two="30 7 * * * | 1")
    s = rounds(BEFORE, DUE)
    assert [t for _, t in fleet.typed] == ["do one (reply with `cl9 msg reply one-20270104-0630`)"]
    assert fleet.result("two", A) == "waiting"
    rounds(DUE + timedelta(seconds=30), scheduler=s)
    assert len(fleet.typed) == 2 and fleet.result("two", A) == "sent"


def test_killed_while_sending(fleet, monkeypatch):
    class Killed(BaseException):
        pass

    def die(self, terminal, text):
        raise Killed

    fleet.cron(morning="30 7 * * * | 1")
    with monkeypatch.context() as m:
        m.setattr(Tmux, "send", die)
        with pytest.raises(Killed):
            rounds(BEFORE, DUE)
    assert fleet.result("morning", A) == "sending"
    assert daemon.overview(DUE)["entries"][0]["projects"][0]["result"] == "uncertain"  # no daemon runs
    rounds(DUE + timedelta(minutes=1))
    assert fleet.result("morning", A) == "uncertain" and fleet.typed == []


@pytest.mark.parametrize(("reached", "result", "kept"), [(False, "waiting", []), (True, "uncertain", [f"{MSG}.sent"])])
def test_the_screen_fails(fleet, monkeypatch, reached, result, kept):
    def fail(self, terminal, text):
        raise ScreenError("no such pane", reached=reached)

    fleet.cron(morning="30 7 * * * | 1")
    with monkeypatch.context() as m:
        m.setattr(Tmux, "send", fail)
        s = rounds(BEFORE, DUE, DUE + timedelta(seconds=30))
    assert fleet.result("morning", A) == result and fleet.msgs("alpha") == kept
    rounds(DUE + timedelta(minutes=1), scheduler=s)
    assert fleet.sent_to() == ([] if reached else ["alpha"])  # what surely did not arrive is tried again


def test_waiting_prompts_use_the_entry_as_it_is_now(fleet):
    fleet.cron(morning="30 7 * * * | 1", other="30 7 * * * | 2")
    fleet.agent("alpha", None)
    fleet.agent("beta", None)
    s = rounds(BEFORE, DUE)
    schedule.file().write_text(f'[morning]\ncron = "30 7 * * *"\nto = "{A}"\ntext = "changed"\n')  # `other` is gone
    fleet.agent("alpha")
    fleet.agent("beta")
    rounds(DUE + timedelta(minutes=1), scheduler=s)
    assert fleet.typed == [("alpha", f"changed (reply with `cl9 msg reply {MSG}`)")]
    assert schedule.load_state().waiting == [] and "other" not in schedule.load_state().results


def test_cron_list_without_a_daemon(fleet):
    fleet.cron(morning="30 7 * * *")
    r = CliRunner().invoke(main, ["cron", "list"])
    assert r.exit_code == 0 and "morning: cron '30 7 * * *', to routine=daily, next " in r.output
    assert "no daemon runs, nothing will be sent" in r.stderr
    assert not schedule.state_file().exists() and not daemon.lock_file().exists()


def test_cron_list_tells_what_happened(fleet):
    fleet.cron(morning="30 7 * * *")
    fleet.agent("beta", None)
    rounds(BEFORE, DUE)
    with daemon.locked():
        data = json.loads(CliRunner().invoke(main, ["cron", "list", "--json"]).stdout)
    assert data["daemon"] and data["error"] is None
    [entry] = data["entries"]
    assert (entry["cron"], entry["to"]) == ("30 7 * * *", "routine=daily") and entry["next"]
    assert [(p["name"], p["result"], p["msg"], p["time"]) for p in entry["projects"]] == [
        ("alpha", "sent", MSG, "2027-01-04T06:30:00Z"), ("beta", "waiting", MSG, "2027-01-04T06:30:00Z")]


def test_one_daemon_holds_the_lock(fleet):
    assert not daemon.running()
    with daemon.locked():
        assert daemon.running()
        with pytest.raises(Exception, match="a daemon already runs"), daemon.locked():
            pass
    assert not daemon.running()


# ---- what must not end the scheduler, and the logs --------------------------------------------------

def test_a_failing_round_does_not_end_later_rounds(fleet, monkeypatch):
    """Neither the state nor the log can be written, as on a full disk; then there is space again."""
    done, seen = threading.Event(), []

    def full(*a, **kw):
        raise OSError(28, "No space left on device")

    def round_(self, now, stop):
        seen.append(now)
        if len(seen) == 1:
            schedule.save_state(schedule.State())
        done.set()
        stop.set()

    monkeypatch.setattr(daemon.Scheduler, "round", round_)
    monkeypatch.setattr(schedule, "save_state", full)
    monkeypatch.setattr("builtins.print", full)
    t = threading.Thread(target=daemon._schedule, args=(threading.Event(), 0.01), daemon=True)
    t.start()
    t.join(10)
    assert done.is_set() and len(seen) == 2


def test_a_system_error_keeps_the_state(fleet, monkeypatch):
    fleet.cron(morning="30 7 * * * | 1")
    fleet.agent("alpha", None)
    s = rounds(BEFORE, DUE)
    before = schedule.state_file().read_text()
    read = Path.read_text

    def too_many(self, *a, **kw):
        if self == schedule.state_file():
            raise OSError(24, "Too many open files")
        return read(self, *a, **kw)

    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", too_many)
        with pytest.raises(schedule.ScheduleError):
            rounds(DUE + timedelta(seconds=30), scheduler=s)
    assert schedule.state_file().read_text() == before
    fleet.agent("alpha")
    rounds(DUE + timedelta(minutes=1), scheduler=s)
    assert fleet.sent_to() == ["alpha"]


def test_the_history_of_a_prompt(fleet):
    fleet.cron(morning="30 7 * * * | 1")
    fleet.agent("alpha", None)
    s = rounds(BEFORE, DUE, DUE + timedelta(seconds=30), DUE + timedelta(minutes=1))
    fleet.agent("alpha")
    rounds(DUE + timedelta(hours=1), scheduler=s)
    assert [(e["event"], e["detail"], e["time"]) for e in fleet.audit()] == [
        ("due", "", "2027-01-04T06:30:00Z"), ("waiting", "the agent is not ready", "2027-01-04T06:30:00Z"),
        ("sent", "", "2027-01-04T07:30:00Z")]
    assert {(e["entry"], e["project"], e["msg"]) for e in fleet.audit()} == {("morning", A, MSG)}
    assert "do morning" not in audit.file().read_text()


def event(n: int = 0, detail: str = "") -> schedule.Event:
    return schedule.Event("sent", "morning", str(n), MSG, detail)


def test_the_audit_log_is_bounded(fleet):
    audit.record([event(n) for n in range(10_000)], DUE)
    audit.record([event(10_000, "x" * 9999)], DUE)
    log = fleet.audit()
    assert len(log) == 10_000 and (log[0]["project"], log[-1]["project"]) == ("1", "10000") and len(log[-1]["detail"]) == 500
    audit.record([], DUE + timedelta(days=29))
    assert len(fleet.audit()) == 10_000
    rounds(DUE + timedelta(days=31))  # nothing is due
    assert fleet.audit() == []


def test_an_audit_log_that_cannot_be_written(fleet, capsys):
    env_cache = audit.file().parent
    env_cache.parent.mkdir(exist_ok=True)
    env_cache.write_text("a file where the folder should be")
    fleet.cron(morning="30 7 * * * | 1")
    rounds(BEFORE, DUE)
    assert fleet.sent_to() == ["alpha"] and "cannot write the audit log" in capsys.readouterr().out


def test_no_round_finished_yet(fleet):
    fleet.cron(morning="30 7 * * *")
    with daemon.locked():
        assert "has not finished a round yet" in CliRunner().invoke(main, ["cron", "list"]).stderr


def test_the_daemons_log_starts_anew_when_it_is_full(fleet):
    log = daemon.log_file()
    log.parent.mkdir(parents=True)
    log.write_text("x" * (daemon.LOG_SIZE + 1))
    code = "from cl9 import daemon; daemon.trim_log(); daemon.say('next')"
    with log.open("a") as out:
        subprocess.run([sys.executable, "-c", code], stdout=out, check=True)
    assert log.read_text().endswith(" next\n") and log.stat().st_size < 100
    assert log.with_suffix(".log.1").stat().st_size == daemon.LOG_SIZE + 1
