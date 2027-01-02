"""Standard 7: `cl9.toml` laid out after Kubernetes manifests (ADR 0034), and the migration to it."""

import json
import tomllib

OLD = """# cl9 project manifest (see `cl9 doctor`)
standard = 6
uuid = "{uuid}"
name = "old"
type = "development"
parent = "boss"

[agent]
provider = "claude"
args = []

[screen]
manager = "herdr"
space = ""
editor = ""
wrap = ["caffeinate", "-i"]

[tools]
cli = []

[tasks]
provider = "none"

[storage]
provider = "git"

[secrets]
provider = "none"

[isolation]
provider = "none"

[labels]
"status" = "active"
"team" = "x"
"""


def standard6(sandbox):
    p = sandbox.project("old", type="development", tasks_provider="none")
    uuid = tomllib.loads((p / "cl9.toml").read_text())["metadata"]["uuid"]
    (p / "cl9.toml").write_text(OLD.format(uuid=uuid))
    brief = (p / "AGENTS.md").read_text()
    start, end = brief.index("## Purpose"), brief.index("## How to work here")
    (p / "AGENTS.md").write_text(brief[:start] + "## Purpose\nStudy old things.\n\n" + brief[end:])
    return p, uuid


def test_the_migration_and_what_follows_it(sandbox):
    p, uuid = standard6(sandbox)
    brief = (p / "AGENTS.md").read_text()
    assert "standard 6 < 7" in sandbox.cl9("doctor", cwd=p, check=False).stdout

    out = sandbox.cl9("doctor", "--fix", cwd=p, check=False).stdout
    assert "copied the purpose from `## Purpose` of AGENTS.md" in out
    assert 'dropped `screen.wrap`, which said ["caffeinate", "-i"]' in out and "screen.editor" not in out
    data = tomllib.loads((p / "cl9.toml").read_text())
    assert (data["apiVersion"], data["kind"]) == ("cl9/v7", "Project")
    assert data["metadata"] == {"uuid": uuid, "name": "old", "purpose": "Study old things.\n",
                                "labels": {"type": "development", "parent": "boss", "status": "active", "team": "x"}}
    assert data["spec"] == {"agent": {"provider": "claude"}, "screen": {"manager": "herdr"}, "tasks": {"provider": "none"},
                            "storage": {"provider": "git"}, "isolation": {"provider": "none"}}
    assert (p / "AGENTS.md").read_text() == brief
    assert "Purpose: Study old things." in (p / ".cl9/AGENTS.md").read_text()
    assert next(f.read_text() for f in p.glob(".cl9/local/backups/*/cl9.toml")) == OLD.format(uuid=uuid)

    text = (p / "cl9.toml").read_text()
    assert "# [spec.snapshot]" in text and '# args = ["--model", "opus"]' in text
    text = text.replace("# [spec.tools]", "# a note of mine\n# [spec.tools]")
    (p / "cl9.toml").write_text(text)
    again = sandbox.cl9("doctor", "--fix", cwd=p, check=False).stdout
    assert "cl9.toml" not in again.split("warn")[0] and (p / "cl9.toml").read_text() == text

    for label, found in (("type=development", ["old"]), ("parent=boss", ["old"]), ("team=x", ["old"]), ("type=domain", [])):
        r = sandbox.cl9("broadcast", "-l", label, "--json", "info", check=False)
        assert [e["name"] for e in json.loads(r.stdout or "[]")] == found, (label, r.stdout, r.stderr)


def test_a_label_that_contradicts_the_type_is_left_to_the_owner(sandbox):
    p, uuid = standard6(sandbox)
    old = OLD.format(uuid=uuid) + 'type = "domain"\n'
    (p / "cl9.toml").write_text(old)
    r = sandbox.cl9("doctor", "--fix", cwd=p, check=False)
    assert r.returncode == 1 and "`type` twice" in r.stdout and (p / "cl9.toml").read_text() == old
