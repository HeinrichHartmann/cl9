"""Output that may be anything is not kept whole."""

import sys

from cl9.providers import process


def test_only_the_ends_of_stderr_are_kept(tmp_path):
    loud = "import sys; sys.stderr.write('start' + 'x' * 10_000_000 + 'end'); sys.stdout.write('out')"
    with (tmp_path / "out").open("wb") as out:
        r = process.piped([sys.executable, "-c", loud], None, out)
    assert r.returncode == 0 and r.stderr.startswith("start") and r.stderr.endswith("end") and len(r.stderr) < 20000
    assert (tmp_path / "out").read_text() == "out"
