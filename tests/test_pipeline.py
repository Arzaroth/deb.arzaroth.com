import os
import sys
from pathlib import Path
from typing import Any, cast


ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import apt_mirror.pipeline as pipeline  # noqa: E402
from apt_mirror.projects import Project  # noqa: E402
from apt_mirror.gh_types import GitHubRelease  # noqa: E402


def test_parse_version_from_name_handles_expected_shapes():
    assert pipeline.parse_version_from_name("tool_1.2.3_amd64.deb") == "1.2.3"
    assert pipeline.parse_version_from_name("tool-v2.0.0-arm64.deb") == "2.0.0"
    assert pipeline.parse_version_from_name("not-a-deb.txt") is None


def test_parse_version_tuple_handles_alpha_numeric_tokens():
    version = pipeline.parse_version_tuple("1.2.3rc1")
    assert version == (1, 2, "3rc1")
    assert pipeline.parse_version_tuple("rc1") == ("rc", 1)


def test_discover_local_versions_sorts_and_filters(tmp_path: Path):
    (tmp_path / "tool_1.0.0_amd64.deb").write_bytes(b"deb")
    (tmp_path / "tool_1.3.0_amd64.deb").write_bytes(b"deb")
    (tmp_path / "tool_1.2.0_arm64.deb").write_bytes(b"deb")

    found = pipeline.discover_local_versions("tool", tmp_path, "amd64")

    assert [path.name for _, path in found] == [
        "tool_1.3.0_amd64.deb",
        "tool_1.0.0_amd64.deb",
    ]

    # filtered by project name and version parse
    (tmp_path / "other_9.9.9_amd64.deb").write_bytes(b"deb")
    (tmp_path / "tool_noversion_amd64.deb").write_bytes(b"deb")
    found_again = pipeline.discover_local_versions("tool", tmp_path, "amd64")
    assert [path.name for _, path in found_again] == [
        "tool_1.3.0_amd64.deb",
        "tool_1.0.0_amd64.deb",
    ]


def test_restic_build_survives_pruning_with_five_resticprofile_versions(monkeypatch, tmp_path):
    for version in ("0.32.0", "0.33.0", "0.33.1", "0.34.0", "0.35.0"):
        (tmp_path / f"resticprofile_{version}-1_amd64.deb").touch()
    project = Project(name="restic", repo="restic/restic", type="build")
    monkeypatch.setattr(pipeline, "latest_release", lambda *_: {"tag_name": "v0.20.0"})
    built = tmp_path / "restic_0.20.0-1_amd64.deb"

    def build(**kwargs):
        built.touch()
        return built

    monkeypatch.setattr(pipeline, "build_deb_from_release", build)
    result = pipeline.process_project(project, "amd64", tmp_path, 5, False, True)
    assert result == built
    assert built.exists()
    assert len(list(tmp_path.glob("resticprofile_*.deb"))) == 5
    assert pipeline.process_project(project, "amd64", tmp_path, 5, False, True) is None


def test_discovery_matches_package_and_arch_fields(tmp_path: Path):
    for name in (
        "tool2_1.0_amd64.deb",
        "tool2-musl_2.0_amd64.deb",
        "tool2-extra_3.0_amd64.deb",
        "mytool2_4.0_amd64.deb",
        "tool2_5.0-amd64_arm64.deb",
    ):
        (tmp_path / name).touch()
    assert not pipeline.discover_local_versions("tool", tmp_path, "amd64")
    found = pipeline.discover_local_versions("Tool2", tmp_path, "amd64")
    assert [version for version, _ in found] == [(2, 0), (1, 0)]


