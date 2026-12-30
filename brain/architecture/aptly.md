# Aptly integration

`mirror --aptly-mode` picks how new packages reach the published repository.
Defaults: repo `upstream`, distribution `all`, component `main`, endpoint
`filesystem:srvdeb:.`, API `http://127.0.0.1:8080`. `cli` and `api` refuse an
empty `--aptly-repo`.

## `cli` (default, production)

After every architecture has been processed (`cli._finalize_cli_publish`):

1. `aptly repo add <repo> <new debs...>` in one batch (duplicates removed).
2. `aptly snapshot create <repo>-YYYYMMDD-HHMMSS-ffffff from repo <repo>`
   (`make_snapshot_name`, UTC, microseconds so two runs never collide and the
   names sort chronologically).
3. `aptly publish list -raw`: is `<endpoint> <distribution>` already published?
   - no -> `aptly publish snapshot -component= -distribution= -architectures=
     [-gpg-key=] <snapshot> <endpoint>`
   - yes -> `aptly publish switch -component= -architectures= [-gpg-key=]
     <distribution> <endpoint> <snapshot>`. The distribution is positional for
     `publish switch` (Aptly 1.6), never `-distribution`; getting this order wrong
     was fixed twice in history.

`-architectures` is `--aptly-architectures` when given, else the canonical forms
of `--arch`. An Aptly command failure stops the run with a nonzero exit status.
`repo add` can import valid packages while rejecting a missing file. Those
imports remain in the repo without a new snapshot. After correcting the cause,
check the repo contents and [create and switch snapshots](../runbooks/aptly.md)
if no further imports are due.

**Stale-publish recovery.** When a run has no new packages,
`_recover_cli_publish` compares the newest `<repo>-*` snapshot
(`aptly snapshot list -raw`, lexical max) with the snapshot the publication
serves (parsed from `aptly publish list`). If they differ, a previous run created
a snapshot but failed to publish it, and the publication is switched to the
newest one. Recovery passes only the explicit `--aptly-architectures`. It cannot
recover imports that have no snapshot. Inspection or switch failures also exit
nonzero.

`--no-publish` skips step 1 to 3 and the recovery entirely in this mode: nothing
is added to the repo either, despite the option's help text.

## `api`

Each new `.deb` is uploaded right after it is produced: `POST
/api/files/<repo>` (multipart) then `POST /api/repos/<repo>/file/<repo>` (import;
the upload directory is named after the repo). At the end of the run, if anything
was new and `--no-publish` is not set, `PUT /api/publish/<endpoint>/<distribution>`
updates the publication; on 404 it is created with `POST /api/publish/<endpoint>`
from the local repo. No snapshots, no signing options in this mode. Requires a
running `aptly api serve`.

## `none`

Pool only. Downloads, builds and prunes happen; Aptly is never called. The mode
for dry runs and local checks.

## Signing

`--aptly-gpg-key` is passed as `-gpg-key=` to `publish snapshot` and `publish
switch`. Aptly itself drives `gpg`, so the key's passphrase must already be in
`gpg-agent` (the production unit warms it with a loopback signature first:
[../runbooks/first-time-setup.md](../runbooks/first-time-setup.md)).

## Sources

- `apt_mirror/aptly.py`
- `apt_mirror/cli.py` (`_finalize_cli_publish`, `_publish_new_debs`, `_recover_cli_publish`, `_process_projects`)
- `apt_mirror/constants.py` (`DEFAULT_APTLY_*`)
- `tests/test_aptly.py`, `tests/test_aptly_integration.py`, `tests/test_cli.py`
