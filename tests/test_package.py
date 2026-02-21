import os
import runpy
import shutil
import sys
import tarfile
import zipfile
import gzip
import ast
import bz2
from unittest.mock import patch
from pathlib import Path
from typing import Any, List, cast

import pytest
import apt_mirror.package as package

ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from apt_mirror.package import (  # noqa: E402
    apply_extra_files,
    build_deb_from_release,
    docker_dpkg_build,
    select_release_asset,
)
from apt_mirror.projects import ExtraFile  # noqa: E402
from apt_mirror.gh_types import GitHubAsset, GitHubRelease  # noqa: E402


@pytest.fixture
def tmp_payload(tmp_path: Path) -> Path:
    payload = tmp_path / "payload"
    payload.mkdir()
    return payload


def test_apply_extra_files_supports_placeholders(
    tmp_path: Path, tmp_payload: Path, monkeypatch
):
    (tmp_payload / "README.md").write_text("readme", encoding="utf-8")
    (tmp_payload / "LICENSE").write_text("MIT License\n", encoding="utf-8")

    pkg_dir = tmp_path / "pkg"
    release: GitHubRelease = {"tag_name": "v1.0.0"}

    extra: List[ExtraFile] = [
        ExtraFile(
            source="archive", path="README.md", dest="usr/share/doc/{package}/README.md"
        ),
        ExtraFile(
            source="repo", path="LICENSE", dest="usr/share/doc/{package}/LICENSE"
        ),
        ExtraFile(
            source="raw",
            path='Format: https://example.invalid/copyright\nLicense: MIT\n\n{include("LICENSE")}\n',
            dest="usr/share/doc/{package}/copyright",
        ),
    ]

    def fake_download(url: str, dest: Path, headers=None):
        assert url.endswith("/archive/refs/tags/v1.0.0.tar.gz")
        repo_root = tmp_path / "repo-src" / "owner-tool-v1.0.0"
        repo_root.mkdir(parents=True, exist_ok=True)
        (repo_root / "LICENSE").write_text("license", encoding="utf-8")
        with tarfile.open(dest, "w:gz") as tf:
            tf.add(repo_root, arcname=repo_root.name)

    monkeypatch.setattr("apt_mirror.package.http_download", fake_download)

    apply_extra_files(
        project_name="tool",
        payload_root=tmp_payload,
        extra_files=extra,
        pkg_dir=pkg_dir,
        release=release,
        repo="owner/tool",
        scratch_dir=tmp_path / "scratch",
        arch="amd64",
        package_name="tool-musl",
    )

    doc_dir = pkg_dir / "usr/share/doc/tool-musl"
    assert (doc_dir / "README.md").exists()
    assert (doc_dir / "LICENSE").exists()
    rendered = (doc_dir / "copyright").read_text(encoding="utf-8")
    assert rendered.startswith("Format:")
    assert "MIT License" in rendered


