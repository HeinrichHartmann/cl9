import subprocess
import time

from conftest import FAKE_CLAUDE


def start(*args, cwd=None, env=None):
    return subprocess.Popen([str(FAKE_CLAUDE), *args], cwd=cwd, env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)


def test_starts_fast_and_banner_shows_the_resumed_id(sandbox):
    t = time.monotonic()
    p = start("--resume", "abc", env=sandbox.env)
    banner = p.stdout.readline()
    assert time.monotonic() - t < 1
    assert "fake-claude" in banner and "session abc" in banner
    p.terminate()
    assert p.wait(timeout=2) == 0


def test_new_session_id_when_not_resumed(sandbox):
    p = start(env=sandbox.env)
    banner = p.stdout.readline()
    p.terminate()
    p.wait(timeout=2)
    assert banner.startswith("fake-claude session fake-")
