"""Utilities for repackaging upstream release archives into .deb files."""

from __future__ import annotations

import ast
import bz2
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import gzip
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from string.templatelib import Interpolation, Template
from typing import Literal

from .arch import arch_variants, canonical_arch, prefer_key
from . import constants
from .constants import ARCHIVE_EXTS
from .net_http import github_headers, http_download
from .patterns import compile_patterns
from .projects import ExtraFile
from .gh_types import GitHubAsset, GitHubRelease


def _get_str(data: GitHubAsset, key: str, default: str = "") -> str:
    """Safely get a string value from a dictionary."""
    value = data.get(key)
    return str(value) if value is not None else default


def _match_assets_by_patterns(
    assets: list[GitHubAsset],
    patterns: Iterable[str],
    arch: str,
) -> GitHubAsset | None:
    regexes = compile_patterns(patterns, arch)
    for regex in regexes:
        matches = [asset for asset in assets if regex.search(_get_str(asset, "name"))]
        if matches:
            matches.sort(key=lambda asset: prefer_key(_get_str(asset, "name")))
            return matches[0]
    return None


def _match_assets_by_variants(
    assets: list[GitHubAsset], arch: str
) -> GitHubAsset | None:
    variants = arch_variants(arch)
    ranked: list[GitHubAsset] = []
    for asset in assets:
        name = _get_str(asset, "name")
        lower = name.lower()
        if not any(name.endswith(ext) for ext in ARCHIVE_EXTS):
            continue
        if not any(var in lower for var in variants):
            continue
        ranked.append(asset)
    if not ranked:
        return None
    ranked.sort(key=lambda asset: prefer_key(_get_str(asset, "name")))
    return ranked[0]


def ensure_docker() -> None:
    if shutil.which("docker") is None:
        raise RuntimeError("docker is required to build .deb packages")


def select_release_asset(
    release: GitHubRelease,
    arch: str,
    patterns: Iterable[str] | None = None,
) -> GitHubAsset | None:
    assets_data = release.get("assets")
    if not isinstance(assets_data, list):
        return None

    assets: list[GitHubAsset] = []
    for a in assets_data:
        if isinstance(a, dict):
            assets.append(a)

    if not assets:
        return None

    if patterns:
        matched = _match_assets_by_patterns(assets, patterns, arch)
        if matched:
            return matched

    return _match_assets_by_variants(assets, arch)


def unpack_archive(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    name = archive.name.lower()
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(dest)
        return
    # tarfile can auto-detect compression with mode "r:*"
    with tarfile.open(archive, mode="r:*") as tf:
        tf.extractall(dest, filter="data")


def _direct_binary_paths(extracted: Path, project_name: str) -> list[Path]:
    options = [
        extracted / project_name,
        extracted / project_name.replace("-", ""),
        extracted / project_name.replace("_", ""),
    ]
    return [candidate for candidate in options if candidate.is_file()]


def _gather_executable_candidates(extracted: Path) -> list[Path]:
    candidates: list[Path] = []
    for path in extracted.rglob("*"):
        if not path.is_file():
            continue
        try:
            mode = path.stat().st_mode
        except FileNotFoundError:
            continue
        if mode & stat.S_IXUSR:
            candidates.append(path)
    return candidates


def _fallback_regular_file(extracted: Path) -> Path:
    all_files = [p for p in extracted.rglob("*") if p.is_file()]
    if not all_files:
        raise RuntimeError("no files found in release archive")
    all_files.sort(key=lambda p: (len(p.relative_to(extracted).parts), p.name))
    candidate = all_files[0]
    candidate.chmod(candidate.stat().st_mode | stat.S_IXUSR)
    return candidate


def find_primary_binary(extracted: Path, project_name: str) -> Path:
    direct = _direct_binary_paths(extracted, project_name)
    if direct:
        return direct[0]

    candidates = _gather_executable_candidates(extracted)
    if not candidates:
        return _fallback_regular_file(extracted)

    for candidate in candidates:
        if candidate.name == project_name:
            return candidate

    candidates.sort(key=lambda p: (len(p.relative_to(extracted).parts), p.name))
    return candidates[0]


def prepare_payload(extracted: Path) -> Path:
    entries = [p for p in extracted.iterdir() if not p.name.startswith("__MACOSX")]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return extracted


def write_control_file(
    control_dir: Path,
    package_name: str,
    version: str,
    arch: str,
    description: str = "",
    maintainer: str = "deb-party <deb@arzaroth.com>",
    homepage: str | None = None,
) -> None:
    control_dir.mkdir(parents=True, exist_ok=True)
    content = [
        f"Package: {package_name}",
        f"Version: {version}",
        "Section: utils",
        "Priority: optional",
        f"Architecture: {arch}",
        f"Maintainer: {maintainer}",
        (
            f"Description: {description or package_name} "
            "(repackaged from upstream release artifacts)"
        ),
        "",
    ]
    if homepage:
        content.insert(6, f"Homepage: {homepage}")
    (control_dir / "control").write_text("\n".join(content), encoding="utf-8")


def docker_dpkg_build(work_dir: Path, pkg_dir: Path) -> Path:
    ensure_docker()
    work_dir = work_dir.resolve()
    pkg_dir = pkg_dir.resolve()
    pkg_name = pkg_dir.name
    cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{work_dir}:{work_dir}",
        "-w",
        str(work_dir),
        constants.DOCKER_IMAGE,
        "dpkg-deb",
        "--build",
        pkg_name,
    ]
    subprocess.run(cmd, check=True, timeout=constants.SUBPROCESS_TIMEOUT)
    return work_dir / f"{pkg_name}.deb"


