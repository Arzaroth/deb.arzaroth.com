import json
import os
import sys
import urllib.error
from email.message import Message
from datetime import datetime, timezone
from pathlib import Path

import pytest


ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import apt_mirror.aptly as aptly  # noqa: E402
from apt_mirror.constants import SUBPROCESS_TIMEOUT  # noqa: E402


def test_publish_common_args_handles_optional_fields():
    args = aptly._publish_common_args("main", "stable", ["amd64", "arm64"], "ABC123")
    assert "-component=main" in args
    assert "-distribution=stable" in args
    assert "-architectures=amd64,arm64" in args
    assert "-gpg-key=ABC123" in args


def test_publish_common_args_can_skip_distribution_flag():
    args = aptly._publish_common_args(
        "main", "stable", ["amd64"], "ABC123", include_distribution=False
    )
    assert "-component=main" in args
    assert "-distribution=stable" not in args
    assert "-architectures=amd64" in args
    assert "-gpg-key=ABC123" in args


def test_make_snapshot_name_uses_utc(monkeypatch):
    fake_now = datetime(2024, 1, 2, 3, 4, 5, 123456, tzinfo=timezone.utc)

    class FakeDatetime:
        @staticmethod
        def now(tz=None):
            return fake_now

    monkeypatch.setattr(aptly, "datetime", FakeDatetime)
    name = aptly.make_snapshot_name("repo")
    assert name == "repo-20240102-030405-123456"


def test_aptly_repo_add_cli_runs_subprocess(monkeypatch, tmp_path: Path):
    calls = []

    def fake_run(cmd, check, timeout):
        calls.append((cmd, check, timeout))

    monkeypatch.setattr(aptly.subprocess, "run", fake_run)
    debs = [tmp_path / "a.deb", tmp_path / "b.deb"]

    aptly.aptly_repo_add_cli("upstream", debs)

    assert calls == [
        (
            ["aptly", "repo", "add", "upstream", str(debs[0]), str(debs[1])],
            True,
            SUBPROCESS_TIMEOUT,
        )
    ]


def test_aptly_repo_add_cli_no_debs_noop(monkeypatch):
    called = False

    def fake_run(*args, **kwargs):
        nonlocal called
        called = True

    monkeypatch.setattr(aptly.subprocess, "run", fake_run)

    aptly.aptly_repo_add_cli("upstream", [])

    assert called is False


def test_aptly_publish_exists_cli_parses_raw_output(monkeypatch):
    monkeypatch.setattr(
        aptly,
        "aptly_publish_list_raw",
        lambda: "filesystem:srvdeb:. stable\nfilesystem:srvdeb:. testing\n",
    )

    assert aptly.aptly_publish_exists_cli("filesystem:srvdeb:.", "stable") is True
    assert aptly.aptly_publish_exists_cli("filesystem:srvdeb:.", "unstable") is False


def test_aptly_latest_snapshot_for_repo(monkeypatch):
    monkeypatch.setattr(
        aptly,
        "aptly_snapshot_list_raw",
        lambda: "upstream-20260208-010000-000001\nupstream-20260208-020000-000001\nother-20260208-030000-000001\n",
    )
    assert (
        aptly.aptly_latest_snapshot_for_repo("upstream")
        == "upstream-20260208-020000-000001"
    )
    assert aptly.aptly_latest_snapshot_for_repo("missing") is None


def test_aptly_publish_current_snapshot_cli_parses_publish_list(monkeypatch):
    class Result:
        stdout = (
            "Published repositories:\n"
            " * filesystem:local:. all [amd64] publishes {main: [upstream-20260208-041300-773304]: Snapshot from local repo [upstream]}\n"
        )

    monkeypatch.setattr(
        aptly.subprocess,
        "run",
        lambda *args, **kwargs: Result(),
    )

    snapshot = aptly.aptly_publish_current_snapshot_cli(
        "filesystem:local:.", "all", "main"
    )
    assert snapshot == "upstream-20260208-041300-773304"


def test_aptly_snapshot_list_raw_and_publish_current_snapshot_no_match(monkeypatch):
    calls = []

    class Result:
        stdout = "snap-1\nsnap-2\n"

    def fake_run(cmd, check, capture_output, text, timeout):
        calls.append((cmd, check, capture_output, text, timeout))
        return Result()

    monkeypatch.setattr(aptly.subprocess, "run", fake_run)
    raw = aptly.aptly_snapshot_list_raw()
    assert "snap-1" in raw
    assert calls and calls[0][0][:3] == ["aptly", "snapshot", "list"]

    class PublishResult:
        stdout = (
            "Published repositories:\n"
            " * filesystem:local:. testing [amd64] publishes {main: [snap-1]: Snapshot from local repo [upstream]}\n"
        )

    monkeypatch.setattr(
        aptly.subprocess, "run", lambda *args, **kwargs: PublishResult()
    )
    snapshot = aptly.aptly_publish_current_snapshot_cli(
        "filesystem:local:.", "all", "main"
    )
    assert snapshot is None


def test_aptly_publish_snapshot_cli_builds_expected_command(monkeypatch):
    calls = []

    def fake_run(cmd, check, timeout):
        calls.append((cmd, check, timeout))

    monkeypatch.setattr(aptly.subprocess, "run", fake_run)

    aptly.aptly_publish_snapshot_cli(
        snapshot="repo-20240102-030405-123456",
        endpoint="filesystem:srvdeb:.",
        distribution="stable",
        component="main",
        architectures=["amd64", "arm64"],
        gpg_key="ABC123",
    )

    assert calls == [
        (
            [
                "aptly",
                "publish",
                "snapshot",
                "-component=main",
                "-distribution=stable",
                "-architectures=amd64,arm64",
                "-gpg-key=ABC123",
                "repo-20240102-030405-123456",
                "filesystem:srvdeb:.",
            ],
            True,
            SUBPROCESS_TIMEOUT,
        )
    ]