def test_process_project_deb_downloads_and_prunes(monkeypatch, tmp_path: Path):
    existing_old = tmp_path / "tool_0.1.0_amd64.deb"
    existing_old.write_bytes(b"old")

    release: GitHubRelease = {
        "tag_name": "v1.0.0",
        "assets": [
            {
                "name": "tool-1.0.0-x86_64.deb",
                "browser_download_url": "https://example.invalid/tool.deb",
            }
        ],
    }
    project = Project(
        name="tool",
        repo="owner/tool",
        type="deb",
        patterns=["tool-.*-{arch}\\.deb"],
    )

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: release
    )

    def fake_download(url, dest, headers=None):
        dest.write_bytes(b"new")

    monkeypatch.setattr(pipeline, "http_download", fake_download)

    result = pipeline.process_project(
        proj=project,
        arch="amd64",
        out_dir=tmp_path,
        keep_versions=1,
        include_prereleases=False,
        build_missing=False,
    )

    assert result is not None
    assert result == tmp_path / "tool_1.0.0_amd64.deb"
    assert result.exists()
    assert existing_old.exists() is False


def test_process_project_build_uses_repackaging(monkeypatch, tmp_path: Path):
    release: GitHubRelease = {"tag_name": "v2.4.1", "name": "Tool 2.4.1"}
    project = Project(name="tool", repo="owner/tool", type="build", patterns=None)
    built_deb = tmp_path / "tool_2.4.1-1_amd64.deb"
    calls = []

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: release
    )

    def fake_build_deb_from_release(**kwargs):
        calls.append(kwargs)
        built_deb.write_bytes(b"deb")
        return built_deb

    monkeypatch.setattr(pipeline, "build_deb_from_release", fake_build_deb_from_release)

    result = pipeline.process_project(
        proj=project,
        arch="amd64",
        out_dir=tmp_path,
        keep_versions=2,
        include_prereleases=False,
        build_missing=True,
    )

    assert result == built_deb
    assert len(calls) == 1
    assert calls[0]["version"] == "2.4.1-1"
    assert calls[0]["description"] == "Tool 2.4.1"


def test_process_project_build_uses_project_revision_override(
    monkeypatch, tmp_path: Path
):
    release: GitHubRelease = {"tag_name": "v2.4.1", "name": "Tool 2.4.1"}
    project = Project(
        name="tool",
        repo="owner/tool",
        type="build",
        patterns=None,
        build_debian_revision=3,
    )
    (tmp_path / "tool_2.4.1-1_amd64.deb").write_bytes(b"old")
    built_deb = tmp_path / "tool_2.4.1-3_amd64.deb"
    calls = []

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: release
    )

    def fake_build_deb_from_release(**kwargs):
        calls.append(kwargs)
        built_deb.write_bytes(b"deb")
        return built_deb

    monkeypatch.setattr(pipeline, "build_deb_from_release", fake_build_deb_from_release)

    result = pipeline.process_project(
        proj=project,
        arch="amd64",
        out_dir=tmp_path,
        keep_versions=2,
        include_prereleases=False,
        build_missing=True,
        build_debian_revision=1,
    )

    assert result == built_deb
    assert len(calls) == 1
    assert calls[0]["version"] == "2.4.1-3"


def test_process_project_build_unscoped_override_applies_to_new_upstream(
    monkeypatch, tmp_path: Path
):
    release: GitHubRelease = {"tag_name": "v2.4.2", "name": "Tool 2.4.2"}
    project = Project(
        name="tool",
        repo="owner/tool",
        type="build",
        patterns=None,
        build_debian_revision=3,
    )
    (tmp_path / "tool_2.4.1-3_amd64.deb").write_bytes(b"old")
    built_deb = tmp_path / "tool_2.4.2-3_amd64.deb"
    calls = []

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: release
    )

    def fake_build_deb_from_release(**kwargs):
        calls.append(kwargs)
        built_deb.write_bytes(b"deb")
        return built_deb

    monkeypatch.setattr(pipeline, "build_deb_from_release", fake_build_deb_from_release)

    result = pipeline.process_project(
        proj=project,
        arch="amd64",
        out_dir=tmp_path,
        keep_versions=2,
        include_prereleases=False,
        build_missing=True,
        build_debian_revision=1,
    )

    assert result == built_deb
    assert len(calls) == 1
    assert calls[0]["version"] == "2.4.2-3"