def test_apply_extra_files_supports_symlink_and_gzip(tmp_path: Path, tmp_payload: Path):
    (tmp_payload / "xh").write_text("bin", encoding="utf-8")
    doc = tmp_payload / "doc"
    doc.mkdir(parents=True, exist_ok=True)
    (doc / "xh.1").write_text("man page", encoding="utf-8")
    (doc / "CHANGELOG.md").write_text("news", encoding="utf-8")
    (tmp_payload / "README.md").write_text("readme", encoding="utf-8")
    (tmp_payload / "LICENSE").write_text("license", encoding="utf-8")

    pkg_dir = tmp_path / "pkg"
    release: GitHubRelease = {"tag_name": "v1.0.0"}

    extra: List[ExtraFile] = [
        ExtraFile(
            source="archive",
            path="xh",
            dest="usr/bin/xhs",
            mode="symlink",
        ),
        ExtraFile(
            source="archive",
            path="**/doc/xh.1",
            dest="usr/share/man/man1/xh.1.gz",
            gzip=True,
        ),
        ExtraFile(
            source="archive",
            path="xh.1.gz",
            dest="usr/share/man/man1/xhs.1.gz",
            mode="symlink",
        ),
        ExtraFile(
            source="archive",
            path="**/README.md",
            dest="usr/share/doc/xh/README",
        ),
        ExtraFile(
            source="archive",
            path="**/doc/CHANGELOG.md",
            dest="usr/share/doc/xh/NEWS.gz",
            gzip=True,
        ),
        ExtraFile(
            source="archive",
            path="**/LICENSE",
            dest="usr/share/doc/xh/copyright",
        ),
    ]

    apply_extra_files(
        project_name="xh",
        payload_root=tmp_payload,
        extra_files=extra,
        pkg_dir=pkg_dir,
        release=release,
        repo="ducaale/xh",
        scratch_dir=tmp_path / "scratch",
        arch="arm64",
        package_name="xh",
    )

    xhs_link = pkg_dir / "usr/bin/xhs"
    assert xhs_link.is_symlink()
    assert os.readlink(xhs_link) == "xh"

    xhs_man = pkg_dir / "usr/share/man/man1/xhs.1.gz"
    assert xhs_man.is_symlink()
    assert os.readlink(xhs_man) == "xh.1.gz"

    with gzip.open(
        pkg_dir / "usr/share/man/man1/xh.1.gz", "rt", encoding="utf-8"
    ) as fh:
        assert fh.read() == "man page"
    with gzip.open(pkg_dir / "usr/share/doc/xh/NEWS.gz", "rt", encoding="utf-8") as fh:
        assert fh.read() == "news"

    assert (pkg_dir / "usr/share/doc/xh/README").read_text(encoding="utf-8") == "readme"
    assert (pkg_dir / "usr/share/doc/xh/copyright").read_text(
        encoding="utf-8"
    ) == "license"


def test_build_deb_from_release_respects_musl_suffix(
    tmp_path: Path, tmp_payload: Path, monkeypatch
):
    binary = tmp_payload / "tool"
    binary.write_bytes(b"bin")

    release: GitHubRelease = {
        "tag_name": "v1.2.3",
        "html_url": "https://example.invalid/tool",
    }
    asset: GitHubAsset = {
        "name": "tool-musl.tar.gz",
        "browser_download_url": "https://example.invalid/tool-musl.tar.gz",
    }

    def fake_download(url, dest, headers=None):
        dest.write_bytes(b"archive")

    def fake_unpack(archive, dest):
        dest.mkdir(parents=True, exist_ok=True)

    def fake_prepare(extracted):
        return tmp_payload

    def fake_find(payload, project):
        return binary

    def fake_extra(*args, **kwargs):
        return None

    def fake_control(*args, **kwargs):
        return None

    def fake_dpkg(workdir, pkg_dir):
        deb = Path(workdir) / "pkg.deb"
        deb.write_bytes(b"deb")
        return deb

    monkeypatch.setattr("apt_mirror.package.http_download", fake_download)
    monkeypatch.setattr("apt_mirror.package.unpack_archive", fake_unpack)
    monkeypatch.setattr("apt_mirror.package.prepare_payload", fake_prepare)
    monkeypatch.setattr("apt_mirror.package.find_primary_binary", fake_find)
    monkeypatch.setattr("apt_mirror.package.apply_extra_files", fake_extra)
    monkeypatch.setattr("apt_mirror.package.write_control_file", fake_control)
    monkeypatch.setattr("apt_mirror.package.docker_dpkg_build", fake_dpkg)

    result = build_deb_from_release(
        project_name="tool",
        release=release,
        arch="amd64",
        out_dir=tmp_path,
        version="1.2.3",
        description="tool",
        asset=asset,
        patterns=None,
        extra_files=None,
        repo="owner/tool",
        musl=True,
    )

    assert result is not None
    assert result.name == "tool-musl_1.2.3_amd64.deb"
    assert result.exists()


def test_build_deb_from_release_skips_when_existing(tmp_path: Path):
    existing = tmp_path / "tool_1.0.0_amd64.deb"
    existing.write_bytes(b"deb")

    release: GitHubRelease = {"tag_name": "v1.0.0"}
    asset: GitHubAsset = {"name": "tool.tar.gz"}

    result = build_deb_from_release(
        project_name="tool",
        release=release,
        arch="amd64",
        out_dir=tmp_path,
        version="1.0.0",
        description="tool",
        asset=asset,
        patterns=None,
        extra_files=None,
        repo="owner/tool",
    )

    assert result == existing


