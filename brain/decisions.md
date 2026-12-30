# Decisions

The non-obvious design decisions and the "why" behind them: what the code shows
but cannot explain. Grouped by area; each entry links the doc that implements it.
A decision with real alternatives gets the next `### NNNN` number; smaller ones
are bullets.

## State and freshness

### 0001 The pool directory is the only state

**Decision.** What has been mirrored is whatever `<name>_<version>_<arch>.deb`
files sit in `--out`. Freshness, pruning and revision decisions all re-derive from
file names on every run.

**Why.** A run is a short oneshot from a timer. With no manifest there is nothing
to corrupt, migrate or reconcile: deleting a file forces a refetch, and a crashed
run leaves at most a `.part` file that is discarded.

**Rejected.**
- *A manifest or SQLite file*: one more thing to drift from the pool and from
  Aptly, for no information the file names lack.
- *Asking Aptly what it holds*: ties every run, `none` mode included, to a live
  Aptly, and Aptly's view is per repo, not per arch and project.

**Consequences.** Each project shares its version history with its `-musl`
variant. The package, version and arch must be parseable by `VER_RX`. See
[architecture/pipeline.md](architecture/pipeline.md).

### 0002 Exact-version freshness for built packages

**Decision.** A downloaded `.deb` is current when its upstream version matches the
tag; a built package only when `<tag>-<revision>` matches exactly. Revisions can
be overridden per project, scoped to one upstream version with
`build_debian_revision_for`.

**Why.** A repackaging fix (a missing completion, a wrong path) must reach clients
without waiting for upstream, which needs a version APT sees as newer. The unscoped
override applies to every later release too; the scoped form resets by itself.
An earlier unscoped override that applied only once the pool held the current
version built each new release twice (`-1`, then `-N` on the next run).

**Rejected.** *Rebuild on demand by deleting files*: invisible to APT clients that
already installed the same version.

See [features/revisions.md](features/revisions.md).

## Packaging

### 0003 `dpkg-deb` inside a `debian:bookworm` container

**Decision.** Built packages are staged as a plain tree on the host and archived
by `dpkg-deb --build` in a throwaway container; `repo_build` commands run in the
same image.

**Why.** Development happens on non-Debian hosts, and the production host should
not need per-language toolchains. Repackaging upstream's own binaries keeps builds
seconds long and identical across hosts.

**Rejected.**
- *Building from source*: a Rust, Go and Node toolchain per project, long builds,
  divergence from upstream's binaries.
- *fpm / nfpm*: another tool to install and pin for what `dpkg-deb` already does.
- *Host `dpkg-deb`*: absent on the development machines.

**Consequences.** Docker must be reachable by the service user (rootless for
`aptly` in production) and the temp dir must be bind-mountable. See
[architecture/packaging.md](architecture/packaging.md).

## Publishing

### 0004 Timestamped snapshots, publish once, then switch

**Decision.** In `cli` mode every run with new packages snapshots the whole repo
as `<repo>-YYYYMMDD-HHMMSS-ffffff` and switches the publication to it; the first
run publishes the snapshot.

**Why.** A switch replaces the published metadata in one step, so clients never
see a half-updated repository, and any earlier snapshot is a rollback target.
Sortable names let a later run detect a snapshot that was never published and
switch to it (stale-publish recovery).

**Rejected.** *Publishing the local repo and `publish update`* (what `api` mode
does): no history and no rollback. It stays only as the lighter REST path.

See [architecture/aptly.md](architecture/aptly.md).

### 0005 Fail the mirror when the Aptly CLI fails

**Decision.** A failed Aptly CLI batch, including publication recovery, exits
nonzero. Individual upstream failures remain isolated to the project.

**Why.** Aptly can import some packages before returning an error. Logging that
error and exiting successfully hid a stalled publication from systemd. The
previous signed index still passed signature verification. See
[architecture/aptly.md](architecture/aptly.md).

## Smaller decisions

- **musl first.** Patterns list musl assets first and `prefer_key` breaks ties
  towards musl: built packages declare no `Depends`, and a static binary has no
  libc to mismatch.
- **One failing project never fails the run.** Each project is wrapped in its own
  `try`; a broken upstream must not block every other package's update.
- **An expired `GITHUB_TOKEN` degrades instead of failing.** A 401 retries
  unauthenticated, so the run continues against the anonymous rate limit (60
  requests/hour) instead of every project failing.
- **Config is strict.** `extra="forbid"` on every model, so a typo in
  `projects.yaml` fails loudly instead of silently dropping a pattern.
- **Python 3.14.** `raw` extra files are t-string templates
  (`string.templatelib`), which is what sets the floor.
- **Signing stays non-interactive.** The passphrase lives encrypted in
  `systemd-creds`; the unit warms `gpg-agent` with a loopback signature before
  Aptly runs, so the key keeps a passphrase and no human is needed.
- **Per-arch timers, both arches declared.** amd64 and arm64 run as separate
  instances so one slow arch does not hold the other, and each declares both
  arches so the publication does not flip between them.
