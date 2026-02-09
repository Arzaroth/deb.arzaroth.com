import os
import sys
from pathlib import Path

ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import apt_mirror.keyring as keyring  # noqa: E402


def test_build_keyring_deb_with_binary_key(monkeypatch, tmp_path: Path):
    key_file = tmp_path / "repo.gpg"
    key_file.write_bytes(b"key")
    calls = []

    def fake_dpkg(work_dir, pkg_dir):
        calls.append((work_dir, pkg_dir))
        deb = Path(work_dir) / "pkg.deb"
        deb.write_bytes(b"deb")
        return deb

    monkeypatch.setattr(keyring, "docker_dpkg_build", fake_dpkg)

    out = keyring.build_keyring_deb(
        key_file=key_file,
        out_dir=tmp_path,
        version="1.0.0",
        package_name="arzaroth-archive-keyring",
        maintainer="deb-party <maintainers@example.invalid>",
        description="Archive keyring",
    )

    assert out.name == "arzaroth-archive-keyring_1.0.0_all.deb"
    assert out.exists()
    assert calls


def test_build_keyring_deb_dearmors_ascii_key(monkeypatch, tmp_path: Path):
    key_file = tmp_path / "repo.asc"
    key_file.write_text("armored", encoding="utf-8")
    called = []

    def fake_run(cmd, check, timeout):
        called.append(cmd)
        out_index = cmd.index("--output") + 1
        Path(cmd[out_index]).write_bytes(b"gpg")

    def fake_dpkg(work_dir, pkg_dir):
        deb = Path(work_dir) / "pkg.deb"
        deb.write_bytes(b"deb")
        return deb

    monkeypatch.setattr(keyring.subprocess, "run", fake_run)
    monkeypatch.setattr(keyring, "docker_dpkg_build", fake_dpkg)

    keyring.build_keyring_deb(
        key_file=key_file,
        out_dir=tmp_path,
        version="1.0.0",
        package_name="arzaroth-archive-keyring",
        maintainer="deb-party <maintainers@example.invalid>",
        description="Archive keyring",
    )

    assert called
    assert called[0][:4] == ["gpg", "--batch", "--yes", "--dearmor"]


def test_build_keyring_deb_returns_existing_file(tmp_path: Path):
    existing = tmp_path / "arzaroth-archive-keyring_1.0.0_all.deb"
    existing.write_bytes(b"deb")

    out = keyring.build_keyring_deb(
        key_file=tmp_path / "repo.gpg",
        out_dir=tmp_path,
        version="1.0.0",
        package_name="arzaroth-archive-keyring",
        maintainer="deb-party <maintainers@example.invalid>",
        description="Archive keyring",
    )

    assert out == existing