def test_select_release_asset_prefers_patterns():
    release: GitHubRelease = {
        "assets": [
            {
                "name": "tool-1.0.0-x86_64.tar.gz",
                "browser_download_url": "https://example/gnu",
            },
            {
                "name": "tool-1.0.0-x86_64-unknown-linux-musl.tar.gz",
                "browser_download_url": "https://example/musl",
            },
        ]
    }

    asset = select_release_asset(release, "amd64", patterns=[".*musl.*"])
    assert asset is not None
    download_url = asset.get("browser_download_url")
    assert isinstance(download_url, str)
    assert download_url.endswith("/musl")


def test_select_release_asset_fallbacks_to_arch_variants():
    release: GitHubRelease = {
        "assets": [
            {
                "name": "tool-1.0.0-aarch64.tar.gz",
                "browser_download_url": "https://example/arm64",
            },
            {
                "name": "tool-1.0.0-x86_64.tar.gz",
                "browser_download_url": "https://example/amd64",
            },
        ]
    }

    asset = select_release_asset(release, "amd64")
    assert asset is not None
    name = asset.get("name")
    assert isinstance(name, str)
    assert name.endswith("x86_64.tar.gz")


def test_build_deb_from_release_returns_none_without_matching_asset(tmp_path: Path):
    release: GitHubRelease = {"tag_name": "v1.0.0", "assets": []}

    result = build_deb_from_release(
        project_name="tool",
        release=release,
        arch="amd64",
        out_dir=tmp_path,
        version="1.0.0",
        description="tool",
        asset=None,
        patterns=None,
        extra_files=None,
        repo="owner/tool",
    )

    assert result is None


def test_docker_dpkg_build_invokes_expected_command(monkeypatch, tmp_path: Path):
    pkg_dir = tmp_path / "pkg"
    pkg_dir.mkdir(parents=True)
    calls = []

    def fake_run(cmd, check, timeout):
        calls.append((cmd, check, timeout))

    monkeypatch.setattr("apt_mirror.package.shutil.which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr("apt_mirror.package.subprocess.run", fake_run)

    deb_path = docker_dpkg_build(tmp_path, pkg_dir)

    assert deb_path == tmp_path / "pkg.deb"
    assert calls == [
        (
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{tmp_path.resolve()}:{tmp_path.resolve()}",
                "-w",
                str(tmp_path.resolve()),
                "debian:bookworm",
                "dpkg-deb",
                "--build",
                "pkg",
            ],
            True,
            300,
        )
    ]


def test_ensure_docker_raises_when_missing(monkeypatch):
    monkeypatch.setattr("apt_mirror.package.shutil.which", lambda _: None)
    with pytest.raises(RuntimeError):
        package.ensure_docker()


def test_prepare_payload_and_find_primary_binary_fallback(tmp_path: Path):
    single_root = tmp_path / "single"
    nested = single_root / "dir"
    nested.mkdir(parents=True)
    assert package.prepare_payload(single_root) == nested

    extracted = tmp_path / "extract"
    extracted.mkdir()
    candidate = extracted / "README.txt"
    candidate.write_text("doc", encoding="utf-8")
    binary = package.find_primary_binary(extracted, "tool")
    assert binary == candidate


def test_write_control_file_writes_expected_fields(tmp_path: Path):
    control_dir = tmp_path / "DEBIAN"
    package.write_control_file(
        control_dir,
        "tool",
        "1.2.3",
        "amd64",
        "desc",
        maintainer="deb-party <deb@arzaroth.com>",
        homepage="https://github.com/owner/tool",
    )
    content = (control_dir / "control").read_text(encoding="utf-8")
    assert "Package: tool" in content
    assert "Version: 1.2.3" in content
    assert "Architecture: amd64" in content
    assert "Maintainer: deb-party <deb@arzaroth.com>" in content
    assert "Homepage: https://github.com/owner/tool" in content
    assert "repackaged from upstream release artifacts" in content


