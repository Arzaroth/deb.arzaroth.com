"""Aptly integration helpers."""

from __future__ import annotations

import json
import re
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone
from collections.abc import Iterable
from pathlib import Path

from . import constants
from .net_http import http_json, multipart_form_data_encode


# ----------------------------- CLI helpers ---------------------------------


def aptly_repo_add_cli(repo: str, debs: Iterable[Path]) -> None:
    paths = [str(path) for path in debs]
    if not paths:
        return
    cmd = ["aptly", "repo", "add", repo, *paths]
    subprocess.run(cmd, check=True, timeout=constants.SUBPROCESS_TIMEOUT)


def aptly_publish_update_cli(distribution: str, endpoint: str) -> None:
    subprocess.run(
        ["aptly", "publish", "update", distribution, endpoint],
        check=True,
        timeout=constants.SUBPROCESS_TIMEOUT,
    )


def aptly_snapshot_create_cli(repo: str, snapshot_name: str) -> None:
    subprocess.run(
        ["aptly", "snapshot", "create", snapshot_name, "from", "repo", repo],
        check=True,
        timeout=constants.SUBPROCESS_TIMEOUT,
    )


def aptly_publish_list_raw() -> str:
    result = subprocess.run(
        ["aptly", "publish", "list", "-raw"],
        check=True,
        capture_output=True,
        text=True,
        timeout=constants.SUBPROCESS_TIMEOUT,
    )
    return result.stdout


def aptly_snapshot_list_raw() -> str:
    result = subprocess.run(
        ["aptly", "snapshot", "list", "-raw"],
        check=True,
        capture_output=True,
        text=True,
        timeout=constants.SUBPROCESS_TIMEOUT,
    )
    return result.stdout


def aptly_latest_snapshot_for_repo(repo: str) -> str | None:
    prefix = f"{repo}-"
    candidates = [
        line.strip()
        for line in aptly_snapshot_list_raw().splitlines()
        if line.strip().startswith(prefix)
    ]
    if not candidates:
        return None
    return max(candidates)


def aptly_publish_current_snapshot_cli(
    endpoint: str, distribution: str, component: str
) -> str | None:
    result = subprocess.run(
        ["aptly", "publish", "list"],
        check=True,
        capture_output=True,
        text=True,
        timeout=constants.SUBPROCESS_TIMEOUT,
    )
    pattern = re.compile(rf"{re.escape(component)}:\s*\[([^\]]+)\]")
    for line in result.stdout.splitlines():
        text = line.strip()
        if endpoint not in text:
            continue
        if distribution not in text:
            continue
        match = pattern.search(text)
        if match:
            return match.group(1)
    return None


def aptly_publish_exists_cli(endpoint: str, distribution: str) -> bool:
    raw = aptly_publish_list_raw()
    for line in raw.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[0] == endpoint and parts[1] == distribution:
            return True
    return False


def _publish_common_args(
    component: str,
    distribution: str,
    architectures: Iterable[str],
    gpg_key: str | None,
    include_distribution: bool = True,
) -> list[str]:
    args: list[str] = []
    if component:
        args.append(f"-component={component}")
    if include_distribution and distribution:
        args.append(f"-distribution={distribution}")
    arch_list = [arch for arch in architectures if arch]
    if arch_list:
        args.append(f"-architectures={','.join(arch_list)}")
    if gpg_key:
        args.append(f"-gpg-key={gpg_key}")
    return args


def aptly_publish_snapshot_cli(
    snapshot: str,
    endpoint: str,
    distribution: str,
    component: str,
    architectures: Iterable[str],
    gpg_key: str | None,
) -> None:
    cmd = ["aptly", "publish", "snapshot"]
    cmd.extend(_publish_common_args(component, distribution, architectures, gpg_key))
    cmd.extend([snapshot, endpoint])
    subprocess.run(cmd, check=True, timeout=constants.SUBPROCESS_TIMEOUT)


def aptly_publish_switch_cli(
    snapshot: str,
    endpoint: str,
    distribution: str,
    component: str,
    architectures: Iterable[str],
    gpg_key: str | None,
) -> None:
    cmd = ["aptly", "publish", "switch"]
    cmd.extend(
        _publish_common_args(
            component,
            distribution,
            architectures,
            gpg_key,
            include_distribution=False,
        )
    )
    # Aptly syntax: publish switch <distribution> [[<endpoint>:]<prefix>] <new-source>
    cmd.extend([distribution, endpoint, snapshot])
    subprocess.run(cmd, check=True, timeout=constants.SUBPROCESS_TIMEOUT)


def make_snapshot_name(repo: str) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    return f"{repo}-{ts}"


# ----------------------------- API helpers ---------------------------------


def aptly_api_upload(api_url: str, upload_dir: str, file_path: Path) -> None:
    body, content_type = multipart_form_data_encode("file", file_path.name, file_path)
    headers = {"Content-Type": content_type}
    url = f"{api_url.rstrip('/')}/api/files/{upload_dir}"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=constants.HTTP_TIMEOUT) as resp:
        if not (200 <= resp.status < 300):
            raise RuntimeError(
                f"Aptly API upload failed: HTTP {resp.status} ({resp.reason}) for {url}: {resp.read(200)!r}"
            )


def aptly_api_import(api_url: str, repo: str, upload_dir: str) -> None:
    url = f"{api_url.rstrip('/')}/api/repos/{repo}/file/{upload_dir}"
    http_json("POST", url, headers={"Content-Type": "application/json"})


def aptly_api_publish_update(
    api_url: str, endpoint: str, distribution: str, repo: str
) -> None:
    url = f"{api_url.rstrip('/')}/api/publish/{endpoint}/{distribution}"
    req = urllib.request.Request(
        url,
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="PUT",
    )
    try:
        with urllib.request.urlopen(req, timeout=constants.HTTP_TIMEOUT) as resp:
            if 200 <= resp.status < 300:
                return
            if resp.status != 404:
                raise RuntimeError(
                    f"Aptly API publish update failed: HTTP {resp.status} ({resp.reason}) for {url}: {resp.read(200)!r}"
                )
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
    payload = {
        "SourceKind": "local",
        "Sources": [{"Name": repo}],
        "Distribution": distribution,
    }
    publish_url = f"{api_url.rstrip('/')}/api/publish/{endpoint}"
    http_json(
        "POST",
        publish_url,
        headers={"Content-Type": "application/json"},
        body=json.dumps(payload).encode("utf-8"),
    )


__all__ = [
    "aptly_repo_add_cli",
    "aptly_publish_update_cli",
    "aptly_snapshot_create_cli",
    "aptly_publish_exists_cli",
    "aptly_publish_current_snapshot_cli",
    "aptly_publish_snapshot_cli",
    "aptly_publish_switch_cli",
    "aptly_snapshot_list_raw",
    "aptly_latest_snapshot_for_repo",
    "make_snapshot_name",
    "aptly_api_import",
    "aptly_api_publish_update",
    "aptly_api_upload",
]
