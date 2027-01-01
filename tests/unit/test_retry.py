from cl9 import retry


def test_what_passes():
    assert retry.trouble("GitHub", "API rate limit exceeded for user ID 1. (HTTP 403)").refused
    assert retry.trouble("GitHub", "Too Many Requests (HTTP 429)").refused
    assert not retry.trouble("GitHub", "error connecting to api.github.com\ncheck your internet connection").refused
    assert retry.trouble("GitHub", "x (HTTP 403)", {"retry-after": "30"}).after == 30
    for real in ("Not Found (HTTP 404)", "Validation Failed (HTTP 422)", "Bad credentials (HTTP 401)",
                 "GraphQL: Could not resolve to a Repository with the name 'a/b'."):
        assert retry.trouble("GitHub", real) is None
