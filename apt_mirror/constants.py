"""Shared constants and compiled regex helpers for the mirror."""

from __future__ import annotations

import os
import re

GITHUB_API_BASE = "https://api.github.com"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

HTTP_TIMEOUT: float = 60.0
SUBPROCESS_TIMEOUT: int = 300  # 5 minutes for docker/aptly commands
DOWNLOAD_BLOCK_SIZE = 1 << 14
LOCKFILE_NAME = ".apt-mirror.lock"

DEFAULT_APTLY_REPO = "upstream"
DEFAULT_APTLY_DISTRIBUTION = "all"
DEFAULT_APTLY_ENDPOINT = "filesystem:srvdeb:."
DEFAULT_APTLY_API_URL = "http://127.0.0.1:8080"

ARCH_CANON = {
    "x86_64": "amd64",
    "aarch64": "arm64",
    "armv8": "arm64",
}

_VER_TOKENIZER = re.compile(r"[A-Za-z0-9]+")
VER_RX = re.compile(
    r"""
    ^(?P<prefix>[^_]+(?=_)|.+?)
    [._-](?P<ver>v?\d+(?:[._-]\d+)*(?:[A-Za-z0-9+~._-]*[A-Za-z0-9+~])?)
    .*?(?P<arch>(amd64|x86_64|arm64|aarch64|armhf|i386|ppc64el|s390x|all))
    \.deb$
""",
    re.X | re.I,
)
MUSL_RX = re.compile(r"musl", re.IGNORECASE)

ARCHIVE_EXTS = (
    ".tar.gz",
    ".tgz",
    ".tar.xz",
    ".tar.bz2",
    ".tar",
    ".zip",
)

DOCKER_IMAGE: str = "debian:bookworm"

__all__ = [
    "ARCH_CANON",
    "ARCHIVE_EXTS",
    "DOWNLOAD_BLOCK_SIZE",
    "DOCKER_IMAGE",
    "DEFAULT_APTLY_API_URL",
    "DEFAULT_APTLY_DISTRIBUTION",
    "DEFAULT_APTLY_ENDPOINT",
    "DEFAULT_APTLY_REPO",
    "GITHUB_API_BASE",
    "GITHUB_TOKEN",
    "HTTP_TIMEOUT",
    "LOCKFILE_NAME",
    "MUSL_RX",
    "VER_RX",
    "_VER_TOKENIZER",
]