def test_apply_extra_files_unknown_source_logs_warning(tmp_path: Path, capsys):
    payload_root = tmp_path / "payload"
    payload_root.mkdir()
    pkg_dir = tmp_path / "pkg"
    release: GitHubRelease = {"tag_name": "v1.0.0"}
    extra = [
        ExtraFile.model_construct(
            **cast(Any, {"source": "other", "path": "x", "dest": "y"})
        )
    ]

    package.apply_extra_files(
        project_name="tool",
        payload_root=payload_root,
        extra_files=extra,
        pkg_dir=pkg_dir,
        release=release,
        repo="owner/tool",
        scratch_dir=tmp_path / "scratch",
        arch="amd64",
        package_name="tool",
    )

    stderr = capsys.readouterr().err
    assert "unknown source 'other'" in stderr


def test_copy_helpers_missing_inputs(tmp_path: Path, capsys):
    payload_root = tmp_path / "payload"
    payload_root.mkdir()
    dest = tmp_path / "dest"
    dest.parent.mkdir(parents=True, exist_ok=True)

    ok = package._copy_archive_entry(
        "tool",
        payload_root,
        dest,
        ("missing.txt",),
        "missing.txt",
    )
    assert ok is False
    assert "archive path not found" in capsys.readouterr().err

    ok = package._copy_repo_entry(
        "tool",
        repo=None,
        release_tag=None,
        dest_path=dest,
        candidates=("README.md",),
        scratch_dir=tmp_path / "scratch",
    )
    assert ok is False


def test_unpack_archive_supports_zip_and_tar(tmp_path: Path):
    content = b"hello"
    src = tmp_path / "src"
    src.mkdir()
    sample = src / "file.txt"
    sample.write_bytes(content)

    zip_path = tmp_path / "a.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(sample, arcname="file.txt")

    tar_path = tmp_path / "a.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        tf.add(sample, arcname="file.txt")

    zip_dest = tmp_path / "zip_out"
    tar_dest = tmp_path / "tar_out"
    package.unpack_archive(zip_path, zip_dest)
    package.unpack_archive(tar_path, tar_dest)

    assert (zip_dest / "file.txt").read_bytes() == content
    assert (tar_dest / "file.txt").read_bytes() == content


def test_prepare_payload_non_archive_and_musl_name_adjust(tmp_path: Path):
    binary = tmp_path / "tool"
    binary.write_bytes(b"bin")

    payload_root, binary_path, is_archive = package._prepare_payload(
        binary,
        tmp_path / "work",
        "tool",
    )
    assert is_archive is False
    assert payload_root.exists()
    assert binary_path.exists()

    bz2_asset = tmp_path / "restic_0.18.1_linux_amd64.bz2"
    bz2_asset.write_bytes(bz2.compress(b"#!/bin/sh\nexit 0\n"))
    bz2_payload_root, bz2_binary_path, bz2_is_archive = package._prepare_payload(
        bz2_asset,
        tmp_path / "work-bz2",
        "restic",
    )
    assert bz2_is_archive is False
    assert bz2_payload_root.exists()
    assert bz2_binary_path.name == "restic_0.18.1_linux_amd64"
    assert bz2_binary_path.read_bytes().startswith(b"#!")

    adjusted = package._maybe_adjust_for_musl(
        package_name="tool",
        project_name="tool",
        musl=False,
        asset_name="tool-musl.tar.gz",
        is_archive=True,
    )
    assert adjusted == "tool-musl"


