"""The layout of `cl9.toml`, version 7 (ADR 0034): round trip, defaults as comments, changes that leave the rest alone."""

import tomllib

import pytest

from cl9 import textfile
from cl9.manifest import AgentSpec, Manifest, ManifestError
from cl9.migrations import m0007

FULL = Manifest(name="assistant", type="domain", parent="mayor", uuid="u-1", purpose='Mail and "notes"\n\\ of the household.',
                agent=AgentSpec("claude", ["--model", "opus"]), screen_manager="tmux", screen_space="home", tools=["gh", "jq"],
                tasks_provider="linear", environment="mise", secrets="envdir", isolation="nono", isolation_preset="global-read",
                snapshot="restic", snapshot_location="/srv/b", storage="github", visibility="private", pages=False,
                labels={"status": "active", "odd key": "v"})


def test_everything_survives_a_round_trip():
    assert Manifest.parse(FULL.to_toml()) == FULL


def test_the_least_a_project_needs():
    m = Manifest.parse('apiVersion = "cl9/v7"\nkind = "Project"\n[metadata]\nuuid = "u"\nname = "notes"\n'
                       '[metadata.labels]\ntype = "project"\n')
    assert (m.storage, m.secrets, m.isolation, m.snapshot, m.agent.provider, m.purpose) == ("none", "none", "", "", "claude", "")
    assert not m.problems()


def test_defaults_are_comments_and_not_values():
    text = Manifest(name="n", type="project", uuid="u", secrets="none").to_toml()
    data = tomllib.loads(text)
    assert sorted(data["spec"]) == ["agent", "screen", "storage", "tasks"]
    assert data["spec"]["agent"] == {"provider": "claude"} and data["metadata"]["labels"] == {"type": "project"}
    for line in ('# status = "active"', '# parent = "NAME"', '# args = ["--model", "opus"]', '# space = "NAME"', "# [spec.isolation]",
                 '# provider = "nono"', "# [spec.snapshot]", "# [spec.tools]", "# [spec.secrets]", '# purpose = """'):
        assert line in text


@pytest.mark.parametrize(("text", "says"), [
    ('apiVersion = "cl9/v6"\nkind = "Project"\n', "apiVersion"), ('apiVersion = "cl9/v7"\nkind = "Node"\n', "kind")])
def test_what_is_not_this_format(text, says):
    with pytest.raises(ManifestError, match=says):
        Manifest.parse(text)


def test_a_table_outside_the_layout_is_said():
    m = Manifest.parse(FULL.to_toml() + '\n[isolation]\nprovider = "nono"\n')
    assert any("`[isolation]` is no part" in p for p in m.problems())


def test_a_change_leaves_comments_and_order_as_they_are(tmp_path):
    f = tmp_path / "cl9.toml"
    mine = Manifest(name="n", type="project", uuid="u", secrets="none").to_toml().replace(
        "# cl9 project manifest", "# mine, and the cl9 project manifest")
    textfile.write(f, mine.replace("\n", "\r\n"))
    m = Manifest.load(tmp_path)
    m.save(tmp_path)
    assert f.read_bytes() == mine.replace("\n", "\r\n").encode()  # nothing changed, nothing written
    m.labels["status"] = "inactive"
    m.isolation, m.tasks_provider, m.purpose = "none", "github", "Two\nlines."
    m.save(tmp_path)
    assert Manifest.load(tmp_path) == m
    text = f.read_bytes().decode()
    assert "\r\n" in text and "\n" not in text.replace("\r\n", "")
    for kept in ("# mine", '# parent = "NAME"', "# [spec.snapshot]", "active | inactive", "github | beads"):
        assert kept in text
    assert '# status = "active"' not in text  # the example made way
    m.isolation, m.purpose = "", ""
    del m.labels["status"]
    m.save(tmp_path)
    assert Manifest.load(tmp_path) == m


def test_the_purpose_section_of_a_brief(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# p\n\n## Purpose\nKeep notes.\n- all of them\n\n## Rules\nNone.\n")
    assert m0007._purpose(tmp_path) == "Keep notes.\n- all of them"
    (tmp_path / "AGENTS.md").write_text(f"## Purpose\n{m0007.PLACEHOLDER}\n\n## Rules\n")
    assert m0007._purpose(tmp_path) == ""
