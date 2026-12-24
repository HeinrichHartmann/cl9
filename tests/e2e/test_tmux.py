import os
from pathlib import Path

from conftest import FAKE_CLAUDE


def default_socket() -> Path:
    base = Path(os.environ.get("TMUX_TMPDIR") or "/tmp") / f"tmux-{os.getuid()}" / "default"
    return base


def snap(p: Path):
    return (p.stat().st_ino, p.stat().st_mtime_ns) if p.exists() else None


def test_fake_runs_in_a_private_tmux_pane(sandbox, tmux):
    before = snap(default_socket())
    pane = tmux.start("t", f"{FAKE_CLAUDE} --resume abc", cwd=sandbox.root)
    screen = tmux.wait_for_text(pane, "session abc")
    assert "fake-claude" in screen
    assert [p["id"] for p in tmux.panes()] == [pane]
    tmux.send(pane, "hello")
    tmux.wait_for_text(pane, "fake-claude: ok")
    tmux.kill()  # a "reboot": the server and the fake are gone
    assert tmux.run("list-panes", "-a", check=False).returncode != 0
    assert snap(default_socket()) == before  # the owner's tmux was never touched
