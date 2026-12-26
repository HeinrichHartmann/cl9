import json

import pytest

from cl9.project import Project
from cl9.ui.live import Live


@pytest.mark.real_bd
def test_signature_changes_on_writes_and_never_on_the_uis_reads(sandbox):
    """The UI watches the task database by its content: every write must show, its own reads must not."""
    sandbox.use_real_bd()
    p = sandbox.project("tasks", tasks_provider="beads")
    beads_signature = lambda p: Project.load(p).tasks._signature()
    bd = lambda *a: sandbox.run(["bd", *a], cwd=p).stdout
    a, b = (json.loads(bd("create", t, "--json"))["id"] for t in ("one", "two"))
    assert beads_signature(p)
    for read in (["list", "--all", "--json"], ["ready", "--json"], ["comments", a, "--json"]):
        before, touched = beads_signature(p), (p / ".beads/last-touched").stat().st_mtime_ns
        bd(*read)
        assert (beads_signature(p), (p / ".beads/last-touched").stat().st_mtime_ns) == (before, touched), read
    lv = Live(Project.load(p))
    lv.tasks()
    lv.subscribe()
    for write in (["label", "add", a, "x"], ["comments", "add", a, "hi"], ["dep", "add", a, b], ["close", b], ["reopen", b],
                  ["defer", b], ["undefer", b], ["update", b, "--title", "z"], ["delete", b, "--force"]):
        before = beads_signature(p)
        bd(*write)
        assert beads_signature(p) != before, write
        assert [e["type"] for e in lv.poll()] == ["tasks"] and lv.poll() == [], write