def test_process_project_build_scoped_override_resets_on_new_upstream(
    monkeypatch, tmp_path: Path
):
    release: GitHubRelease = {"tag_name": "v2.4.2", "name": "Tool 2.4.2"}
    project = Project(
        name="tool",
        repo="owner/tool",
        type="build",
        patterns=None,
        build_debian_revision=3,
        build_debian_revision_for="2.4.1",
    )
    (tmp_path / "tool_2.4.1-3_amd64.deb").write_bytes(b"old")
    built_deb = tmp_path / "tool_2.4.2-1_amd64.deb"
    calls = []

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: release
    )

    def fake_build_deb_from_release(**kwargs):
        calls.append(kwargs)
        built_deb.write_bytes(b"deb")
        return built_deb

    monkeypatch.setattr(pipeline, "build_deb_from_release", fake_build_deb_from_release)

    result = pipeline.process_project(
        proj=project,
        arch="amd64",
        out_dir=tmp_path,
        keep_versions=2,
        include_prereleases=False,
        build_missing=True,
        build_debian_revision=1,
    )

    assert result == built_deb
    assert len(calls) == 1
    assert calls[0]["version"] == "2.4.2-1"


def test_process_project_build_unscoped_override_is_stable_once_built(
    monkeypatch, tmp_path: Path
):
    release: GitHubRelease = {"tag_name": "v2.4.2", "name": "Tool 2.4.2"}
    project = Project(
        name="tool",
        repo="owner/tool",
        type="build",
        patterns=None,
        build_debian_revision=3,
    )
    (tmp_path / "tool_2.4.2-3_amd64.deb").write_bytes(b"deb")

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: release
    )

    def fail(**kwargs):
        raise AssertionError("an up-to-date package must not be rebuilt")

    monkeypatch.setattr(pipeline, "build_deb_from_release", fail)

    result = pipeline.process_project(
        proj=project,
        arch="amd64",
        out_dir=tmp_path,
        keep_versions=2,
        include_prereleases=False,
        build_missing=True,
        build_debian_revision=1,
    )

    assert result is None


def test_process_project_build_scoped_revision_override(monkeypatch, tmp_path: Path):
    release: GitHubRelease = {"tag_name": "v2.4.2", "name": "Tool 2.4.2"}
    project = Project(
        name="tool",
        repo="owner/tool",
        type="build",
        patterns=None,
        build_debian_revision=3,
        build_debian_revision_for="2.4.2",
    )
    built_deb = tmp_path / "tool_2.4.2-3_amd64.deb"
    calls = []

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: release
    )

    def fake_build_deb_from_release(**kwargs):
        calls.append(kwargs)
        built_deb.write_bytes(b"deb")
        return built_deb

    monkeypatch.setattr(pipeline, "build_deb_from_release", fake_build_deb_from_release)

    result = pipeline.process_project(
        proj=project,
        arch="amd64",
        out_dir=tmp_path,
        keep_versions=2,
        include_prereleases=False,
        build_missing=True,
        build_debian_revision=1,
    )

    assert result == built_deb
    assert len(calls) == 1
    assert calls[0]["version"] == "2.4.2-3"


def test_process_project_build_rebuilds_when_revision_changes(
    monkeypatch, tmp_path: Path
):
    release: GitHubRelease = {"tag_name": "v2.4.1", "name": "Tool 2.4.1"}
    project = Project(name="tool", repo="owner/tool", type="build", patterns=None)
    old = tmp_path / "tool_2.4.1-1_amd64.deb"
    old.write_bytes(b"old")
    built_deb = tmp_path / "tool_2.4.1-2_amd64.deb"
    calls = []

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: release
    )

    def fake_build_deb_from_release(**kwargs):
        calls.append(kwargs)
        built_deb.write_bytes(b"new")
        return built_deb

    monkeypatch.setattr(pipeline, "build_deb_from_release", fake_build_deb_from_release)

    result = pipeline.process_project(
        proj=project,
        arch="amd64",
        out_dir=tmp_path,
        keep_versions=2,
        include_prereleases=False,
        build_missing=True,
        build_debian_revision=2,
    )

    assert result == built_deb
    assert len(calls) == 1
    assert calls[0]["version"] == "2.4.1-2"