def test_aptly_api_publish_update_falls_back_to_create(monkeypatch):
    post_calls = []

    def fake_urlopen(*args, **kwargs):
        raise urllib.error.HTTPError(
            url="http://localhost/api/publish/filesystem:srvdeb:./stable",
            code=404,
            msg="not found",
            hdrs=Message(),
            fp=None,
        )

    def fake_http_json(method, url, headers=None, body=None):
        post_calls.append((method, url, headers, body))

    monkeypatch.setattr(aptly.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(aptly, "http_json", fake_http_json)

    aptly.aptly_api_publish_update(
        api_url="http://localhost:8080",
        endpoint="filesystem:srvdeb:.",
        distribution="stable",
        repo="upstream",
    )

    assert len(post_calls) == 1
    method, url, headers, body = post_calls[0]
    assert method == "POST"
    assert url == "http://localhost:8080/api/publish/filesystem:srvdeb:."
    assert headers == {"Content-Type": "application/json"}
    assert isinstance(body, bytes)
    payload = json.loads(body.decode("utf-8"))
    assert payload["Distribution"] == "stable"
    assert payload["Sources"] == [{"Name": "upstream"}]


def test_aptly_api_publish_update_returns_on_success(monkeypatch):
    called = False

    class FakeResponse:
        status = 200
        reason = "OK"

        def read(self, *_args, **_kwargs):
            return b""

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_http_json(*args, **kwargs):
        nonlocal called
        called = True

    monkeypatch.setattr(
        aptly.urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse()
    )
    monkeypatch.setattr(aptly, "http_json", fake_http_json)

    aptly.aptly_api_publish_update(
        api_url="http://localhost:8080",
        endpoint="filesystem:srvdeb:.",
        distribution="stable",
        repo="upstream",
    )

    assert called is False


def test_additional_cli_helpers_call_subprocess(monkeypatch, tmp_path: Path):
    calls = []

    class Result:
        stdout = "filesystem:srvdeb:. stable\n"

    def fake_run(cmd, check, timeout, capture_output=False, text=False):
        calls.append((cmd, check, timeout, capture_output, text))
        if capture_output:
            return Result()
        return None

    monkeypatch.setattr(aptly.subprocess, "run", fake_run)

    aptly.aptly_publish_update_cli("stable", "filesystem:srvdeb:.")
    aptly.aptly_snapshot_create_cli("upstream", "snap")
    raw = aptly.aptly_publish_list_raw()
    aptly.aptly_publish_switch_cli(
        "snap",
        "filesystem:srvdeb:.",
        "stable",
        "main",
        ["amd64"],
        None,
    )

    assert "stable" in raw
    assert any(call[0][:3] == ["aptly", "publish", "update"] for call in calls)
    assert any(call[0][:3] == ["aptly", "snapshot", "create"] for call in calls)
    switch_calls = [
        call for call in calls if call[0][:3] == ["aptly", "publish", "switch"]
    ]
    assert switch_calls
    switch_cmd = switch_calls[0][0]
    assert "-distribution=stable" not in switch_cmd
    assert switch_cmd[-3:] == ["stable", "filesystem:srvdeb:.", "snap"]


def test_aptly_api_upload_and_import(monkeypatch, tmp_path: Path):
    uploaded = []
    posted = []

    class FakeResponse:
        status = 201
        reason = "Created"

        def read(self, *_args, **_kwargs):
            return b""

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_urlopen(req, timeout):
        uploaded.append((req.full_url, timeout))
        return FakeResponse()

    monkeypatch.setattr(aptly.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(aptly, "http_json", lambda *args, **kwargs: posted.append(args))

    src = tmp_path / "pkg.deb"
    src.write_bytes(b"deb")
    aptly.aptly_api_upload("http://localhost:8080", "incoming", src)
    aptly.aptly_api_import("http://localhost:8080", "upstream", "incoming")

    assert uploaded
    assert posted and posted[0][0] == "POST"


def test_aptly_api_upload_raises_for_non_2xx(monkeypatch, tmp_path: Path):
    class FakeResponse:
        status = 500
        reason = "Error"

        def read(self, *_args, **_kwargs):
            return b"boom"

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(
        aptly.urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse()
    )
    src = tmp_path / "pkg.deb"
    src.write_bytes(b"deb")

    with pytest.raises(RuntimeError):
        aptly.aptly_api_upload("http://localhost:8080", "incoming", src)


def test_aptly_api_publish_update_error_paths(monkeypatch):
    class FakeResponse:
        status = 500
        reason = "boom"

        def read(self, *_args, **_kwargs):
            return b"err"

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(
        aptly.urllib.request, "urlopen", lambda *args, **kwargs: FakeResponse()
    )
    with pytest.raises(RuntimeError):
        aptly.aptly_api_publish_update(
            api_url="http://localhost:8080",
            endpoint="filesystem:srvdeb:.",
            distribution="stable",
            repo="upstream",
        )

    def raise_500(*args, **kwargs):
        raise urllib.error.HTTPError(
            url="http://localhost",
            code=500,
            msg="err",
            hdrs=Message(),
            fp=None,
        )

    monkeypatch.setattr(aptly.urllib.request, "urlopen", raise_500)
    with pytest.raises(urllib.error.HTTPError):
        aptly.aptly_api_publish_update(
            api_url="http://localhost:8080",
            endpoint="filesystem:srvdeb:.",
            distribution="stable",
            repo="upstream",
        )
