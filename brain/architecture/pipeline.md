# Pipeline

`pipeline.process_project` decides, for one project and one architecture, whether
there is anything to fetch or build, does it, and prunes. It returns the path of a
`.deb` to hand to Aptly, or `None`.

## The pool is the state

The output directory (`--out`) is flat: `<package>_<version>_<arch>.deb`. Nothing
else records what was mirrored. `discover_local_versions` parses each `*.deb`
with `constants.VER_RX`. The package field must match the project name or its
`-musl` variant exactly, ignoring case. The final architecture field must match
the canonical arch. This gives `restic` and `resticprofile` separate freshness
checks and retention limits. The underscore before the version takes precedence
so digits in package names stay in the name.

Versions sort newest first by `parse_version_tuple` (alphanumeric tokens, digits
as ints, `rc1` split into `("rc", 1)`).

## Freshness (`ProjectContext.have_latest`)

- **Downloaded `.deb`** (`type: deb` without `build_fallback`): up to date when a
  local file's version, minus any Debian revision, equals the tag.
- **Built package** (`type: build`, and `type: deb` with `build_fallback` when no
  upstream `.deb` matches the arch): up to date only on an **exact** match with
  the expected build version `<tag>-<revision>`, so bumping a revision rebuilds
  ([../features/revisions.md](../features/revisions.md)). A `build_fallback`
  project whose upstream `.deb` does match is judged as a downloaded `.deb`,
  since that is the file it ships (`builds_package` in `process_project`).

Up to date -> `= up-to-date`, prune, return `None`.

## Asset choice (`choose_asset`)

Patterns are tried in order; within the first pattern that matches anything, the
asset whose name contains `musl` wins (`arch.prefer_key`), then the
alphabetically first. If no pattern matches, any `.deb` asset whose name contains
an alias of the arch is taken. `{arch}` expands to every alias of the requested
arch (`arch.arch_variants`: `amd64` -> `amd64`, `x86_64`; `arm64` -> `arm64`,
`aarch64`, `armv8`), so one pattern covers both naming schemes.

## Downloading (`type: deb`)

The file is saved as `<name>[-musl]_<tag>_<canonical arch>.deb` (the `-musl`
suffix when the asset name contains `musl`). If that file already exists it is
reported `= already present` and **returned as new**, so it is added to Aptly
again in that run.

With `build_fallback: true` and no matching `.deb` for the arch, the project goes
down the build path with `build_patterns`.

## Pruning

`prune_local_debs` keeps the newest `--versions` files per project and arch and
deletes the rest, after every project whether or not something was fetched (and
even when no release is found). Aptly keeps its own copies; pruning only bounds
the staging pool.

## Locking

`cli._execute_cli` takes a non-blocking exclusive `flock` on
`<out>/.apt-mirror.lock` (`locking.acquire_lock`); a second run exits 1 with
`Another instance appears to be running`. SIGINT/SIGTERM handlers release and
delete the lock before exiting.

## Sources

- `apt_mirror/pipeline.py` (`process_project`, `ProjectContext`, `choose_asset`, `discover_local_versions`, `prune_local_debs`)
- `apt_mirror/arch.py`, `apt_mirror/patterns.py`, `apt_mirror/constants.py` (`VER_RX`, `ARCH_CANON`)
- `apt_mirror/locking.py`, `apt_mirror/cli.py` (`_execute_cli`, `_signal_handler`)
- `tests/test_pipeline.py`, `tests/test_patterns.py`, `tests/test_locking.py`
