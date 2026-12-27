"""`daemon.toml`: where cl9d serves the web UI (ADR 0018 §5)."""

import pytest

from cl9 import listen


def test_the_default_is_this_machine(tmp_path, monkeypatch):
    monkeypatch.setenv("CL9_HOME", str(tmp_path))
    assert listen.load() == listen.Listen(8790, ("127.0.0.1",))


def test_several_addresses():
    where = listen.parse('port = 9000\nlisten = ["127.0.0.1", "100.64.0.1", "::1", "127.0.0.1"]')
    assert where.urls() == ["http://127.0.0.1:9000/", "http://100.64.0.1:9000/", "http://[::1]:9000/"]


@pytest.mark.parametrize("text", [
    'listen = ["0.0.0.0"]', 'listen = ["::"]', 'listen = ["::ffff:0.0.0.0"]', 'listen = [""]', 'listen = ["localhost"]', "listen = []",
    'listen = "127.0.0.1"', "listen = [1]", 'port = "8790"', "port = true", "port = 70000", 'host = "127.0.0.1"', "["])
def test_what_is_refused(text):
    with pytest.raises(ValueError):
        listen.parse(text)
