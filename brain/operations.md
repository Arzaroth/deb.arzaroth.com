# Operations

How DEB Party is developed, checked, released and run in production. uv is the
whole interface; there are no scripts or task runner.

## Development

```bash
uv sync                                          # materialise .venv from uv.lock
uv run python -m apt_mirror --help               # or: uv run apt-mirror --help
uv run python -m apt_mirror --config projects.yaml mirror \
  --out /tmp/deb-party-mirror --arch amd64 --arch arm64 --versions 5 --aptly-mode none
uv run python -m compileall apt_mirror           # quick syntax check
```

Set `GITHUB_TOKEN` before any real run (from the environment or an ignored
`.envrc`, never committed). Keep scratch output outside the repo
(`/tmp/deb-party-*`); `mirror/` is gitignored for the same reason. Build-mode
work needs Docker; one project at a time with `--only <name> --build-missing`.

## The gate

Exactly what `.github/workflows/ci.yml` runs:

```bash
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run ty check apt_mirror
```

`--locked` fails when `uv.lock` is out of step with `pyproject.toml`, so a version
bump or dependency change commits the refreshed lock with it. Optional, when the
publish flow changed:
`RUN_APTLY_INTEGRATION=1 uv run pytest -q tests/test_aptly_integration.py`
([architecture/testing.md](architecture/testing.md)).

## CI

The canonical remote is Forgejo (`box.arzaroth.com/Arzaroth/deb.arzaroth.com`),
push-mirrored to GitHub (`Arzaroth/deb.arzaroth.com`), where Actions run the gate
on every push and pull request and every Monday 06:00 UTC. The weekly run exists
because the dependency ranges float and the repository is quiet for months:
it reports a broken build before someone needs to add a project. Check with
`gh run list -R Arzaroth/deb.arzaroth.com`.

## Releases

Tags are `vX.Y.Z`; the version lives in `pyproject.toml` and
`apt_mirror/__init__.py`, both rewritten by bump-my-version
(`.bumpversion.toml`). Pre-1.0: minor for a feature, patch for a fix. The
`release` skill is the procedure. There is no package registry and no release
workflow: production runs from a checkout (`/opt/deb-party`), so a release is a
tag plus `git pull && uv sync` on the host.

## Production

One Debian host runs everything as the `aptly` system user:

- `deb-party-mirror@amd64.timer` / `@arm64.timer` (03:10 and 03:30) start a
  oneshot that warms `gpg-agent` with the passphrase from `systemd-creds`, checks
  `docker info`, then runs `mirror --build-missing --aptly-mode cli
  --aptly-endpoint filesystem:local:.` for that arch, declaring both arches.
- `deb-party-doctor.timer` (05:00) runs `doctor`, with an `OnFailure=` mail
  alert.
- Aptly publishes to `/srv/www/arzaroth.com/deb/htdocs`, served by Caddy or
  Nginx with no-cache on `/dists/` and immutable caching on `/pool/`.
- Builds use rootless Docker for the `aptly` user, and `TMPDIR` under the
  service's writable tree.

Setup, commands and unit files: [runbooks/index.md](runbooks/index.md).

## Sources

- `.github/workflows/ci.yml`
- `pyproject.toml`, `.bumpversion.toml`, `uv.lock`
- [runbooks/first-time-setup.md](runbooks/first-time-setup.md) (the unit files)