def test_process_project_deb_fallbacks_to_build(monkeypatch, tmp_path: Path):
    release: GitHubRelease = {
        "tag_name": "v0.25.3",
        "name": "xh 0.25.3",
        "assets": [],
    }
    project = Project(
        name="xh",
        repo="ducaale/xh",
        type="deb",
        patterns=["xh_.*_{arch}\\.deb$"],
        build_fallback=True,
        build_patterns=["^xh-v.*-{arch}-unknown-linux-musl\\.tar\\.gz$"],
    )
    built_deb = tmp_path / "xh-musl_0.25.3_arm64.deb"
    calls = []

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: release
    )

    def fake_choose_asset(rel, patterns, arch):
        if patterns == project.patterns:
            return None
        return {
            "name": "xh-v0.25.3-aarch64-unknown-linux-musl.tar.gz",
            "browser_download_url": "https://example.invalid/xh.tar.gz",
        }

    def fake_build_deb_from_release(**kwargs):
        calls.append(kwargs)
        built_deb.write_bytes(b"deb")
        return built_deb

    monkeypatch.setattr(pipeline, "choose_asset", fake_choose_asset)
    monkeypatch.setattr(pipeline, "build_deb_from_release", fake_build_deb_from_release)

    result = pipeline.process_project(
        proj=project,
        arch="arm64",
        out_dir=tmp_path,
        keep_versions=2,
        include_prereleases=False,
        build_missing=True,
    )

    assert result == built_deb
    assert len(calls) == 1
    assert calls[0]["asset"]["name"].endswith("linux-musl.tar.gz")


def test_process_project_deb_with_fallback_is_up_to_date_when_deb_present(
    monkeypatch, tmp_path: Path
):
    release: GitHubRelease = {
        "tag_name": "v1.4.0",
        "assets": [
            {
                "name": "du-dust_1.4.0_amd64.deb",
                "browser_download_url": "https://example.invalid/dust.deb",
            }
        ],
    }
    project = Project(
        name="du-dust",
        repo="bootandy/dust",
        type="deb",
        patterns=["du-dust_.*_{arch}\\.deb$"],
        build_fallback=True,
        build_patterns=["^dust-v.*-{arch}-unknown-linux-musl\\.tar\\.gz$"],
    )
    (tmp_path / "du-dust_1.4.0_amd64.deb").write_bytes(b"deb")

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: release
    )

    def fail(*args, **kwargs):
        raise AssertionError("nothing should be fetched or built")

    monkeypatch.setattr(pipeline, "http_download", fail)
    monkeypatch.setattr(pipeline, "build_deb_from_release", fail)

    result = pipeline.process_project(
        proj=project,
        arch="amd64",
        out_dir=tmp_path,
        keep_versions=2,
        include_prereleases=False,
        build_missing=True,
    )

    assert result is None


def test_choose_asset_and_prune_error_paths(monkeypatch, tmp_path: Path):
    release: GitHubRelease = {"assets": [{"name": "tool-amd64.deb", "url": "u"}]}
    assert pipeline.choose_asset(release, ["tool-{arch}\\.deb"], "amd64") is not None
    assert pipeline.choose_asset({"assets": []}, ["x"], "amd64") is None
    bad_release = cast(Any, {"assets": "bad"})
    assert pipeline.choose_asset(bad_release, ["x"], "amd64") is None

    release_fallback: GitHubRelease = {
        "assets": [
            {"name": "tool-amd64.deb", "url": "u2"},
            {"name": "tool-x86_64.deb", "url": "u1"},
        ]
    }
    fallback = pipeline.choose_asset(release_fallback, ["nomatch"], "amd64")
    assert fallback is not None

    deb = tmp_path / "tool_1.0.0_amd64.deb"
    deb.write_bytes(b"x")

    def fail_unlink(self):
        raise OSError("nope")

    monkeypatch.setattr(Path, "unlink", fail_unlink)
    pipeline.prune_local_debs("tool", tmp_path, "amd64", keep=0)


