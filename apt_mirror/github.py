"""GitHub-specific helpers."""

from __future__ import annotations

from .constants import GITHUB_API_BASE
from .net_http import github_headers, http_json
from .gh_types import GitHubRelease


def latest_release(repo: str, include_prereleases: bool) -> GitHubRelease | None:
    """Fetch the latest release for a GitHub repository.

    Args:
        repo: Repository in format "owner/name"
        include_prereleases: If True, include prereleases; if False, get latest stable

    Returns:
        Release data as dictionary, or None if no release found
    """
    if include_prereleases:
        url = f"{GITHUB_API_BASE}/repos/{repo}/releases?per_page=1"
        result = http_json("GET", url, headers=github_headers())
        if result is None:
            return None
        # Result should be a list of releases
        if isinstance(result, list) and len(result) > 0:
            first = result[0]
            if isinstance(first, dict):
                return first  # type: ignore[return-value]
        return None

    url = f"{GITHUB_API_BASE}/repos/{repo}/releases/latest"
    result = http_json("GET", url, headers=github_headers(), allow_404=True)
    if result is None:
        return None
    if isinstance(result, dict):
        return result  # type: ignore[return-value]
    return None


__all__ = ["latest_release"]
