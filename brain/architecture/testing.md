# Testing

`uv run pytest -q` runs the suite in `tests/test_<module>.py`, one file per
module. It needs no network, no Aptly and no Docker: every boundary
(`subprocess.run`, `urllib.request.urlopen`, `latest_release`, `http_download`,
`docker_dpkg_build`, the `aptly_*` wrappers) is replaced with `monkeypatch`. CI
runs exactly this (see [../operations.md](../operations.md)); a test that needs a
real boundary has crossed a line worth noticing.

| File | Covers |
|---|---|
| `test_cli.py` | The run loop helpers and the commands: option plumbing, publish vs switch, recovery, `--no-publish`, filters, keyring/index/doctor wiring. |
| `test_pipeline.py` | Version parsing, freshness, revisions and scoped overrides, asset choice, pruning, `build_fallback`. |
| `test_package.py` | Payload detection, binary discovery, every `extra_files` source, gzip, raw templates, repo builds. |
| `test_aptly.py` | Exact `aptly` argv for each wrapper, snapshot naming, API calls. |
| `test_http.py`, `test_github.py` | Retry, 401 fallback, atomic download, release lookup. |
| `test_projects.py`, `test_patterns.py` | Config validation and pattern expansion. |
| `test_doctor.py`, `test_keyring.py`, `test_repo_index.py`, `test_locking.py` | The side commands and the lock. |

## The Aptly container test

`test_aptly_integration.py` builds a real `.deb` with `dpkg-deb` and drives a real
Aptly in Docker through add, snapshot, publish, switch and conflict cases. It is
skipped unless `RUN_APTLY_INTEGRATION=1`, and skips itself if Docker is missing or
the images cannot be built or pulled.

```bash
RUN_APTLY_INTEGRATION=1 uv run pytest -q tests/test_aptly_integration.py
```

Overrides: `APTLY_TEST_IMAGE` (default `deb-party/aptly-test:bookworm`, built on
the fly), `DEB_BUILD_IMAGE` (default `debian:bookworm`). Run it when touching
`aptly.py` or the publish flow.

## Manual check of build mode

For a change to repackaging, a dry run against one project exercises the real
download and container build without touching Aptly:

```bash
uv run python -m apt_mirror --config projects.yaml mirror \
  --out /tmp/deb-party-mirror --arch amd64 --build-missing --aptly-mode none --only zellij
```

Scratch output lives outside the repository (`/tmp/deb-party-*`).

## Sources

- `tests/`
- `.github/workflows/ci.yml`