def _expanded_values(
    template: str,
    package_name: str,
    variants: Iterable[str],
) -> tuple[str, ...]:
    base = template.replace("{package}", package_name)
    if "{arch}" in base:
        return tuple(base.format(arch=variant) for variant in variants)
    return (base,)


def _resolve_payload_candidate(payload_root: Path, candidate_rel: str) -> Path | None:
    if any(ch in candidate_rel for ch in "*?[]"):
        matches = list(payload_root.glob(candidate_rel))
        if matches:
            return matches[0]
        return None
    candidate = payload_root / candidate_rel
    if candidate.exists():
        return candidate
    return None


def _copy_archive_entry(
    project_name: str,
    payload_root: Path,
    dest_path: Path,
    candidates: tuple[str, ...],
    original_path: str,
) -> bool:
    for candidate_rel in candidates:
        src_path = _resolve_payload_candidate(payload_root, candidate_rel)
        if src_path is None:
            continue
        if src_path.is_dir():
            shutil.copytree(src_path, dest_path, dirs_exist_ok=True)
        else:
            shutil.copy2(src_path, dest_path)
        return True
    print(
        f"[{project_name}] ! archive path not found: {original_path}",
        file=sys.stderr,
    )
    return False


def _ensure_repo_root(
    project_name: str,
    repo: str | None,
    release_tag: str | None,
    scratch_dir: Path,
) -> Path | None:
    if not repo or not release_tag:
        print(
            f"[{project_name}] ! cannot fetch repo file without repo/tag",
            file=sys.stderr,
        )
        return None

    tmp_dir = scratch_dir / "repo"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    repo_archive = tmp_dir / f"{repo.replace('/', '__')}@{release_tag}.tar.gz"
    repo_extract = tmp_dir / f"{repo.replace('/', '__')}@{release_tag}"
    if not repo_extract.exists():
        source_url = f"https://github.com/{repo}/archive/refs/tags/{release_tag}.tar.gz"
        try:
            http_download(source_url, repo_archive, headers=github_headers())
            unpack_archive(repo_archive, repo_extract)
        except Exception as exc:
            print(
                f"[{project_name}] ! failed to fetch repo archive {release_tag}: {exc}",
                file=sys.stderr,
            )
            return None

    return prepare_payload(repo_extract)


def _run_repo_build(
    project_name: str,
    repo_root: Path,
    build_command: str,
    build_workdir: str,
) -> bool:
    workdir = repo_root / build_workdir
    if not workdir.exists():
        print(
            f"[{project_name}] ! repo build workdir not found: {build_workdir}",
            file=sys.stderr,
        )
        return False

    cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{repo_root}:{repo_root}",
        "-w",
        str(workdir),
        constants.DOCKER_IMAGE,
        "sh",
        "-lc",
        build_command,
    ]
    try:
        subprocess.run(cmd, check=True, timeout=constants.SUBPROCESS_TIMEOUT)
    except Exception as exc:
        print(f"[{project_name}] ! repo build failed: {exc}", file=sys.stderr)
        return False

    perms_cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{repo_root}:{repo_root}",
        constants.DOCKER_IMAGE,
        "sh",
        "-lc",
        (
            f"chown -R {os.getuid()}:{os.getgid()} {repo_root} || true; "
            f"find {repo_root} -type d -exec chmod a+rwx {{}} +; "
            f"find {repo_root} -type f -exec chmod a+rw {{}} +"
        ),
    ]
    try:
        subprocess.run(perms_cmd, check=True, timeout=constants.SUBPROCESS_TIMEOUT)
    except Exception as exc:
        print(
            f"[{project_name}] ! repo build permission normalization failed: {exc}",
            file=sys.stderr,
        )
        return False

    return True


