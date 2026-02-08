"""TypedDict definitions for GitHub API responses."""

from __future__ import annotations

from typing import TypedDict


class GitHubAsset(TypedDict, total=False):
    """GitHub release asset."""

    name: str
    browser_download_url: str
    url: str
    id: int
    size: int
    content_type: str


class GitHubRelease(TypedDict, total=False):
    """GitHub release data."""

    tag_name: str
    name: str
    html_url: str
    assets: list[GitHubAsset]
    prerelease: bool
    draft: bool
    published_at: str
    body: str
    id: int


# For backward compatibility
Asset = GitHubAsset
Release = GitHubRelease

__all__ = ["GitHubAsset", "GitHubRelease", "Asset", "Release"]
