import os
import sys


ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import apt_mirror.github as github  # noqa: E402


def test_latest_release_stable_paths(monkeypatch):
    calls = []

    def fake_http_json(*args, **kwargs):
        calls.append((args, kwargs))
        return None

    monkeypatch.setattr(github, "http_json", fake_http_json)
    assert github.latest_release("owner/repo", include_prereleases=False) is None
    assert calls[0][0][0] == "GET"
    assert calls[0][0][1].endswith("/repos/owner/repo/releases/latest")

    monkeypatch.setattr(
        github, "http_json", lambda *args, **kwargs: {"tag_name": "v1.2.3"}
    )
    release = github.latest_release("owner/repo", include_prereleases=False)
    assert release == {"tag_name": "v1.2.3"}

    monkeypatch.setattr(github, "http_json", lambda *args, **kwargs: ["not-a-dict"])
    assert github.latest_release("owner/repo", include_prereleases=False) is None


def test_latest_release_prerelease_paths(monkeypatch):
    calls = []

    def fake_http_json(*args, **kwargs):
        calls.append((args, kwargs))
        return None

    monkeypatch.setattr(github, "http_json", fake_http_json)
    assert github.latest_release("owner/repo", include_prereleases=True) is None
    assert calls[0][0][0] == "GET"
    assert calls[0][0][1].endswith("/repos/owner/repo/releases?per_page=1")

    monkeypatch.setattr(
        github,
        "http_json",
        lambda *args, **kwargs: [{"tag_name": "v2.0.0-rc1"}],
    )
    release = github.latest_release("owner/repo", include_prereleases=True)
    assert release == {"tag_name": "v2.0.0-rc1"}

    monkeypatch.setattr(github, "http_json", lambda *args, **kwargs: [])
    assert github.latest_release("owner/repo", include_prereleases=True) is None
