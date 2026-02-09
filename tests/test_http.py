import io
import os
import sys
import urllib.error
from email.message import Message
from types import TracebackType
from typing import Any, cast

import pytest
from tenacity import stop_after_attempt, wait_fixed


ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import apt_mirror.net_http as http  # noqa: E402


@pytest.fixture(autouse=True)
def _fast_http_retries(monkeypatch):
    monkeypatch.setattr(cast(Any, http.http_json).retry, "wait", wait_fixed(0))
    monkeypatch.setattr(cast(Any, http.http_json).retry, "stop", stop_after_attempt(1))
    monkeypatch.setattr(cast(Any, http.http_download).retry, "wait", wait_fixed(0))
    monkeypatch.setattr(
        cast(Any, http.http_download).retry, "stop", stop_after_attempt(1)
    )


class _JsonResponse:
    def __init__(self, payload: bytes, status: int = 200, reason: str = "OK"):
        self._payload = payload
        self.status = status
        self.reason = reason

    def read(self, *_args, **_kwargs) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        return None


class _DownloadResponse(io.BytesIO):
    def __init__(self, payload: bytes, status: int = 200, reason: str = "OK"):
        super().__init__(payload)
        self.status = status
        self.reason = reason

    def __enter__(self):
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        return None


def test_github_headers_includes_accept_and_optional_token(monkeypatch):
    monkeypatch.setattr(http, "GITHUB_TOKEN", None)
    headers = http.github_headers()
    assert headers == {"Accept": "application/vnd.github+json"}

    monkeypatch.setattr(http, "GITHUB_TOKEN", "tok")
    headers = http.github_headers()
    assert headers["Authorization"] == "Bearer tok"


def test_without_auth_handles_none_and_filters_authorization():
    assert http._without_auth(None) == {}
    assert http._without_auth({"Authorization": "x", "Accept": "y"}) == {"Accept": "y"}


def test_http_json_success(monkeypatch):
    monkeypatch.setattr(
        http.urllib.request,
        "urlopen",
        lambda *args, **kwargs: _JsonResponse(b'{"ok": true}', 200, "OK"),
    )

    result = http.http_json("GET", "https://example.invalid")
    assert result == {"ok": True}


def test_http_json_allow_404_returns_none(monkeypatch):
    def fake_urlopen(*args, **kwargs):
        raise urllib.error.HTTPError(
            url="https://example.invalid",
            code=404,
            msg="not found",
            hdrs=Message(),
            fp=None,
        )

    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    result = http.http_json("GET", "https://example.invalid", allow_404=True)
    assert result is None


def test_http_json_retries_once_without_auth_on_401(monkeypatch):
    calls = []

    def fake_urlopen(req, **kwargs):
        calls.append(req.get_header("Authorization"))
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url="https://api.github.com/repos/owner/repo/releases/latest",
                code=401,
                msg="unauthorized",
                hdrs=Message(),
                fp=None,
            )
        return _JsonResponse(b'{"ok": true}', 200, "OK")

    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    result = http.http_json(
        "GET",
        "https://api.github.com/repos/owner/repo/releases/latest",
        headers={"Authorization": "Bearer expired", "Accept": "application/json"},
    )

    assert result == {"ok": True}
    assert calls == ["Bearer expired", None]


def test_http_json_raises_clear_error_if_401_and_unauth_retry_fails(monkeypatch):
    calls = []

    def fake_urlopen(req, **kwargs):
        calls.append(req.get_header("Authorization"))
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url="https://api.github.com/repos/owner/repo/releases/latest",
                code=401,
                msg="unauthorized",
                hdrs=Message(),
                fp=None,
            )
        raise urllib.error.HTTPError(
            url="https://api.github.com/repos/owner/repo/releases/latest",
            code=404,
            msg="not found",
            hdrs=Message(),
            fp=None,
        )

    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="Refresh or unset GITHUB_TOKEN"):
        http.http_json(
            "GET",
            "https://api.github.com/repos/owner/repo/releases/latest",
            headers={"Authorization": "Bearer expired", "Accept": "application/json"},
        )

    assert calls == ["Bearer expired", None]


def test_http_json_raises_on_non_2xx_in_unauth_retry(monkeypatch):
    calls = []

    def fake_urlopen(req, **kwargs):
        calls.append(req.get_header("Authorization"))
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url="https://api.github.com/repos/owner/repo/releases/latest",
                code=401,
                msg="unauthorized",
                hdrs=Message(),
                fp=None,
            )
        return _JsonResponse(b"oops", 500, "boom")

    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="HTTP 500"):
        http.http_json(
            "GET",
            "https://api.github.com/repos/owner/repo/releases/latest",
            headers={"Authorization": "Bearer expired", "Accept": "application/json"},
        )

    assert calls == ["Bearer expired", None]


