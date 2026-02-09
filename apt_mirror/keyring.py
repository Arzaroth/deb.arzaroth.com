"""Build a Debian keyring package for repository distribution."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from .constants import SUBPROCESS_TIMEOUT
from .package import docker_dpkg_build


def _dearmor_key(key_file: Path, work_dir: Path, package_name: str) -> Path:
    out_key = work_dir / f"{package_name}.gpg"
    if key_file.suffix.lower() == ".gpg":
        shutil.copy2(key_file, out_key)
        return out_key

    cmd = [
        "gpg",
        "--batch",
        "--yes",
        "--dearmor",
        "--output",
        str(out_key),
        str(key_file),
    ]
    subprocess.run(cmd, check=True, timeout=SUBPROCESS_TIMEOUT)
    return out_key


def _write_control(
    control_path: Path,
    package_name: str,
    version: str,
    maintainer: str,
    description: str,
) -> None:
    control_path.parent.mkdir(parents=True, exist_ok=True)
    content = [
        f"Package: {package_name}",
        f"Version: {version}",
        "Section: admin",
        "Priority: optional",
        "Architecture: all",
        f"Maintainer: {maintainer}",
        f"Description: {description}",
        "",
    ]
    control_path.write_text("\n".join(content), encoding="utf-8")


def build_keyring_deb(
    key_file: Path,
    out_dir: Path,
    version: str,
    package_name: str,
    maintainer: str,
    description: str,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)

    dest = out_dir / f"{package_name}_{version}_all.deb"
    if dest.exists():
        return dest

    with tempfile.TemporaryDirectory(prefix="keyring-pkg-") as tmp:
        tmp_path = Path(tmp)
        pkg_dir = tmp_path / "pkg"

        dearmored = _dearmor_key(key_file, tmp_path, package_name)

        keyring_dir = pkg_dir / "usr" / "share" / "keyrings"
        keyring_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dearmored, keyring_dir / f"{package_name}.gpg")

        doc_dir = pkg_dir / "usr" / "share" / "doc" / package_name
        doc_dir.mkdir(parents=True, exist_ok=True)
        (doc_dir / "README").write_text(
            (
                "Install this package to provide the APT keyring file at\n"
                f"/usr/share/keyrings/{package_name}.gpg\n"
            ),
            encoding="utf-8",
        )

        _write_control(
            pkg_dir / "DEBIAN" / "control",
            package_name,
            version,
            maintainer,
            description,
        )

        deb_tmp = docker_dpkg_build(tmp_path, pkg_dir)
        shutil.move(deb_tmp, dest)
        return dest


__all__ = ["build_keyring_deb"]