def test_process_project_no_release_and_up_to_date(monkeypatch, tmp_path: Path):
    project = Project(name="tool", repo="owner/tool", type="deb", patterns=[".*"])
    old = tmp_path / "tool_1.0.0_amd64.deb"
    old.write_bytes(b"x")

    monkeypatch.setattr(
        pipeline, "latest_release", lambda repo, include_prereleases: None
    )
    assert (
        pipeline.process_project(
            project,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=False,
        )
        is None
    )

    monkeypatch.setattr(
        pipeline,
        "latest_release",
        lambda repo, include_prereleases: {"tag_name": "v1.0.0", "assets": []},
    )
    assert (
        pipeline.process_project(
            project,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=False,
        )
        is None
    )

    revised = tmp_path / "tool_1.0.0-1_amd64.deb"
    revised.write_bytes(b"x")
    assert (
        pipeline.process_project(
            project,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=False,
        )
        is None
    )


def test_process_project_edge_paths(monkeypatch, tmp_path: Path):
    deb_no_patterns = Project(name="tool", repo="owner/tool", type="deb", patterns=None)
    release: GitHubRelease = {"tag_name": "v1.0.0", "assets": []}
    monkeypatch.setattr(pipeline, "latest_release", lambda *args: release)
    assert (
        pipeline.process_project(
            deb_no_patterns,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=False,
        )
        is None
    )

    deb_with_patterns = Project(
        name="tool",
        repo="owner/tool",
        type="deb",
        patterns=["tool-{arch}\\.deb"],
    )
    monkeypatch.setattr(pipeline, "choose_asset", lambda *args, **kwargs: None)
    assert (
        pipeline.process_project(
            deb_with_patterns,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=False,
        )
        is None
    )

    monkeypatch.setattr(
        pipeline, "choose_asset", lambda *args, **kwargs: {"name": "tool-amd64.deb"}
    )
    assert (
        pipeline.process_project(
            deb_with_patterns,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=False,
        )
        is None
    )

    release_missing_tag: GitHubRelease = {
        "assets": [
            {
                "name": "tool-amd64.deb",
                "browser_download_url": "https://example.invalid/t.deb",
            }
        ]
    }
    monkeypatch.setattr(pipeline, "latest_release", lambda *args: release_missing_tag)
    monkeypatch.setattr(
        pipeline, "choose_asset", lambda rel, pat, arch: rel["assets"][0]
    )
    assert (
        pipeline.process_project(
            deb_with_patterns,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=False,
        )
        is None
    )

    release_existing: GitHubRelease = {
        "tag_name": "v1.0.0",
        "assets": [
            {
                "name": "tool-musl-amd64.deb",
                "browser_download_url": "https://example.invalid/t.deb",
            }
        ],
    }
    (tmp_path / "tool-musl_1.0.0_amd64.deb").write_bytes(b"existing")
    monkeypatch.setattr(pipeline, "latest_release", lambda *args: release_existing)
    monkeypatch.setattr(
        pipeline, "choose_asset", lambda rel, pat, arch: rel["assets"][0]
    )
    monkeypatch.setattr(pipeline, "discover_local_versions", lambda *args, **kwargs: [])
    assert (
        pipeline.process_project(
            deb_with_patterns,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=False,
        )
        == tmp_path / "tool-musl_1.0.0_amd64.deb"
    )

    build_proj = Project(name="tool", repo="owner/tool", type="build", patterns=[".*"])
    monkeypatch.setattr(
        pipeline, "latest_release", lambda *args: {"tag_name": "v1.0.0", "assets": []}
    )
    assert (
        pipeline.process_project(
            build_proj,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=False,
        )
        is None
    )

    monkeypatch.setattr(
        pipeline,
        "choose_asset",
        lambda *args, **kwargs: {"name": "tool-musl.tar.gz"},
    )
    monkeypatch.setattr(pipeline, "build_deb_from_release", lambda **kwargs: None)
    assert (
        pipeline.process_project(
            build_proj,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=True,
        )
        is None
    )

    weird_proj = Project.model_construct(
        **cast(
            Any,
            {"name": "tool", "repo": "owner/tool", "type": "other", "patterns": None},
        )
    )
    assert (
        pipeline.process_project(
            weird_proj,
            "amd64",
            tmp_path,
            keep_versions=1,
            include_prereleases=False,
            build_missing=False,
        )
        is None
    )