def test_misc_package_helpers_and_repo_copy_errors(monkeypatch, tmp_path: Path, capsys):
    with pytest.raises(RuntimeError):
        package._asset_download_url({"name": "x"})

    assert package._expanded_values("usr/bin/tool", "tool", ("amd64",)) == (
        "usr/bin/tool",
    )

    payload_root = tmp_path / "payload"
    payload_root.mkdir()
    assert package._resolve_payload_candidate(payload_root, "*.nomatch") is None

    src_dir = payload_root / "docs"
    src_dir.mkdir()
    (src_dir / "README").write_text("r", encoding="utf-8")
    copied = package._copy_archive_entry(
        "tool",
        payload_root,
        tmp_path / "dest",
        ("docs",),
        "docs",
    )
    assert copied is True

    monkeypatch.setattr(
        "apt_mirror.package.http_download",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("fetch failed")),
    )
    copied = package._copy_repo_entry(
        "tool",
        repo="owner/tool",
        release_tag="v1.0.0",
        dest_path=tmp_path / "dest2",
        candidates=("README.md",),
        scratch_dir=tmp_path / "scratch",
    )
    assert copied is False
    assert "failed to fetch repo archive" in capsys.readouterr().err

    repo_root = tmp_path / "repo-src" / "owner-tool-v1.0.0"
    (repo_root / "doc" / "man").mkdir(parents=True)
    (repo_root / "doc" / "man" / "restic.1").write_text("m1", encoding="utf-8")
    (repo_root / "doc" / "man" / "restic-backup.1").write_text("m2", encoding="utf-8")
    archive = tmp_path / "repo.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        tf.add(repo_root, arcname=repo_root.name)

    def fake_archive_download(url, dest, headers=None):
        shutil.copy2(archive, dest)

    monkeypatch.setattr("apt_mirror.package.http_download", fake_archive_download)
    copied_glob = package._copy_repo_entry(
        "tool",
        repo="owner/tool",
        release_tag="v1.0.0",
        dest_path=tmp_path / "man1",
        candidates=("doc/man/*.1",),
        scratch_dir=tmp_path / "scratch2",
    )
    assert copied_glob is True
    assert (tmp_path / "man1" / "restic.1").read_text(encoding="utf-8") == "m1"

    man_dir = tmp_path / "man"
    man_dir.mkdir()
    (man_dir / "tool.1").write_text("man", encoding="utf-8")
    assert package._gzip_path_in_place(man_dir) is True
    assert not (man_dir / "tool.1").exists()
    assert (man_dir / "tool.1.gz").exists()


def test_apply_extra_files_empty_and_copy_docs_and_musl_guard(tmp_path: Path):
    package.apply_extra_files(
        project_name="tool",
        payload_root=tmp_path,
        extra_files=[],
        pkg_dir=tmp_path / "pkg",
        release={"tag_name": "v1"},
        repo="owner/tool",
        scratch_dir=tmp_path / "scratch",
        arch="amd64",
        package_name="tool",
    )

    payload_root = tmp_path / "payload"
    payload_root.mkdir()
    (payload_root / "LICENSE").write_text("l", encoding="utf-8")
    doc_dir = tmp_path / "doc"
    doc_dir.mkdir()
    package._copy_doc_files(payload_root, doc_dir)
    assert (doc_dir / "LICENSE").exists()

    unchanged = package._maybe_adjust_for_musl(
        package_name="tool-musl",
        project_name="tool",
        musl=False,
        asset_name="tool-musl.tar.gz",
        is_archive=True,
    )
    assert unchanged == "tool-musl"


def test_apply_extra_files_repo_build_copies_built_directory(
    monkeypatch, tmp_path: Path
):
    payload_root = tmp_path / "payload"
    payload_root.mkdir()
    pkg_dir = tmp_path / "pkg"
    release: GitHubRelease = {"tag_name": "v1.0.0"}

    repo_src = tmp_path / "repo-src" / "owner-tool-v1.0.0"
    repo_src.mkdir(parents=True, exist_ok=True)
    archive = tmp_path / "repo-src.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        tf.add(repo_src, arcname=repo_src.name)

    def fake_download(url, dest, headers=None):
        shutil.copy2(archive, dest)

    def fake_run_repo_build(project_name, repo_root, build_command, build_workdir):
        out = repo_root / "doc" / "_build" / "html"
        out.mkdir(parents=True, exist_ok=True)
        (out / "index.html").write_text("ok", encoding="utf-8")
        return True

    monkeypatch.setattr(package, "http_download", fake_download)
    monkeypatch.setattr(package, "_run_repo_build", fake_run_repo_build)

    extra: List[ExtraFile] = [
        ExtraFile(
            source="repo_build",
            path="doc/_build/html",
            dest="usr/share/doc/tool/html",
            build_command="make -C doc html",
        )
    ]

    apply_extra_files(
        project_name="tool",
        payload_root=payload_root,
        extra_files=extra,
        pkg_dir=pkg_dir,
        release=release,
        repo="owner/tool",
        scratch_dir=tmp_path / "scratch",
        arch="amd64",
        package_name="tool",
    )

    assert (pkg_dir / "usr/share/doc/tool/html/index.html").read_text(
        encoding="utf-8"
    ) == "ok"


