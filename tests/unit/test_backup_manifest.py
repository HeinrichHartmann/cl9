"""The words of `[snapshot]` (ADR 0028): which locations say by themselves where they point, and what each needs."""

import pytest

from cl9.manifest import Manifest, location_problem, snapshot_secrets


@pytest.mark.parametrize("location", ["s3:https://storage.invalid/bucket", "s3:http://storage.invalid:9000/bucket/a/b", "rest:https://storage.invalid/",
                                      "sftp://me@host/backups", "sftp:me@host:backups", "/srv/backups", "local:/srv/backups"])
def test_a_full_location(location):
    assert location_problem(location) == ""


@pytest.mark.parametrize("location", ["", "bucket", "b2:bucket", "s3:bucket", "s3:storage.invalid/bucket", "s3:https://storage.invalid",
                                      "azure:c:/x", "gs:b:/x", "rclone:r:x", "relative/path", "~/backups", "rest:https://me:secret@host/"])
def test_what_is_refused(location):
    assert location_problem(location)


def test_the_secrets_a_location_needs():
    assert snapshot_secrets("/srv/backups") == ("SNAPSHOT_RESTIC_PASSWORD",)
    assert snapshot_secrets("s3:https://storage.invalid/b") == ("SNAPSHOT_RESTIC_PASSWORD", "SNAPSHOT_AWS_ACCESS_KEY_ID", "SNAPSHOT_AWS_SECRET_ACCESS_KEY")


def test_the_manifest_keeps_the_section_and_writes_none_of_its_own():
    plain = Manifest(name="p", type="research")
    assert "[snapshot]" not in plain.to_toml()
    with_one = Manifest(name="p", type="research", snapshot="restic", snapshot_location="/srv/b", snapshot_exclude=["trash"])
    again = Manifest.parse(with_one.to_toml())
    assert (again.snapshot, again.snapshot_location, again.snapshot_exclude) == ("restic", "/srv/b", ["trash"])
    with_one.snapshot_exclude = ["../x"]
    assert any("snapshot.exclude" in p for p in with_one.problems())