def test_http_json_raises_on_non_2xx_and_404_without_allow(monkeypatch):
    monkeypatch.setattr(
        http.urllib.request,
        "urlopen",
        lambda *args, **kwargs: _JsonResponse(b"{}", 500, "boom"),
    )
    with pytest.raises(RuntimeError):
        http.http_json("GET", "https://example.invalid")

    def fake_urlopen(*args, **kwargs):
        raise urllib.error.HTTPError(
            url="https://example.invalid",
            code=404,
            msg="not found",
            hdrs=Message(),
            fp=None,
        )

    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    retry_controller = cast(Any, http.http_json).retry
    monkeypatch.setattr(retry_controller, "wait", wait_fixed(0))
    monkeypatch.setattr(retry_controller, "stop", stop_after_attempt(1))
    with pytest.raises(urllib.error.HTTPError):
        http.http_json("GET", "https://example.invalid", allow_404=False)


def test_http_download_success_and_non_2xx_error(monkeypatch, tmp_path):
    target = tmp_path / "file.bin"

    monkeypatch.setattr(
        http.urllib.request,
        "urlopen",
        lambda *args, **kwargs: _DownloadResponse(b"abc", 200, "OK"),
    )
    http.http_download("https://example.invalid/file.bin", target)
    assert target.read_bytes() == b"abc"

    monkeypatch.setattr(
        http.urllib.request,
        "urlopen",
        lambda *args, **kwargs: _DownloadResponse(b"", 500, "boom"),
    )
    try:
        http.http_download("https://example.invalid/file.bin", target)
    except RuntimeError as exc:
        assert "Download failed HTTP 500" in str(exc)
    else:
        raise AssertionError("Expected RuntimeError for non-2xx response")


def test_multipart_form_data_encode_contains_file_and_boundary(tmp_path):
    src = tmp_path / "x.txt"
    src.write_bytes(b"hello")

    body, content_type = http.multipart_form_data_encode("file", "x.txt", src)
    assert "multipart/form-data; boundary=" in content_type
    assert b'Content-Disposition: form-data; name="file"; filename="x.txt"' in body
    assert b"hello" in body


def test_http_download_cleans_partial_file_on_error(monkeypatch, tmp_path):
    target = tmp_path / "file.bin"

    monkeypatch.setattr(
        http.urllib.request,
        "urlopen",
        lambda *args, **kwargs: _DownloadResponse(b"abc", 200, "OK"),
    )
    monkeypatch.setattr(
        http.shutil,
        "copyfileobj",
        lambda src, dst, length: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    with pytest.raises(RuntimeError):
        http.http_download("https://example.invalid/file.bin", target)

    assert not target.with_suffix(".bin.part").exists()


def test_http_download_retries_once_without_auth_on_401(monkeypatch, tmp_path):
    target = tmp_path / "file.bin"
    calls = []

    def fake_urlopen(req, **kwargs):
        calls.append(req.get_header("Authorization"))
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url="https://api.github.com/repos/owner/repo/releases/assets/1",
                code=401,
                msg="unauthorized",
                hdrs=Message(),
                fp=None,
            )
        return _DownloadResponse(b"abc", 200, "OK")

    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    http.http_download(
        "https://api.github.com/repos/owner/repo/releases/assets/1",
        target,
        headers={"Authorization": "Bearer expired", "Accept": "application/json"},
    )

    assert target.read_bytes() == b"abc"
    assert calls == ["Bearer expired", None]


def test_http_download_raises_on_non_2xx_in_unauth_retry(monkeypatch, tmp_path):
    target = tmp_path / "file.bin"
    calls = []

    def fake_urlopen(req, **kwargs):
        calls.append(req.get_header("Authorization"))
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url="https://api.github.com/repos/owner/repo/releases/assets/1",
                code=401,
                msg="unauthorized",
                hdrs=Message(),
                fp=None,
            )
        return _DownloadResponse(b"", 500, "boom")

    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="Download failed HTTP 500"):
        http.http_download(
            "https://api.github.com/repos/owner/repo/releases/assets/1",
            target,
            headers={"Authorization": "Bearer expired", "Accept": "application/json"},
        )
    assert calls == ["Bearer expired", None]


def test_http_download_raises_clear_error_if_401_and_retry_http_error(
    monkeypatch, tmp_path
):
    target = tmp_path / "file.bin"
    calls = []

    def fake_urlopen(req, **kwargs):
        calls.append(req.get_header("Authorization"))
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url="https://api.github.com/repos/owner/repo/releases/assets/1",
                code=401,
                msg="unauthorized",
                hdrs=Message(),
                fp=None,
            )
        raise urllib.error.HTTPError(
            url="https://api.github.com/repos/owner/repo/releases/assets/1",
            code=403,
            msg="forbidden",
            hdrs=Message(),
            fp=None,
        )

    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="Refresh or unset GITHUB_TOKEN"):
        http.http_download(
            "https://api.github.com/repos/owner/repo/releases/assets/1",
            target,
            headers={"Authorization": "Bearer expired", "Accept": "application/json"},
        )
    assert calls == ["Bearer expired", None]


def test_http_download_propagates_http_error_without_auth_header(monkeypatch, tmp_path):
    target = tmp_path / "file.bin"

    def fake_urlopen(req, **kwargs):
        raise urllib.error.HTTPError(
            url="https://example.invalid/file.bin",
            code=403,
            msg="forbidden",
            hdrs=Message(),
            fp=None,
        )

    monkeypatch.setattr(http.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(urllib.error.HTTPError):
        http.http_download("https://example.invalid/file.bin", target)