def test_build_deb_returns_existing_after_musl_adjust(monkeypatch, tmp_path: Path):
    release: GitHubRelease = {
        "tag_name": "v1.0.0",
        "html_url": "https://example.invalid",
    }
    asset: GitHubAsset = {
        "name": "tool-musl.tar.gz",
        "browser_download_url": "https://example.invalid/tool-musl.tar.gz",
    }
    existing = tmp_path / "tool-musl_1.0.0_amd64.deb"
    existing.write_bytes(b"deb")

    monkeypatch.setattr(
        "apt_mirror.package.http_download", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        "apt_mirror.package._prepare_payload",
        lambda asset_path, tmp_path_arg, project_name: (
            tmp_path,
            tmp_path / "bin",
            True,
        ),
    )
    (tmp_path / "bin").write_bytes(b"bin")

    result = build_deb_from_release(
        project_name="tool",
        release=release,
        arch="amd64",
        out_dir=tmp_path,
        version="1.0.0",
        asset=asset,
    )
    assert result == existing


def test_additional_package_branch_coverage(tmp_path: Path, monkeypatch):
    # _match_assets_by_patterns / _match_assets_by_variants negative paths
    assert package._match_assets_by_patterns([], ["x"], "amd64") is None
    assert package._match_assets_by_variants([{"name": "file.txt"}], "amd64") is None

    # select_release_asset when assets is not a list
    assert package.select_release_asset(cast(Any, {"assets": "bad"}), "amd64") is None

    # _gather_executable_candidates includes executable
    extracted = tmp_path / "extract"
    extracted.mkdir()
    exe = extracted / "run"
    exe.write_bytes(b"bin")
    exe.chmod(0o755)
    assert exe in package._gather_executable_candidates(extracted)

    # fallback failure when no files
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(RuntimeError):
        package._fallback_regular_file(empty)

    # direct and sorted binary selection branches
    direct_root = tmp_path / "direct"
    direct_root.mkdir()
    (direct_root / "tool").write_bytes(b"bin")
    assert package.find_primary_binary(direct_root, "tool") == direct_root / "tool"

    candidates_root = tmp_path / "cands"
    (candidates_root / "a").mkdir(parents=True)
    (candidates_root / "b").mkdir(parents=True)
    (candidates_root / "a" / "x").write_bytes(b"x")
    (candidates_root / "b" / "tool").write_bytes(b"t")
    (candidates_root / "a" / "x").chmod(0o755)
    (candidates_root / "b" / "tool").chmod(0o755)
    assert (
        package.find_primary_binary(candidates_root, "tool")
        == candidates_root / "b" / "tool"
    )

    # prepare_payload returns extracted when not single nested dir
    mixed = tmp_path / "mixed"
    mixed.mkdir()
    (mixed / "file").write_text("x", encoding="utf-8")
    assert package.prepare_payload(mixed) == mixed

    # expanded arch variants
    vals = package._expanded_values("usr/share/{arch}/x", "tool", ("amd64", "x86_64"))
    assert vals == ("usr/share/amd64/x", "usr/share/x86_64/x")

    # glob candidate returns first match
    glob_root = tmp_path / "glob"
    glob_root.mkdir()
    (glob_root / "A.txt").write_text("a", encoding="utf-8")
    assert package._resolve_payload_candidate(glob_root, "*.txt") is not None

    # apply_extra_files path with empty expanded destination candidates
    package.apply_extra_files(
        project_name="tool",
        payload_root=tmp_path,
        extra_files=[ExtraFile(source="archive", path="x", dest="dest/{arch}")],
        pkg_dir=tmp_path / "pkg",
        release={"tag_name": "v1"},
        repo="owner/tool",
        scratch_dir=tmp_path / "scratch",
        arch="",
        package_name="tool",
    )

    # docs copy ignores directories
    doc_payload = tmp_path / "doc_payload"
    (doc_payload / "subdir").mkdir(parents=True)
    docs_out = tmp_path / "docs_out"
    docs_out.mkdir()
    package._copy_doc_files(doc_payload, docs_out)