def _safe_rmtree(path: Path) -> None:
    def onerror(func, p, exc_info):
        try:
            os.chmod(p, 0o777)
        except OSError:
            pass
        func(p)

    shutil.rmtree(path, onerror=onerror)


def _gzip_file_in_place(dest_path: Path) -> bool:
    if not dest_path.is_file():
        return False

    tmp_path = dest_path.with_suffix(dest_path.suffix + ".tmp")
    try:
        with open(dest_path, "rb") as src, open(tmp_path, "wb") as raw_out:
            with gzip.GzipFile(fileobj=raw_out, mode="wb", mtime=0) as gz_out:
                shutil.copyfileobj(src, gz_out)
        shutil.move(tmp_path, dest_path)
        return True
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _gzip_path_in_place(dest_path: Path) -> bool:
    if dest_path.is_file():
        return _gzip_file_in_place(dest_path)
    if not dest_path.is_dir():
        return False

    def gzip_with_extension(src_path: Path) -> bool:
        gz_path = src_path.with_name(src_path.name + ".gz")
        tmp_path = gz_path.with_suffix(gz_path.suffix + ".tmp")
        try:
            with open(src_path, "rb") as src, open(tmp_path, "wb") as raw_out:
                with gzip.GzipFile(fileobj=raw_out, mode="wb", mtime=0) as gz_out:
                    shutil.copyfileobj(src, gz_out)
            shutil.move(tmp_path, gz_path)
            src_path.unlink(missing_ok=True)
            return True
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    ok = True
    found = False
    for candidate in dest_path.rglob("*"):
        if not candidate.is_file() or candidate.name.endswith(".gz"):
            continue
        found = True
        if not gzip_with_extension(candidate):
            ok = False
    return found and ok


def _copy_repo_entry(
    project_name: str,
    repo: str | None,
    release_tag: str | None,
    dest_path: Path,
    candidates: tuple[str, ...],
    scratch_dir: Path,
    build_command: str | None = None,
    build_workdir: str = ".",
    build_cache: set[str] | None = None,
) -> bool:
    repo_root = _ensure_repo_root(project_name, repo, release_tag, scratch_dir)
    if repo_root is None:
        return False

    if build_command:
        cache_key = f"{repo}|{release_tag}|{build_workdir}|{build_command}"
        should_build = build_cache is None or cache_key not in build_cache
        if should_build and not _run_repo_build(
            project_name, repo_root, build_command, build_workdir
        ):
            return False
        if build_cache is not None:
            build_cache.add(cache_key)

    for candidate_rel in candidates:
        if any(ch in candidate_rel for ch in "*?[]"):
            matches = sorted(repo_root.glob(candidate_rel))
            if not matches:
                continue
            dest_path.mkdir(parents=True, exist_ok=True)
            for match in matches:
                if match.is_dir():
                    shutil.copytree(match, dest_path / match.name, dirs_exist_ok=True)
                else:
                    shutil.copy2(match, dest_path / match.name)
            return True

        src_path = repo_root / candidate_rel
        if not src_path.exists():
            continue

        if src_path.is_dir():
            shutil.copytree(src_path, dest_path, dirs_exist_ok=True)
        else:
            shutil.copy2(src_path, dest_path)
        return True

    return False


@dataclass(slots=True, frozen=True)
class IncludeRef:
    pattern: str
    source: Literal["archive", "repo"] = "archive"


def _parse_include_call(node: ast.AST) -> IncludeRef | None:
    if not isinstance(node, ast.Call):
        return None
    if not isinstance(node.func, ast.Name) or node.func.id not in {"include", "repo"}:
        return None
    if node.keywords or len(node.args) != 1:
        return None
    arg = node.args[0]
    if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
        return None
    source: Literal["archive", "repo"] = "repo" if node.func.id == "repo" else "archive"
    return IncludeRef(arg.value, source=source)


def _extract_conversion(value: int) -> Literal["a", "r", "s"] | None:
    if value < 0:
        return None
    conv = chr(value)
    if conv == "a":
        return "a"
    if conv == "r":
        return "r"
    if conv == "s":
        return "s"
    return None


