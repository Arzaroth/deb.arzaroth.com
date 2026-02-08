"""HTTP helpers shared across the mirror."""

from __future__ import annotations

import json
import shutil
import time
import urllib.error
import urllib.request
from contextlib import suppress
from pathlib import Path

from .constants import (
    DOWNLOAD_BLOCK_SIZE,
    GITHUB_TOKEN,
    HTTP_TIMEOUT,
)
from .retry import default_retry


def github_headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return headers


@default_retry
def http_json(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    allow_404: bool = False,
) -> object | None:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            if not (200 <= resp.status < 300):
                raise RuntimeError(
                    f"HTTP {resp.status} ({resp.reason}) for {url}: {resp.read(200)!r}"
                )
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if allow_404 and exc.code == 404:
            return None
        raise


@default_retry
def http_download(url: str, dest: Path, headers: dict[str, str] | None = None) -> None:
    """Download URL to dest atomically with proper cleanup on failure."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            if not (200 <= resp.status < 300):
                raise RuntimeError(
                    f"Download failed HTTP {resp.status} ({resp.reason}) for {url}"
                )
            with open(tmp, "wb") as fh:
                shutil.copyfileobj(resp, fh, DOWNLOAD_BLOCK_SIZE)
        # Atomic rename on POSIX systems
        tmp.rename(dest)
    except Exception:
        # Clean up partial download on any error
        if tmp.exists():
            with suppress(OSError):
                tmp.unlink()
        raise


def multipart_form_data_encode(
    field_name: str, filename: str, file_path: Path
) -> tuple[bytes, str]:
    boundary = "----apt-mirror-" + hex(int(time.time()))[2:]
    crlf = b"\r\n"
    pre = [
        b"--" + boundary.encode("ascii"),
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"'.encode(
            "utf-8"
        ),
        b"Content-Type: application/octet-stream",
        b"",
    ]
    with open(file_path, "rb") as fh:
        file_bytes = fh.read()
    post = crlf + b"--" + boundary.encode("ascii") + b"--" + crlf
    body = crlf.join(pre) + crlf + file_bytes + post
    content_type = f"multipart/form-data; boundary={boundary}"
    return body, content_type


__all__ = ["github_headers", "http_json", "http_download", "multipart_form_data_encode"]