def test_find_primary_binary_sorted_fallback_and_gather_stat_race(tmp_path: Path):
    root = tmp_path / "root"
    (root / "deep").mkdir(parents=True)
    a = root / "deep" / "a"
    b = root / "b"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    a.chmod(0o755)
    b.chmod(0o755)

    selected = package.find_primary_binary(root, "tool")
    assert selected == b

    class FakePath:
        def __init__(self, ok: bool):
            self.ok = ok

        def is_file(self):
            return True

        def stat(self):
            if self.ok:
                return type("S", (), {"st_mode": 0o755})()
            raise FileNotFoundError

    class FakeRoot:
        def rglob(self, pattern):
            return [FakePath(False), FakePath(True)]

    candidates = package._gather_executable_candidates(cast(Any, FakeRoot()))
    assert len(candidates) == 1


def test_t_string_include_helpers_and_edge_paths(monkeypatch, tmp_path: Path, capsys):
    call = ast.parse('include("LICENSE")', mode="eval").body
    assert package._parse_include_call(call) == package.IncludeRef("LICENSE")
    repo_call = ast.parse('repo("LICENSE")', mode="eval").body
    assert package._parse_include_call(repo_call) == package.IncludeRef(
        "LICENSE", source="repo"
    )
    assert (
        package._parse_include_call(ast.parse('other("LICENSE")', mode="eval").body)
        is None
    )
    assert (
        package._parse_include_call(ast.parse('include("a", "b")', mode="eval").body)
        is None
    )
    assert (
        package._parse_include_call(ast.parse('include(path="a")', mode="eval").body)
        is None
    )
    assert (
        package._parse_include_call(ast.parse("include(1)", mode="eval").body) is None
    )

    assert package._extract_conversion(-1) is None
    assert package._extract_conversion(ord("a")) == "a"
    assert package._extract_conversion(ord("r")) == "r"
    assert package._extract_conversion(ord("s")) == "s"
    assert package._extract_conversion(ord("x")) is None

    assert package._extract_format_spec(None) == ""
    assert package._extract_format_spec(ast.parse("1", mode="eval").body) == ""
    parsed_nested = cast(Any, ast.parse('f"{x:{y}}"', mode="eval").body)
    nested = parsed_nested.values[0].format_spec
    assert package._extract_format_spec(nested) == ""

    payload = tmp_path / "payload"
    payload.mkdir()
    (payload / "LICENSE").write_text("MIT\n", encoding="utf-8")
    rendered = package._inject_raw_path_content(
        "tool", payload, 'A {include("LICENSE")} B'
    )
    assert rendered == "A MIT\n B"

    missing = package._inject_raw_path_content("tool", payload, 'A {include("NOPE")} B')
    assert '{include("NOPE")}' in missing
    assert "raw include not found" in capsys.readouterr().err

    scratch = tmp_path / "scratch"
    repo_src = tmp_path / "repo-include" / "owner-tool-v1.0.0"
    repo_src.mkdir(parents=True, exist_ok=True)
    (repo_src / "LICENSE").write_text("MIT from repo\n", encoding="utf-8")
    repo_archive = tmp_path / "repo-include.tar.gz"
    with tarfile.open(repo_archive, "w:gz") as tf:
        tf.add(repo_src, arcname=repo_src.name)

    def fake_download(url, dest, headers=None):
        assert url.endswith("/owner/tool/archive/refs/tags/v1.0.0.tar.gz")
        shutil.copy2(repo_archive, dest)

    monkeypatch.setattr(package, "http_download", fake_download)
    from_repo = package._inject_raw_path_content(
        "tool",
        payload,
        'A {repo("LICENSE")} B',
        repo="owner/tool",
        release_tag="v1.0.0",
        scratch_dir=scratch,
    )
    assert from_repo == "A MIT from repo\n B"

    no_repo_ctx = package._inject_raw_path_content(
        "tool", payload, 'A {repo("LICENSE")} B'
    )
    assert '{repo("LICENSE")}' in no_repo_ctx
    assert "cannot fetch repo include without repo/tag" in capsys.readouterr().err

    unsupported = package._inject_raw_path_content("tool", payload, "A {1 + 1} B")
    assert "{1 + 1}" in unsupported
    assert "unsupported t-string expression" in capsys.readouterr().err

    templ = package.Template("x", package.Interpolation(123, "n", None, ""), "y")
    monkeypatch.setattr(package, "_parse_raw_t_template", lambda _p, _r: templ)
    assert package._inject_raw_path_content("tool", payload, "ignored") == "x123y"


