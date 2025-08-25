#!/usr/bin/env python3
"""
Fetch latest GitHub Releases for a curated set of CLI tools, prefer musl-linked
.deb assets when available, optionally build selected Rust tools via cargo-deb
(including manpages/completions when upstream config supports it), and publish
into an Aptly-managed APT repository.

Features
========
- Per-project matching rules (regex), with musl-first preference.
- Extracts version and arch from asset name (or falls back to release tag).
- Target architecture filter (default: amd64) via --arch.
- Two Aptly integration modes:
  * CLI (default): invokes `aptly` safely via subprocess (no shell).
  * API: talks to `aptly api serve` via HTTP.
- Locking: prevents concurrent runs on the same --out directory.
- No third-party Python deps beyond `urllib3` (as requested).

Requirements
============
- System tools: `git`, `cargo` + `cargo-deb` for build-mode projects, `aptly`.
- If using Aptly API mode, ensure the service is running (e.g. systemd unit)
  and pass --aptly-mode=api (default is CLI).
- If publishing to a filesystem endpoint, configure aptly (see comments below).

Examples
========
  export GITHUB_TOKEN=ghp_xxx  # optional but recommended (rate limits)
  ./ghr_pull_and_publish.py \
      --out /srv/domain.tld/deb/pool/upstream \
      --arch amd64 \
      --aptly-mode cli \
      --aptly-repo myrepo \
      --aptly-distribution all \
      --aptly-endpoint filesystem:srvdeb:. \
      --only bat fd lsd

Later you could cron it. For API mode add: --aptly-mode api --aptly-api-url http://127.0.0.1:8080

Notes on manpages & completions
===============================
For Rust tools built with `cargo-deb`, manpages/completions/etc. are included if
upstream has configured them in Cargo.toml (package.metadata.deb.*) or the build
generates them during `cargo deb`. This script does not fabricate those assets;
it respects upstream packaging configuration.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

# ------------------------- Constants & Defaults ------------------------------

GITHUB_API_BASE = "https://api.github.com"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")  # optional, recommended

HTTP_TIMEOUT = 60.0
LOCKFILE_NAME = ".ghr-pull.lock"
DEFAULT_ARCH = "amd64"  # target arch (for asset selection)

# Aptly defaults (tune to your environment)
DEFAULT_APTLY_REPO = "myrepo"  # local repo name inside aptly
DEFAULT_APTLY_DISTRIBUTION = "all"  # single codename we publish, e.g. "all"
# If using a filesystem endpoint configured in /etc/aptly.conf `FileSystemPublishEndpoints`
# e.g. { "srvdeb": { "rootDir": "/srv/domain.tld/deb/htdocs", "linkMethod": "copy" } }
# then ENDPOINT should be "filesystem:srvdeb:." to publish at the root of that htdocs dir.
DEFAULT_APTLY_ENDPOINT = "filesystem:srvdeb:."
DEFAULT_APTLY_API_URL = "http://127.0.0.1:8080"

DOWNLOAD_BLOCK_SIZE = 1 << 13

# Map some common arch spellings to the APT arch canonical name
ARCH_CANON = {
    "x86_64": "amd64",
    "amd64": "amd64",
    "aarch64": "arm64",
    "arm64": "arm64",
}

# Patterns we will try for extracting version and arch from filenames
VERSION_PATTERNS = [
    re.compile(
        r"_(?P<ver>\d[\w\.\+\-:]*?)_(?P<arch>[^_/]+)\.deb$"
    ),  # ..._1.2.3_amd64.deb
    re.compile(
        r"-(?P<ver>\d[\w\.\+\-:]*?)[._-](?P<arch>(amd64|arm64|x86_64|aarch64))\.deb$"
    ),
    re.compile(r"_(?P<ver>v?\d[\w\.\+\-:]*)\.deb$"),  # fallback ..._1.2.3.deb
]


# ------------------------- Data Models ---------------------------------------


@dataclass
class Asset:
    name: str
    url: str
    size: int
    content_type: Optional[str]
    version: Optional[str] = None
    arch: Optional[str] = None
    is_musl: bool = False


@dataclass
class Project:
    repo: str


@dataclass
class DebProject(Project):
    patterns: List[str]


@dataclass
class BinProject(Project):
    build: bool = True


# ------------------------- Project Configuration ----------------------------
# Patterns are evaluated in order; the first match wins. Use {{ARCH}} placeholder
# to be replaced by the desired target arch (e.g., amd64, arm64).

PROJECTS: Dict[str, DebProject | BinProject] = {
    # Prebuilt .deb projects with musl preference where available
    "bat": DebProject(
        repo="sharkdp/bat",
        patterns=[
            r"bat-musl_.*_musl-linux-{{ARCH}}\.deb$",
            r"bat-musl_.*_{{ARCH}}\.deb$",
            r"bat_.*_{{ARCH}}\.deb$",
        ],
    ),
    "delta": DebProject(
        repo="dandavison/delta",
        patterns=[
            r"git-delta-musl_.*_{{ARCH}}\.deb$",
            r"git-delta_.*_{{ARCH}}\.deb$",
        ],
    ),
    "fd": DebProject(
        repo="sharkdp/fd",
        patterns=[
            r"fd-musl_.*_{{ARCH}}\.deb$",
            r"fd_.*_{{ARCH}}\.deb$",
        ],
    ),
    "dust": DebProject(
        repo="bootandy/dust",
        patterns=[
            r"du-dust-musl_.*_{{ARCH}}\.deb$",
            r"du-dust_.*_{{ARCH}}\.deb$",
        ],
    ),
    "hexyl": DebProject(
        repo="sharkdp/hexyl",
        patterns=[
            r"hexyl-musl_.*_{{ARCH}}\.deb$",
            r"hexyl_.*_{{ARCH}}\.deb$",
        ],
    ),
    "hyperfine": DebProject(
        repo="sharkdp/hyperfine",
        patterns=[
            r"hyperfine-musl_.*_{{ARCH}}\.deb$",
            r"hyperfine_.*_{{ARCH}}\.deb$",
        ],
    ),
    "lsd": DebProject(
        repo="lsd-rs/lsd",
        patterns=[
            r"lsd-musl_.*_{{ARCH}}(?:_xz)?\.deb$",
            r"lsd_.*_{{ARCH}}(?:_xz)?\.deb$",
        ],
    ),
    "ripgrep": DebProject(  # typically glibc deb only
        repo="BurntSushi/ripgrep",
        patterns=[
            r"ripgrep-musl_.*_{{ARCH}}\.deb$",
            r"ripgrep_.*_{{ARCH}}\.deb$",
        ],
    ),
    "watchexec": DebProject(
        repo="watchexec/watchexec",
        patterns=[
            r".*watchexec.*musl.*(x86_64|{{ARCH}}).*\.deb$",
            r".*watchexec.*{{ARCH}}.*\.deb$",
        ],
    ),
    "xh": DebProject(
        repo="ducaale/xh",
        patterns=[
            r"xh-musl_.*_{{ARCH}}\.deb$",
            r"xh_.*_{{ARCH}}\.deb$",
        ],
    ),
    # Build-from-source (Rust) with cargo-deb on the release tag.
    # cargo-deb will include manpages/completions if upstream configured them.
    "zellij": BinProject(repo="zellij-org/zellij"),
    "sd": BinProject(repo="chmln/sd"),
    "procs": BinProject(repo="dalance/procs"),
    "ouch": BinProject(repo="ouch-org/ouch"),
    "tealdeer": BinProject(repo="dbrgn/tealdeer"),
}


# ------------------------- Helpers --------------------------------------


def canonical_arch(arch: str) -> str:
    return ARCH_CANON.get(arch, arch)


def _gh_headers() -> Dict[str, str]:
    headers = {"Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return headers


def http_json(
    method: str,
    url: str,
    headers: Optional[Dict[str, str]] = None,
    body: Optional[bytes] = None,
) -> dict:
    """Issue an HTTP request and decode JSON; raises on non-2xx."""
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        if not (200 <= resp.status < 300):
            raise RuntimeError(
                f"HTTP {resp.status} ({resp.reason}) for {url}: {resp.read(200)!r}"
            )
        return json.loads(resp.read().decode("utf-8"))


def http_download(
    url: str, dest: Path, headers: Optional[Dict[str, str]] = None
) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers=headers or {})
    with (
        urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp,
        open(tmp, "wb") as f,
    ):
        if not (200 <= resp.status < 300):
            raise RuntimeError(
                f"Download failed HTTP {resp.status} ({resp.reason}) for {url}: {resp.read(200)!r}"
            )
        shutil.copyfileobj(resp, f, DOWNLOAD_BLOCK_SIZE)
    tmp.rename(dest)


def multipart_form_data_encode(
    field_name: str, filename: str, file_path: Path
) -> Tuple[bytes, str]:
    """
    Build a simple multipart/form-data body for a single file field.
    Returns (body_bytes, content_type_header)
    """
    boundary = "----ghr-pull-" + hex(int(time.time()))[2:]
    crlf = b"\r\n"
    pre = []
    pre.append(b"--" + boundary.encode("ascii"))
    pre.append(
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"'.encode(
            "utf-8"
        )
    )
    pre.append(b"Content-Type: application/octet-stream")
    pre.append(b"")
    pre_bytes = crlf.join(pre) + crlf
    post = crlf + b"--" + boundary.encode("ascii") + b"--" + crlf

    # Read file content
    with open(file_path, "rb") as f:
        file_bytes = f.read()

    body = pre_bytes + file_bytes + post
    content_type = f"multipart/form-data; boundary={boundary}"
    return body, content_type


# ------------------------- GitHub helpers ------------------------------------


def gh_latest_release(repo: str) -> dict:
    url = f"{GITHUB_API_BASE}/repos/{repo}/releases/latest"
    return http_json("GET", url, headers=_gh_headers())


def assets_from_release(release: dict) -> List[Asset]:
    out: List[Asset] = []
    for a in release.get("assets", []):
        out.append(
            Asset(
                name=a.get("name") or "",
                url=a.get("browser_download_url") or "",
                size=int(a.get("size") or 0),
                content_type=a.get("content_type"),
            )
        )
    return out


# ------------------------- Matching & Parsing --------------------------------


def fill_patterns(patterns: List[str], arch: str) -> List[re.Pattern[str]]:
    canon = canonical_arch(arch)
    out = []
    for p in patterns:
        p2 = p.replace("{{ARCH}}", canon)
        out.append(re.compile(p2))
    return out


def choose_asset(
    assets: List[Asset], patterns: List[str], arch: str
) -> Optional[Asset]:
    """Choose first asset matching any of the ordered regex patterns."""
    regs = fill_patterns(patterns, arch)
    for rgx in regs:
        for a in assets:
            if rgx.search(a.name):
                enrich_asset(a)
                return a
    return None


def enrich_asset(a: Asset) -> None:
    """Try to fill version/arch/is_musl from asset name."""
    s = a.name
    a.is_musl = bool(re.search(r"musl", s))
    # Try to extract version/arch
    for rx in VERSION_PATTERNS:
        m = rx.search(s)
        if m:
            a.version = m.group("ver")
            raw_arch = m.group("arch").lower()
            a.arch = ARCH_CANON.get(raw_arch, raw_arch)
            break


# ------------------------- Build (cargo-deb) ---------------------------------


def ensure_tool(tool: str) -> None:
    if shutil.which(tool) is None:
        raise RuntimeError(f"Required tool not found in PATH: {tool}")


def cargo_deb_build(repo: str, tag: str, out_dir: Path) -> Path:
    """Clone repo at tag and run `cargo deb`. Returns path to built .deb.
    This respects upstream cargo-deb config including manpages/completions.
    """
    ensure_tool("git")
    ensure_tool("cargo")
    # cargo-deb is a cargo subcommand; check presence
    if shutil.which("cargo-deb") is None:
        # try cargo install cargo-deb? opt-in could be implemented; for now, require it.
        raise RuntimeError(
            "cargo-deb is required (install with: cargo install cargo-deb)"
        )

    tmp = Path(tempfile.mkdtemp(prefix="build-"))
    try:
        repo_url = f"https://github.com/{repo}.git"
        subprocess.run(
            ["git", "clone", "--depth=1", "--branch", tag, repo_url, str(tmp)],
            check=True,
        )
        # Build; --locked to respect Cargo.lock
        subprocess.run(["cargo", "deb", "--locked"], cwd=str(tmp), check=True)
        debs = sorted((tmp / "target" / "debian").glob("*.deb"))
        if not debs:
            raise RuntimeError(f"No .deb produced by cargo-deb for {repo}@{tag}")
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / debs[0].name
        shutil.move(str(debs[0]), dest)
        return dest
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------- Aptly Integration ---------------------------------


def aptly_add_cli(deb_path: Path, repo: str) -> None:
    subprocess.run(["aptly", "repo", "add", repo, str(deb_path)], check=True)


def aptly_publish_update_cli(distribution: str, endpoint: str) -> None:
    # Syntax: aptly publish update <distribution> <prefix>
    # where endpoint like filesystem:srvdeb:. encodes the storage+prefix.
    subprocess.run(["aptly", "publish", "update", distribution, endpoint], check=True)


def aptly_api_upload(api_url: str, upload_dir: str, file_path: Path) -> None:
    # POST /api/files/<dir>  (multipart file upload)
    body, content_type = multipart_form_data_encode("file", file_path.name, file_path)
    headers = {"Content-Type": content_type}
    url = f"{api_url.rstrip('/')}/api/files/{upload_dir}"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        if not (200 <= resp.status < 300):
            raise RuntimeError(
                f"Aptly API upload failed: HTTP {resp.status} ({resp.reason}) for {url}: {resp.read(200)!r}"
            )


def aptly_api_import(api_url: str, repo: str, upload_dir: str) -> None:
    url = f"{api_url.rstrip('/')}/api/repos/{repo}/file/{upload_dir}"
    http_json("POST", url)


def aptly_api_publish_update(
    api_url: str, endpoint: str, distribution: str, repo: str
) -> None:
    # Try update; if 404 (not yet published), publish initial
    url = f"{api_url.rstrip('/')}/api/publish/{endpoint}/{distribution}"
    req = urllib.request.Request(
        url, data=b"{}", headers={"Content-Type": "application/json"}, method="PUT"
    )
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        if resp.status == 404:
            # Initial publish
            url_pub = f"{api_url.rstrip('/')}/api/publish/{endpoint}"
            payload = {
                "SourceKind": "local",
                "Sources": [{"Name": repo}],
                "Distribution": distribution,
            }
            http_json(
                "POST",
                url_pub,
                headers={"Content-Type": "application/json"},
                body=json.dumps(payload).encode("utf-8"),
            )
        elif not (200 <= resp.status < 300):
            raise RuntimeError(
                f"Aptly API publish update failed: HTTP {resp.status} ({resp.reason}) for {url}: {resp.read(200)!r}"
            )


# ------------------------- Main pipeline -------------------------------------


def acquire_lock(lock_path: Path):
    lock_fh = open(lock_path, "w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(
            f"Another instance appears to be running (lock: {lock_path}).",
            file=sys.stderr,
        )
        sys.exit(1)
    return lock_fh


def process_prebuilt(
    project: str, cfg: DebProject, arch: str, out_dir: Path
) -> Optional[Path]:
    release = gh_latest_release(cfg.repo)
    assets = assets_from_release(release)
    tag = release.get("tag_name")
    if not assets:
        print(f"  ! No assets listed for {project} ({cfg.repo})", file=sys.stderr)
        return None
    asset = choose_asset(assets, cfg.patterns, arch)
    if not asset:
        print(
            f"  ! No matching .deb asset for {project} (arch={arch})", file=sys.stderr
        )
        return None
    # Fill version from tag if missing (strip leading 'v')
    if not asset.version:
        if tag:
            asset.version = tag.lstrip("v")
    # Fill arch if missing
    if not asset.arch:
        asset.arch = arch
    dest = out_dir / asset.name
    if dest.exists():
        print(f"  = already present: {dest}", file=sys.stderr)
        return dest
    print(f"  + downloading: {asset.name}", file=sys.stderr)
    http_download(asset.url, dest, headers=_gh_headers())
    return dest


def process_build(project: str, cfg: BinProject, out_dir: Path) -> Optional[Path]:
    release = gh_latest_release(cfg.repo)
    tag = release.get("tag_name")
    if not tag:
        print(f"  ! No tag found for {project}", file=sys.stderr)
        return None
    print(f"  + building via cargo-deb @ {tag}", file=sys.stderr)
    try:
        deb = cargo_deb_build(cfg.repo, tag, out_dir)
        return deb
    except Exception as e:
        print(f"  ! build failed: {e}", file=sys.stderr)
        return None


def safe_iter_projects(only: Optional[List[str]]) -> Iterable[Tuple[str, Project]]:
    if only:
        for name in only:
            if name not in PROJECTS:
                raise KeyError(f"Unknown project: {name}")
            yield name, PROJECTS[name]
    else:
        for k, v in PROJECTS.items():
            yield k, v


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Directory to save downloaded/built .deb files (pool area)",
    )
    ap.add_argument(
        "--arch",
        default=DEFAULT_ARCH,
        help="Target architecture to match (default: amd64)",
    )
    ap.add_argument(
        "--aptly-mode",
        choices=["cli", "api"],
        default="cli",
        help="Integrate with Aptly via CLI (default) or REST API",
    )
    ap.add_argument(
        "--aptly-repo", default=DEFAULT_APTLY_REPO, help="Aptly local repo name"
    )
    ap.add_argument(
        "--aptly-distribution",
        default=DEFAULT_APTLY_DISTRIBUTION,
        help="Distribution codename to publish (e.g. 'all')",
    )
    ap.add_argument(
        "--aptly-endpoint",
        default=DEFAULT_APTLY_ENDPOINT,
        help="Publish endpoint (e.g. 'filesystem:srvdeb:.')",
    )
    ap.add_argument(
        "--aptly-api-url",
        default=DEFAULT_APTLY_API_URL,
        help="Aptly API base URL when --aptly-mode=api",
    )
    ap.add_argument("--only", nargs="*", help="Restrict to specific projects by name")
    ap.add_argument(
        "--no-publish",
        action="store_true",
        help="Do not publish/update aptly (just add to repo)",
    )
    args = ap.parse_args()

    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    lock_fh = acquire_lock(out_dir / LOCKFILE_NAME)

    def _release_and_exit(signum, frame):
        try:
            lock_fh.close()
        finally:
            sys.exit(1)

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, _release_and_exit)

    added_any = False
    try:
        for name, cfg in safe_iter_projects(args.only):
            print(f"→ {name}")
            try:
                deb = None
                if isinstance(cfg, BinProject):
                    if cfg.build:
                        deb = process_build(name, cfg, out_dir)
                elif isinstance(cfg, DebProject):
                    deb = process_prebuilt(name, cfg, args.arch, out_dir)
                if not deb:
                    continue
                # Add to aptly
                if args.aptly_mode == "cli":
                    aptly_add_cli(deb, args.aptly_repo)
                else:
                    # Using repo name also as upload dir is a convenient convention
                    aptly_api_upload(args.aptly_api_url, args.aptly_repo, deb)
                    aptly_api_import(
                        args.aptly_api_url, args.aptly_repo, args.aptly_repo
                    )
                added_any = True
            except subprocess.CalledProcessError as e:
                print(f"  ! Subprocess failed ({e.cmd}): {e}", file=sys.stderr)
            except Exception as e:
                print(f"  ! Error: {e}", file=sys.stderr)

        # Publish/update once at the end
        if added_any and not args.no_publish:
            if args.aptly_mode == "cli":
                aptly_publish_update_cli(args.aptly_distribution, args.aptly_endpoint)
            else:
                aptly_api_publish_update(
                    args.aptly_api_url,
                    args.aptly_endpoint,
                    args.aptly_distribution,
                    args.aptly_repo,
                )

        # Keep lock fd open until exit; exiting will release it
        print("Done.")
    finally:
        try:
            lock_fh.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
