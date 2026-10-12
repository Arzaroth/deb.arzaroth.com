# Glossary

Definitions for the terms used across the brain and the code, grouped by area.
Each term is the one to use in code, docs and commits; the **Avoid** list names
the synonyms that blur it.

## Projects and packages

- **Project** - one entry under `projects:` in `projects.yaml`: a name, a GitHub
  repo and how to get a `.deb` out of its releases. See
  [architecture/config.md](architecture/config.md). Avoid: package (that is the
  output), app, tool.
- **Deb project** - `type: deb`: upstream publishes a `.deb` that is downloaded as
  is. See [features/deb-mirroring.md](features/deb-mirroring.md). Avoid: prebuilt
  project, binary project.
- **Build project** - `type: build`: upstream publishes an archive or binary that
  is repackaged. See [features/build-mode.md](features/build-mode.md). Avoid:
  source build (nothing is compiled from source).
- **Build fallback** - `build_fallback: true` on a deb project: repackage with
  `build_patterns` when no `.deb` exists for an arch. Avoid: fallback build mode.
- **Repackaging** - turning an upstream asset into a `.deb` with `dpkg-deb` in
  Docker. Avoid: compiling, building from source.
- **Pattern** - a regex over release asset names, with `{arch}` expanded to every
  alias of the requested arch. Ordered by preference. Avoid: glob, filter.
- **Extra file** - an `extra_files` entry adding a completion, man page, doc or
  generated text to a built package. See
  [features/extra-files.md](features/extra-files.md). Avoid: asset, resource.
- **Debian revision** - the `-N` suffix on a built package's version. See
  [features/revisions.md](features/revisions.md). Avoid: build number, release
  number, epoch (an epoch is `N:` and is never used).
- **Scoped override** - a per-project `build_debian_revision` limited to one
  upstream version by `build_debian_revision_for`.

## Running and publishing

- **Pool** - the `--out` directory of `<name>_<version>_<arch>.deb` files that a
  mirror run maintains; the only state. Not Aptly's `pool/`. Avoid: cache,
  mirror directory, staging.
- **Canonical arch** - the Debian name of an architecture (`amd64`, `arm64`),
  mapped from `x86_64`, `aarch64`, `armv8`. Avoid: platform, target.
- **Arch alias** - any of the names one canonical arch goes by in asset names.
- **Aptly mode** - `cli`, `api` or `none`: how a run hands packages to Aptly. See
  [architecture/aptly.md](architecture/aptly.md).
- **Repo** - the Aptly local repository (`upstream`) packages are added to.
  Avoid: archive, pool.
- **Snapshot** - an immutable Aptly copy of the repo, named
  `<repo>-YYYYMMDD-HHMMSS-ffffff`.
- **Publication** - what Aptly serves at an endpoint and distribution, signed,
  pointing at one snapshot. Avoid: release (that is GitHub's), deployment.
- **Switch** - repointing an existing publication at a newer snapshot
  (`aptly publish switch`). Avoid: update (`publish update` is the `api` mode
  operation).
- **Stale-publish recovery** - a run with nothing new switching the publication
  to a newer snapshot an earlier run created but failed to publish.
- **Endpoint** - an Aptly publish target, `filesystem:<name>:<prefix>`; production
  uses `filesystem:local:.`.
- **Keyring package** - `arzaroth-archive-keyring`, the `.deb` that installs the
  signing key to `/usr/share/keyrings/`. See
  [features/keyring-package.md](features/keyring-package.md).
- **Landing page** - the `index.html` at the site root, rendered by `index`. See
  [features/repo-index-page.md](features/repo-index-page.md). Avoid: index (the
  Aptly/APT index files are something else).
