"""Core processing logic for the mirror."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from .arch import arch_variants, canonical_arch, prefer_key
from .constants import VER_RX, _VER_TOKENIZER
from .github import latest_release
from .net_http import github_headers, http_download
from .package import build_deb_from_release
from .patterns import compile_patterns
from .projects import Project
from .gh_types import GitHubAsset, GitHubRelease

VersionTuple = tuple[int | str, ...]


def _split_alpha_num(token: str) -> tuple[str, int] | None:
    match = re.match(r"([A-Za-z]+)(\d+)$", token)
    if not match:
        return None
    return match.group(1).lower(), int(match.group(2))


def parse_version_tuple(ver: str) -> VersionTuple:
    tokens = _VER_TOKENIZER.findall(ver)
    out: list[int | str] = []
    for tok in tokens:
        if tok.isdigit():
            out.append(int(tok))
        else:
            pair = _split_alpha_num(tok)
            if pair:
                out.extend(pair)
            else:
                out.append(tok.lower())
    return tuple(out)


def parse_version_from_name(name: str) -> str | None:
    match = VER_RX.match(name)
    if not match:
        return None
    return match.group("ver").lstrip("v")


def strip_debian_revision(version: str) -> str:
    head, sep, tail = version.rpartition("-")
    if sep and tail.isdigit():
        return head
    return version


def with_debian_revision(version: str, revision: int) -> str:
    if revision < 1 or "-" in version:
        return version
    return f"{version}-{revision}"


def discover_local_versions(
    project: str, out_dir: Path, arch: str
) -> list[tuple[VersionTuple, Path]]:
    found: list[tuple[VersionTuple, Path]] = []
    canon_arch = canonical_arch(arch)
    for path in out_dir.glob("*.deb"):
        if canon_arch not in path.name:
            continue
        if project.lower() not in path.name.lower():
            continue
        ver = parse_version_from_name(path.name)
        if not ver:
            continue
        found.append((parse_version_tuple(ver), path))
    found.sort(key=lambda item: item[0], reverse=True)
    return found


def prune_local_debs(project: str, out_dir: Path, arch: str, keep: int) -> None:
    keep = max(keep, 0)
    versions = discover_local_versions(project, out_dir, arch)
    for _, old_path in versions[keep:]:
        try:
            old_path.unlink()
            print(f"  - pruned {old_path.name}", file=sys.stderr)
        except Exception as exc:
            print(f"  ! prune failed for {old_path.name}: {exc}", file=sys.stderr)


def fill_patterns(patterns: list[str], arch: str) -> list[re.Pattern[str]]:
    return compile_patterns(patterns, arch)


def _get_asset_name(asset: GitHubAsset) -> str:
    """Safely get asset name from asset dict."""
    name = asset.get("name")
    return str(name) if name is not None else ""


def _get_asset_url(asset: GitHubAsset) -> str | None:
    """Safely get download URL from asset dict."""
    url = asset.get("browser_download_url") or asset.get("url")
    return str(url) if url is not None else None


def choose_asset(
    release: GitHubRelease, patterns: list[str], arch: str
) -> GitHubAsset | None:
    assets_data = release.get("assets")
    if not isinstance(assets_data, list):
        return None

    assets: list[GitHubAsset] = []
    for a in assets_data:
        if isinstance(a, dict):
            assets.append(a)

    arch_opts = arch_variants(arch)
    for regex in fill_patterns(patterns, arch):
        matches = [asset for asset in assets if regex.search(_get_asset_name(asset))]
        if matches:
            matches.sort(key=lambda asset: prefer_key(_get_asset_name(asset)))
            return matches[0]

    fallback = [
        asset
        for asset in assets
        if _get_asset_name(asset).endswith(".deb")
        and any(option in _get_asset_name(asset) for option in arch_opts)
    ]
    if fallback:
        fallback.sort(key=lambda asset: prefer_key(_get_asset_name(asset)))
        return fallback[0]
    return None


@dataclass(slots=True, frozen=True)
class ProjectContext:
    project: Project
    arch: str
    out_dir: Path
    release: GitHubRelease
    tag: str | None
    build_version: str | None
    local_versions: list[tuple[VersionTuple, Path]]
    maintainer: str

    @property
    def tag_display(self) -> str:
        return self.tag or "?"

    @property
    def have_latest(self) -> bool:
        if self.tag is None:
            return False
        if self.build_version:
            for _, path in self.local_versions:
                local = parse_version_from_name(path.name)
                if local == self.build_version:
                    return True
            return False
        latest_base = strip_debian_revision(self.tag)
        for _, path in self.local_versions:
            local = parse_version_from_name(path.name)
            if local and strip_debian_revision(local) == latest_base:
                return True
        return False

    @property
    def version_label(self) -> str:
        return self.tag or "0"


def _process_deb_project(context: ProjectContext, build_missing: bool) -> Path | None:
    project = context.project
    if not project.patterns:
        print("  ! type=deb project missing patterns", file=sys.stderr)
        return None

    asset = choose_asset(context.release, project.patterns, context.arch)
    if not asset:
        if project.build_fallback:
            return _process_build_project(
                context,
                build_missing,
                patterns=project.build_patterns,
            )
        print(
            f"  ! no matching asset in release {context.tag_display} for arch={context.arch}",
            file=sys.stderr,
        )
        return None

    url = _get_asset_url(asset)
    if not url:
        print("  ! asset missing download url", file=sys.stderr)
        return None

    if not context.tag:
        print("  ! release missing tag name; skipping download", file=sys.stderr)
        return None

    canon = canonical_arch(context.arch)
    asset_name = _get_asset_name(asset).lower()
    name_part = project.name
    if "musl" in asset_name and not name_part.endswith("-musl"):
        name_part = f"{name_part}-musl"

    dest = context.out_dir / f"{name_part}_{context.version_label}_{canon}.deb"
    if dest.exists():
        print(f"  = already present: {dest.name}", file=sys.stderr)
        return dest

    print(f"  + downloading {dest.name}", file=sys.stderr)
    http_download(url, dest, headers=github_headers())
    return dest


def _process_build_project(
    context: ProjectContext,
    build_missing: bool,
    patterns: list[str] | None = None,
) -> Path | None:
    project = context.project
    if not build_missing:
        print(
            "  = latest release missing locally but --build-missing not set",
            file=sys.stderr,
        )
        return None

    print(f"  * repackaging release @{context.tag_display}", file=sys.stderr)
    asset: GitHubAsset | None = None
    selected_patterns = patterns if patterns is not None else project.patterns
    if selected_patterns:
        asset = choose_asset(context.release, selected_patterns, context.arch)

    musl_hint = bool(asset and "musl" in _get_asset_name(asset).lower())

    # Get release name safely
    release_name = context.release.get("name")
    description = str(release_name) if release_name is not None else project.name

    deb_path = build_deb_from_release(
        project_name=project.name,
        release=context.release,
        arch=context.arch,
        out_dir=context.out_dir,
        version=context.build_version or context.version_label,
        description=description,
        asset=asset,
        patterns=project.patterns,
        extra_files=project.extra_files,
        repo=project.repo,
        musl=musl_hint,
        maintainer=context.maintainer,
    )

    if deb_path is None:
        print("  ! no suitable asset found to repackage", file=sys.stderr)
    return deb_path


def process_project(
    proj: Project,
    arch: str,
    out_dir: Path,
    keep_versions: int,
    include_prereleases: bool,
    build_missing: bool,
    maintainer: str = "deb-party <deb@arzaroth.com>",
    build_debian_revision: int = 1,
) -> Path | None:
    out_dir.mkdir(parents=True, exist_ok=True)

    release = latest_release(proj.repo, include_prereleases)
    if not release:
        print(f"  ! no release found for {proj.name}", file=sys.stderr)
        prune_local_debs(proj.name, out_dir, arch, keep_versions)
        return None

    tag_value = release.get("tag_name")
    sanitized_tag = str(tag_value).lstrip("v") if tag_value is not None else None
    local_versions = discover_local_versions(proj.name, out_dir, arch)
    effective_revision = build_debian_revision
    if proj.build_debian_revision and sanitized_tag:
        target_upstream = (
            proj.build_debian_revision_for.lstrip("v")
            if proj.build_debian_revision_for
            else None
        )
        if target_upstream is not None:
            if sanitized_tag == target_upstream:
                effective_revision = proj.build_debian_revision
        else:
            has_local_same_upstream = False
            for _, path in local_versions:
                local_ver = parse_version_from_name(path.name)
                if local_ver and strip_debian_revision(local_ver) == sanitized_tag:
                    has_local_same_upstream = True
                    break
            if has_local_same_upstream:
                effective_revision = proj.build_debian_revision
    builds_package = proj.type == "build" or (
        proj.type == "deb"
        and proj.build_fallback
        and not (proj.patterns and choose_asset(release, proj.patterns, arch))
    )
    build_version = (
        with_debian_revision(sanitized_tag, effective_revision)
        if sanitized_tag and builds_package
        else None
    )
    context = ProjectContext(
        project=proj,
        arch=arch,
        out_dir=out_dir,
        release=release,
        tag=sanitized_tag,
        build_version=build_version,
        local_versions=local_versions,
        maintainer=maintainer,
    )

    if context.have_latest:
        print(
            f"  = up-to-date (latest {context.tag_display})",
            file=sys.stderr,
        )
        prune_local_debs(proj.name, out_dir, arch, keep_versions)
        return None

    if proj.type == "deb":
        deb_path = _process_deb_project(context, build_missing)
    elif proj.type == "build":
        deb_path = _process_build_project(context, build_missing)
    else:
        print(f"  ! unknown project type: {proj.type}", file=sys.stderr)
        deb_path = None

    if deb_path is not None:
        prune_local_debs(proj.name, out_dir, arch, keep_versions)
    return deb_path


__all__ = [
    "choose_asset",
    "discover_local_versions",
    "parse_version_from_name",
    "parse_version_tuple",
    "prune_local_debs",
    "process_project",
]
