import os
import sys
from pathlib import Path


ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import apt_mirror.doctor as doctor  # noqa: E402


def test_parse_endpoint_root_and_exit_code():
    cfg = {
        "FileSystemPublishEndpoints": {
            "local": {
                "rootDir": "/srv/deb",
            }
        }
    }
    assert doctor._parse_endpoint_root(cfg, "filesystem:local:.") == Path("/srv/deb")
    assert doctor._parse_endpoint_root(cfg, "filesystem:local:prefix") == Path(
        "/srv/deb/prefix"
    )

    issues = [doctor.DoctorIssue("ok", "x", "y")]
    assert doctor.exit_code_for(issues) == 0
    assert doctor.exit_code_for(issues + [doctor.DoctorIssue("error", "e", "z")]) == 1


def test_run_checks_missing_inputs(tmp_path: Path):
    bad_config = tmp_path / "missing.json"
    issues = doctor.run_checks(
        aptly_config_path=bad_config,
        aptly_endpoint="filesystem:local:.",
        distribution="all",
        expected_keyring=tmp_path / "keyring.gpg",
        warn_days=30,
    )
    assert issues and issues[0].level == "error"


def test_run_checks_happy_path_with_mocks(monkeypatch, tmp_path: Path):
    cfg_path = tmp_path / "aptly.json"
    cfg_path.write_text(
        '{"gpgKey":"ABCDEF1234567890","FileSystemPublishEndpoints":{"local":{"rootDir":"'
        + str(tmp_path)
        + '"}}}',
        encoding="utf-8",
    )
    dists = tmp_path / "dists" / "all"
    dists.mkdir(parents=True)
    (dists / "InRelease").write_text("signed", encoding="utf-8")
    keyring = tmp_path / "repo.gpg"
    keyring.write_bytes(b"k")

    monkeypatch.setattr(
        doctor,
        "_read_key_status",
        lambda key_id: doctor.KeyStatus(key_id, "ABCDEF1234567890", None),
    )
    monkeypatch.setattr(
        doctor,
        "_verify_inrelease",
        lambda inrelease, kr: (True, "ABCDEF1234567890", "ok"),
    )

    issues = doctor.run_checks(
        aptly_config_path=cfg_path,
        aptly_endpoint="filesystem:local:.",
        distribution="all",
        expected_keyring=keyring,
        warn_days=30,
    )
    assert any(i.check == "gpg-key" and i.level == "ok" for i in issues)
    assert any(i.check == "signing-key-match" and i.level == "ok" for i in issues)
