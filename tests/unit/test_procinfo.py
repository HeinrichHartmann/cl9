"""The kernel's answers about a process, on Linux and macOS alike."""

import calendar
import subprocess
import time

from cl9 import procinfo


def test_start_time_and_command_line_of_a_process():
    before = int(time.time())
    p = subprocess.Popen(["sleep", "30", "31"])
    try:
        at = calendar.timegm(time.strptime(procinfo.started_of(p.pid), "%a %b %d %H:%M:%S %Y"))
        assert before - 2 <= at <= time.time() + 2  # whole seconds, and Linux gives its boot time in them too
        assert procinfo.args_of(p.pid).endswith("sleep 30 31")
    finally:
        p.kill()
        p.wait()
    assert procinfo.started_of(p.pid) == "" and procinfo.args_of(p.pid) == ""