def _extract_format_spec(node: ast.expr | None) -> str:
    if node is None:
        return ""
    if not isinstance(node, ast.JoinedStr):
        return ""
    parts: list[str] = []
    for value in node.values:
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            parts.append(value.value)
        else:
            return ""
    return "".join(parts)


def _parse_raw_t_template(project_name: str, raw_text: str) -> Template:
    escaped = raw_text.replace("\\", "\\\\").replace("'''", "\\'\\'\\'")
    parsed = ast.parse(f"t'''{escaped}'''", mode="eval")
    if not isinstance(parsed, ast.Expression) or not isinstance(
        parsed.body, ast.TemplateStr
    ):
        return Template(raw_text)

    template_parts: list[str | Interpolation] = []
    for value in parsed.body.values:
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            template_parts.append(value.value)
            continue

        if isinstance(value, ast.Interpolation):
            include_ref = _parse_include_call(value.value)
            expression = value.str if value.str else ""
            conversion = _extract_conversion(value.conversion)
            format_spec = _extract_format_spec(value.format_spec)

            if include_ref is None:
                print(
                    f"[{project_name}] ! unsupported t-string expression: {expression}",
                    file=sys.stderr,
                )
                template_parts.append("{" + expression + "}")
                continue

            template_parts.append(
                Interpolation(include_ref, expression, conversion, format_spec)
            )
            continue

        template_parts.append(str(value))

    if not template_parts:
        return Template("")
    return Template(*template_parts)


def _inject_raw_path_content(
    project_name: str,
    payload_root: Path,
    raw_text: str,
    repo: str | None = None,
    release_tag: str | None = None,
    scratch_dir: Path | None = None,
) -> str:
    template = _parse_raw_t_template(project_name, raw_text)
    rendered_parts: list[str] = []
    for idx, string_part in enumerate(template.strings):
        rendered_parts.append(string_part)
        if idx >= len(template.interpolations):
            continue

        interpolation = template.interpolations[idx]
        value = interpolation.value
        if isinstance(value, IncludeRef):
            if value.source == "archive":
                src_path = _resolve_payload_candidate(payload_root, value.pattern)
                if src_path is None or not src_path.is_file():
                    print(
                        f"[{project_name}] ! raw include not found: {value.pattern}",
                        file=sys.stderr,
                    )
                    rendered_parts.append("{" + interpolation.expression + "}")
                    continue
                rendered_parts.append(src_path.read_text(encoding="utf-8"))
                continue

            if not repo or not release_tag or scratch_dir is None:
                print(
                    f"[{project_name}] ! cannot fetch repo include without repo/tag: {value.pattern}",
                    file=sys.stderr,
                )
                rendered_parts.append("{" + interpolation.expression + "}")
                continue
            if any(ch in value.pattern for ch in "*?[]"):
                print(
                    f"[{project_name}] ! repo include does not support globs: {value.pattern}",
                    file=sys.stderr,
                )
                rendered_parts.append("{" + interpolation.expression + "}")
                continue

            repo_root = _ensure_repo_root(project_name, repo, release_tag, scratch_dir)
            if repo_root is None:
                rendered_parts.append("{" + interpolation.expression + "}")
                continue

            repo_src = repo_root / value.pattern
            if not repo_src.is_file():
                print(
                    f"[{project_name}] ! raw repo include not found: {value.pattern}",
                    file=sys.stderr,
                )
                rendered_parts.append("{" + interpolation.expression + "}")
                continue

            rendered_parts.append(repo_src.read_text(encoding="utf-8"))
            continue

        rendered_parts.append(str(value))
    return "".join(rendered_parts)


