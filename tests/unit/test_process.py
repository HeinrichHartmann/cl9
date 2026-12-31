"""Output that may be anything is not kept whole."""

import sys

from cl9.providers import process


def test_only_the_ends_of_stderr_are_kept():
    loud = "import sys; sys.stderr.write('start' + 'x' * 10_000_000 + 'end'); sys.stdout.write('out')"
    r = process.bounded([sys.executable, "-c", loud], 1000, 60)
    assert r.returncode == 0 and r.stderr.startswith("start") and r.stderr.endswith("end") and len(r.stderr) < 20000
    assert r.stdout == "out"
