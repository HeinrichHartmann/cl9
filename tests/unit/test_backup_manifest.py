"""The words of `[backup]` (ADR 0028): which locations say by themselves where they point, and what each needs."""

import pytest

from cl9.manifest import Manifest, backup_secrets, location_problem


@pytest.mark.parametrize("location", ["s3:https://storage.invalid/bucket", "s3:http://storage.invalid:9000/bucket/a/b", "rest:https://storage.invalid/",
                                      "sftp://me@host/backups", "sftp:me@host:backups", "/srv/backups", "local:/srv/backups"])
def test_a_full_location(location):
    assert location_problem(location) == ""


@pytest.mark.parametrize("location", ["", "bucket", "b2:bucket", "s3:bucket", "s3:storage.invalid/bucket", "s3:https://storage.invalid",
                                      "azure:c:/x", "gs:b:/x", "rclone:r:x", "relative/path", "~/backups", "rest:https://me:secret@host/"])
def test_what_is_refused(location):
    assert location_problem(location)


def test_the_secrets_a_location_needs():
    assert backup_secrets("/srv/backups") == ("BACKUP_RESTIC_PASSWORD",)
    assert backup_secrets("s3:https://storage.invalid/b") == ("BACKUP_RESTIC_PASSWORD", "BACKUP_AWS_ACCESS_KEY_ID", "BACKUP_AWS_SECRET_ACCESS_KEY")


def test_the_manifest_keeps_the_section_and_writes_none_of_its_own():
    plain = Manifest(name="p", type="research")
    assert "[backup]" not in plain.to_toml()
    with_one = Manifest(name="p", type="research", backup="restic", backup_location="/srv/b", backup_exclude=["trash"])
    again = Manifest.parse(with_one.to_toml())
    assert (again.backup, again.backup_location, again.backup_exclude) == ("restic", "/srv/b", ["trash"])
    with_one.backup_exclude = ["../x"]
    assert any("backup.exclude" in p for p in with_one.problems())