def apply_extra_files(
    project_name: str,
    payload_root: Path,
    extra_files: list[ExtraFile],
    pkg_dir: Path,
    release: GitHubRelease,
    repo: str | None,
    scratch_dir: Path,
    arch: str,
    package_name: str,
) -> None:
    if not extra_files:
        return

    release_tag_value = release.get("tag_name")
    release_tag = str(release_tag_value) if release_tag_value is not None else None
    variants = arch_variants(arch)
    build_cache: set[str] = set()

    for entry in extra_files:
        source = entry.source
        dest_candidates = _expanded_values(entry.dest, package_name, variants)
        if not dest_candidates:
            continue
        dest_path = pkg_dir / dest_candidates[0]
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        path_candidates = _expanded_values(entry.path, package_name, variants)

        if entry.mode == "symlink":
            if dest_path.exists() or dest_path.is_symlink():
                dest_path.unlink()
            dest_path.symlink_to(entry.path)
            continue

        copied = False
        if source == "archive":
            copied = _copy_archive_entry(
                project_name,
                payload_root,
                dest_path,
                path_candidates,
                entry.path,
            )
        elif source == "repo":
            copied = _copy_repo_entry(
                project_name,
                repo,
                release_tag,
                dest_path,
                path_candidates,
                scratch_dir,
            )
        elif source == "repo_build":
            if not entry.build_command:
                print(
                    f"[{project_name}] ! repo_build source requires build_command",
                    file=sys.stderr,
                )
                copied = False
                continue
            copied = _copy_repo_entry(
                project_name,
                repo,
                release_tag,
                dest_path,
                path_candidates,
                scratch_dir,
                build_command=entry.build_command,
                build_workdir=entry.build_workdir,
                build_cache=build_cache,
            )
        elif source == "raw":
            raw_text = path_candidates[0]
            rendered = _inject_raw_path_content(
                project_name,
                payload_root,
                raw_text,
                repo=repo,
                release_tag=release_tag,
                scratch_dir=scratch_dir,
            )
            dest_path.write_text(rendered, encoding="utf-8")
            copied = True
        else:
            print(
                f"[{project_name}] ! unknown source '{source}' in extra_files",
                file=sys.stderr,
            )

        if copied and entry.gzip and not _gzip_path_in_place(dest_path):
            print(
                f"[{project_name}] ! unable to gzip extra file at {dest_path}",
                file=sys.stderr,
            )


def _initial_package_name(project_name: str, musl: bool) -> str:
    return f"{project_name}-musl" if musl else project_name


def _deb_destination(
    out_dir: Path, package_name: str, version: str, suffix: str
) -> Path:
    return out_dir / f"{package_name}_{version}_{suffix}.deb"


def _resolve_asset(
    release: GitHubRelease,
    arch: str,
    patterns: Iterable[str] | None,
    provided: GitHubAsset | None,
) -> GitHubAsset | None:
    if provided:
        return provided
    return select_release_asset(release, arch, patterns=patterns)


def _asset_download_url(asset: GitHubAsset) -> str:
    url = asset.get("browser_download_url") or asset.get("url")
    if not url:
        raise RuntimeError("selected asset is missing a download URL")
    return str(url)


def _download_asset_to_path(url: str, asset: GitHubAsset, tmp_path: Path) -> Path:
    name = asset.get("name")
    target = tmp_path / (str(name) if name is not None else "asset")
    http_download(url, target, headers=github_headers())
    return target


def _asset_is_archive(asset_path: Path) -> bool:
    lower = asset_path.name.lower()
    return (
        zipfile.is_zipfile(asset_path)
        or tarfile.is_tarfile(asset_path)
        or any(lower.endswith(ext) for ext in ARCHIVE_EXTS)
    )


def _prepare_payload(
    asset_path: Path,
    tmp_path: Path,
    project_name: str,
) -> tuple[Path, Path, bool]:
    extract_dir = tmp_path / "extract"
    if _asset_is_archive(asset_path):
        unpack_archive(asset_path, extract_dir)
        payload_root = prepare_payload(extract_dir)
        binary_path = find_primary_binary(payload_root, project_name)
        return payload_root, binary_path, True

    lower_name = asset_path.name.lower()
    if lower_name.endswith(".bz2") and not lower_name.endswith(".tar.bz2"):
        payload_root = extract_dir
        payload_root.mkdir(parents=True, exist_ok=True)
        decompressed_name = asset_path.name[: -len(".bz2")]
        binary_path = payload_root / decompressed_name
        with bz2.open(asset_path, "rb") as src, open(binary_path, "wb") as dst:
            shutil.copyfileobj(src, dst)
        binary_path.chmod(
            binary_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
        )
        return payload_root, binary_path, False

    payload_root = extract_dir
    payload_root.mkdir(parents=True, exist_ok=True)
    binary_path = payload_root / asset_path.name
    shutil.copy2(asset_path, binary_path)
    binary_path.chmod(
        binary_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    )
    return payload_root, binary_path, False


def _maybe_adjust_for_musl(
    package_name: str,
    project_name: str,
    musl: bool,
    asset_name: str | None,
    is_archive: bool,
) -> str:
    if musl or not is_archive:
        return package_name
    if (
        asset_name
        and "musl" in asset_name.lower()
        and not package_name.endswith("-musl")
    ):
        return f"{project_name}-musl"
    return package_name


