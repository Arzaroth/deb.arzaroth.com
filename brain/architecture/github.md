# GitHub and HTTP

All network access is stdlib `urllib`, wrapped in two helpers.

## Release lookup

`github.latest_release(repo, include_prereleases)`:

- stable (default): `GET /repos/{repo}/releases/latest`; a 404 (no release yet)
  returns `None`, and the project is skipped with `! no release found` (its
  local files are still pruned).
- `--include-prereleases`: `GET /repos/{repo}/releases?per_page=1`, the newest
  release of any kind.

The tag becomes the version: `tag_name` with one leading `v` stripped.

## Auth and the 401 fallback

`GITHUB_TOKEN` is read once, at import time (`constants.GITHUB_TOKEN`), and sent as
`Authorization: Bearer` on API calls and asset downloads. Without it the
unauthenticated limit (60 requests/hour) is hit after a few dozen projects.

When a request with a token gets HTTP 401 (expired or revoked token),
`http_json` and `http_download` retry once without the header; if that also fails
they raise `GitHub authentication failed with the configured token ... Refresh or
unset GITHUB_TOKEN.` An expired token therefore degrades to unauthenticated rather
than failing every project.

## Retry and downloads

- `retry.default_retry` (tenacity): 3 attempts, 10 s apart, on `URLError`,
  `HTTPError`, `TimeoutError` and `OSError`. Both helpers carry it, so a 404
  without `allow_404` is retried too before it propagates.
- `http_download` streams to `<dest>.part` and renames on success, deleting the
  partial file on any error: a crashed run never leaves a truncated `.deb` that
  the next run would treat as present.
- Timeout per request: `constants.HTTP_TIMEOUT` (60 s, `config.http_timeout`).

## Sources

- `apt_mirror/github.py`
- `apt_mirror/net_http.py` (`github_headers`, `http_json`, `http_download`, `multipart_form_data_encode`)
- `apt_mirror/retry.py`
- `apt_mirror/gh_types.py`
- `tests/test_http.py`, `tests/test_github.py`