def test_parse_raw_t_template_fallback_branches(monkeypatch):
    expr = ast.Expression(body=ast.Constant(value="raw"))
    with patch.object(package.ast, "parse", lambda *_a, **_k: expr):
        fallback = package._parse_raw_t_template("tool", "raw")
    assert fallback.strings == ("raw",)


def test_main_module_executes_entrypoint(monkeypatch):
    called: list[bool] = []
    monkeypatch.setattr("apt_mirror.cli.main", lambda: called.append(True))
    runpy.run_module("apt_mirror.__main__", run_name="__main__")
    assert called == [True]


def test_package_remaining_branch_coverage(monkeypatch, tmp_path: Path, capsys):
    assert package._gzip_file_in_place(tmp_path / "missing.gz") is False

    src = tmp_path / "x.gz"
    src.write_text("content", encoding="utf-8")

    def fail_move(_a, _b):
        raise RuntimeError("move failed")

    monkeypatch.setattr(package.shutil, "move", fail_move)
    with pytest.raises(RuntimeError):
        package._gzip_file_in_place(src)
    assert not (tmp_path / "x.gz.tmp").exists()

    fmt_node = (
        cast(Any, ast.parse('f"{x:abc}"', mode="eval").body).values[0].format_spec
    )
    assert package._extract_format_spec(fmt_node) == "abc"

    template_cls = getattr(ast, "TemplateStr")
    weird_expr = ast.Expression(
        body=template_cls(values=[ast.Name(id="x", ctx=ast.Load())])
    )
    with patch.object(package.ast, "parse", lambda *_a, **_k: weird_expr):
        weird = package._parse_raw_t_template("tool", "ignored")
    assert "Name(id='x'" in weird.strings[0]

    empty_expr = ast.Expression(body=template_cls(values=[]))
    with patch.object(package.ast, "parse", lambda *_a, **_k: empty_expr):
        empty = package._parse_raw_t_template("tool", "")
    assert empty.strings == ("",)

    payload_root = tmp_path / "payload"
    payload_root.mkdir()
    pkg_dir = tmp_path / "pkg"
    existing = pkg_dir / "usr/bin/xhs"
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_text("old", encoding="utf-8")
    package.apply_extra_files(
        project_name="tool",
        payload_root=payload_root,
        extra_files=[
            ExtraFile(source="archive", path="tool", dest="usr/bin/xhs", mode="symlink")
        ],
        pkg_dir=pkg_dir,
        release={"tag_name": "v1"},
        repo="owner/tool",
        scratch_dir=tmp_path / "scratch",
        arch="amd64",
        package_name="tool",
    )
    assert existing.is_symlink()

    monkeypatch.setattr(package, "_gzip_file_in_place", lambda _p: False)
    package.apply_extra_files(
        project_name="tool",
        payload_root=payload_root,
        extra_files=[
            ExtraFile(
                source="raw", path="abc", dest="usr/share/doc/tool/NEWS.gz", gzip=True
            )
        ],
        pkg_dir=pkg_dir,
        release={"tag_name": "v1"},
        repo="owner/tool",
        scratch_dir=tmp_path / "scratch",
        arch="amd64",
        package_name="tool",
    )
    assert "unable to gzip extra file" in capsys.readouterr().err
