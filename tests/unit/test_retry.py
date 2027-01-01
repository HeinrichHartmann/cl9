import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from cl9 import retry
from cl9.providers import github_issues, linear, repo


def test_what_passes():
    assert retry.trouble("GitHub", "API rate limit exceeded for user ID 1. (HTTP 403)").refused
    assert retry.trouble("GitHub", "Too Many Requests (HTTP 429)").refused
    assert not retry.trouble("GitHub", "error connecting to api.github.com\ncheck your internet connection").refused
    assert retry.trouble("GitHub", "x (HTTP 403)", {"retry-after": "30"}).after == 30
    for real in ("Not Found (HTTP 404)", "Validation Failed (HTTP 422)", "Bad credentials (HTTP 401)",
                 "GraphQL: Could not resolve to a Repository with the name 'a/b'."):
        assert retry.trouble("GitHub", real) is None


@pytest.fixture
def instant(monkeypatch):
    """No real waits; they still count towards the patience."""
    monkeypatch.setenv("CL9_RETRY_SCALE", "0")
    monkeypatch.setenv("CL9_GH_PACE", "0")


def test_the_headers_of_an_answer():
    out = "HTTP/2.0 403 Forbidden\r\nRetry-After: 30\r\nX-RateLimit-Remaining:0\r\nDate: Fri, 01 Jan 2027 10:00:00 GMT\r\n\r\n{\"a\":\n\n1}"
    headers, body = repo._headers(out)
    assert headers == {"retry-after": "30", "x-ratelimit-remaining": "0", "date": "Fri, 01 Jan 2027 10:00:00 GMT"}
    assert body == '{"a":\n\n1}'
    assert repo._headers('{"a": 1}') == ({}, '{"a": 1}')


def test_the_time_the_rate_limit_ends(monkeypatch):
    monkeypatch.setattr(retry.time, "time", lambda: 1000.0)
    at = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1090"}
    t = retry.trouble("GitHub", "x (HTTP 403)", at)
    assert t and t.refused and t.after == 90
    assert retry.trouble("GitHub", "x (HTTP 403)", {**at, "x-ratelimit-reset": "900"}).after == 1  # already over
    assert retry.trouble("GitHub", "x (HTTP 403)", {**at, "retry-after": "5"}).after == 5
    assert retry.trouble("GitHub", "x (HTTP 403)", {**at, "x-ratelimit-remaining": "7"}) is None


def failing(times, said="Bad Gateway (HTTP 502)"):
    """Fails `times` times, then answers; `calls` counts."""
    def ask(*args, **kwargs):
        ask.calls.append(args)
        if len(ask.calls) <= times:
            raise repo.GhError(said, retry.trouble("GitHub", said))
        return json.dumps({"visibility": "private", "login": "me", "html_url": "u"})
    ask.calls = []
    return ask


def test_nested_retries_share_one_time(instant):
    inner = failing(99)
    outer = []

    def work():
        outer.append(1)
        retry.again(inner)

    with retry.patient(20), pytest.raises(repo.GhError) as e:
        retry.again(work)
    assert e.value.given_up and len(outer) == 1  # given up inside: not started over outside
    assert len(inner.calls) == 4  # waits of about 2, 4 and 8 s; 16 more would be past the 20


@pytest.fixture
def issues(monkeypatch):
    tasks = github_issues.GitHubIssues(SimpleNamespace(environment=SimpleNamespace(vars=dict), path=Path()))
    monkeypatch.setattr(tasks, "_repo", lambda: "me/garden")
    return tasks


@pytest.mark.parametrize("method,sent", [("POST", 1), ("PATCH", 2)])
def test_a_write_that_creates_is_not_resent_after_a_server_error(instant, monkeypatch, issues, method, sent):
    gh = failing(1)
    monkeypatch.setattr(github_issues, "call", gh)
    if sent == 1:
        with pytest.raises(repo.GhError):
            issues._write(method, "repos/me/garden/issues", title="t")
    else:
        issues._write(method, "repos/me/garden/issues/1", state="closed")
    assert len(gh.calls) == sent


def test_task_create_is_not_resent_after_a_server_error(instant, monkeypatch, issues):
    calls = []

    def gh(vars, *args, **kwargs):
        calls.append(args)
        if "POST" in args:
            raise repo.GhError("x (HTTP 502)", retry.trouble("GitHub", "x (HTTP 502)"))
        return '{"visibility": "private"}'

    monkeypatch.setattr(github_issues, "call", gh)
    with pytest.raises(repo.GhError):
        issues.create("title", "text")
    assert sum("POST" in a for a in calls) == 1


@pytest.mark.parametrize("query,sent", [("query { x }", 2), ("mutation { x }", 1)])
def test_linear_asks_again_once_when_one_answer_fails(instant, monkeypatch, query, sent):
    calls = []

    def run(*args):
        calls.append(args)
        return SimpleNamespace(returncode=int(len(calls) == 1), stdout='{"data": {}}' if len(calls) > 1 else "", stderr="HTTP 502")

    tasks = linear.Linear(SimpleNamespace())
    monkeypatch.setattr(tasks, "_linear", run)
    if sent == 1:
        with pytest.raises(retry.Passing):
            tasks._api(query)
    else:
        assert tasks._api(query) == {"data": {}}
    assert len(calls) == sent