def _stage_binary(pkg_dir: Path, project_name: str, binary_path: Path) -> None:
    bin_dir = pkg_dir / "usr" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    target_bin = bin_dir / project_name
    shutil.copy2(binary_path, target_bin)
    target_bin.chmod(
        target_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    )


def _prepare_doc_dir(pkg_dir: Path, package_name: str) -> Path:
    doc_dir = pkg_dir / "usr" / "share" / "doc" / package_name
    doc_dir.mkdir(parents=True, exist_ok=True)
    return doc_dir


def _copy_doc_files(payload_root: Path, doc_dir: Path) -> None:
    doc_patterns = ("readme", "license", "copying", "changelog", "changes")
    for candidate in payload_root.rglob("*"):
        if not candidate.is_file():
            continue
        name = candidate.name.lower()
        if any(pat in name for pat in doc_patterns):
            dest = doc_dir / candidate.name
            shutil.copy2(candidate, dest)


def _write_standard_metadata(
    doc_dir: Path,
    package_name: str,
    version: str,
    release: GitHubRelease,
    maintainer: str,
) -> None:
    timestamp = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
    changelog_file = doc_dir / "changelog.Debian"
    changelog_file.write_text(
        (
            f"{package_name} ({version}) unstable; urgency=medium\n\n"
            "  * Repackaged upstream release.\n\n"
            f" -- {maintainer}  {timestamp}\n"
        ),
        encoding="utf-8",
    )
    source_url_value = release.get("html_url", "https://github.com")
    source_url = str(source_url_value)
    copyright_file = doc_dir / "copyright"
    copyright_file.write_text(
        (
            f"Upstream-Name: {package_name}\n"
            f"Source: {source_url}\n\n"
            "Files: *\n"
            "License: see upstream project\n"
        ),
        encoding="utf-8",
    )


def build_deb_from_release(
    project_name: str,
    release: GitHubRelease,
    arch: str,
    out_dir: Path,
    version: str,
    description: str = "",
    asset: GitHubAsset | None = None,
    patterns: Iterable[str] | None = None,
    extra_files: list[ExtraFile] | None = None,
    repo: str | None = None,
    musl: bool = False,
    maintainer: str = "deb-party <deb@arzaroth.com>",
) -> Path | None:
    out_dir.mkdir(parents=True, exist_ok=True)

    suffix = canonical_arch(arch)
    package_name = _initial_package_name(project_name, musl)
    existing = _deb_destination(out_dir, package_name, version, suffix)
    if existing.exists():
        return existing

    resolved_asset = _resolve_asset(release, arch, patterns, asset)
    if not resolved_asset:
        return None

    url = _asset_download_url(resolved_asset)

    tmp_path = Path(tempfile.mkdtemp(prefix=f"{project_name}-pkg-"))
    try:
        asset_path = _download_asset_to_path(url, resolved_asset, tmp_path)
        payload_root, binary_path, is_archive = _prepare_payload(
            asset_path, tmp_path, project_name
        )

        asset_name = _get_str(resolved_asset, "name")
        package_name = _maybe_adjust_for_musl(
            package_name, project_name, musl, asset_name, is_archive
        )
        existing = _deb_destination(out_dir, package_name, version, suffix)
        if existing.exists():
            return existing

        pkg_dir = tmp_path / "pkg"
        _stage_binary(pkg_dir, project_name, binary_path)

        doc_dir = _prepare_doc_dir(pkg_dir, package_name)
        _copy_doc_files(payload_root, doc_dir)
        _write_standard_metadata(doc_dir, package_name, version, release, maintainer)

        apply_extra_files(
            project_name=project_name,
            payload_root=payload_root,
            extra_files=extra_files or [],
            pkg_dir=pkg_dir,
            release=release,
            repo=repo,
            scratch_dir=tmp_path,
            arch=arch,
            package_name=package_name,
        )

        write_control_file(
            pkg_dir / "DEBIAN",
            package_name=package_name,
            version=version,
            arch=canonical_arch(arch),
            description=description,
            maintainer=maintainer,
            homepage=f"https://github.com/{repo}" if repo else None,
        )

        deb_tmp = docker_dpkg_build(tmp_path, pkg_dir)
        final_name = f"{package_name}_{version}_{suffix}.deb"
        dest = out_dir / final_name
        shutil.move(deb_tmp, dest)
        print(f"  + built {dest.name}", file=sys.stderr)
        return dest
    finally:
        _safe_rmtree(tmp_path)


__all__ = ["build_deb_from_release", "select_release_asset"]
