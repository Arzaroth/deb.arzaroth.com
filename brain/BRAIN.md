# BRAIN - DEB Party knowledge base

The map of the codebase, written so a developer or AI can understand DEB Party
**without reading the source**. Start here, follow the links, stop when you have
the answer. Every leaf doc cites the real source files if you need to go deeper.

> Product: **DEB Party** (repo dir `deb.arzaroth.com`, Python package
> `apt_mirror`, console script `apt-mirror`) - turns a curated list of GitHub
> projects into a signed APT repository at `deb.arzaroth.com`: it downloads each
> project's latest `.deb` or repackages its release binary into one, prunes old
> versions and publishes through Aptly. Stack snapshot in [stack.md](stack.md);
> the current version is `version` in `pyproject.toml`.

## How to use this

1. Know the topic? Jump straight to its file via the indexes below.
2. Have a question, not a topic? Scan **Find by question** first.
3. Need a term defined? See [glossary.md](glossary.md).
4. Want the "why" behind a design? See [decisions.md](decisions.md).
5. About to change something? The rules a change can break are in the repo's
   `AGENTS.md`.

The brain is a tree: this file -> three folder indexes
([architecture/index.md](architecture/index.md),
[features/index.md](features/index.md), [runbooks/index.md](runbooks/index.md))
-> leaf docs. Don't grep the whole tree; use the indexes.

## Top-level docs

| Doc | What's here |
|---|---|
| [stack.md](stack.md) | Python 3.14 and why, uv, locked dependencies, the external tools driven (aptly, docker, gpg). |
| [operations.md](operations.md) | Dev commands, the gate, CI on the GitHub mirror, releases, the production host. |
| [glossary.md](glossary.md) | Domain and technical terms, with the synonyms to avoid. |
| [decisions.md](decisions.md) | The non-obvious decisions and their rationale. |

## Architecture (the how) - [architecture/index.md](architecture/index.md)

| Doc | What's here |
|---|---|
| [overview.md](architecture/overview.md) | Data flow from `projects.yaml` to a published repo, module map. Read first. |
| [config.md](architecture/config.md) | `projects.yaml` schema, placeholders, the config keys that are parsed but unused. |
| [github.md](architecture/github.md) | Release lookup, token and 401 fallback, retry, atomic downloads. |
| [pipeline.md](architecture/pipeline.md) | Per-project freshness, asset choice, download, pruning, locking. |
| [packaging.md](architecture/packaging.md) | Repackaging into a `.deb` with `dpkg-deb` in Docker, repo builds. |
| [aptly.md](architecture/aptly.md) | `cli` / `api` / `none` modes, snapshots, publish vs switch, recovery, signing. |
| [testing.md](architecture/testing.md) | The monkeypatched suite, the opt-in Aptly container test. |

## Features (the what) - [features/index.md](features/index.md)

| Doc | What's here |
|---|---|
| [mirror-run.md](features/mirror-run.md) | The `mirror` command: options, output prefixes, multi-arch publishing. |
| [deb-mirroring.md](features/deb-mirroring.md) | `type: deb` projects and `build_fallback`. |
| [build-mode.md](features/build-mode.md) | `type: build` projects, adding one. |
| [extra-files.md](features/extra-files.md) | `extra_files` sources, symlinks, gzip, raw templates with includes. |
| [revisions.md](features/revisions.md) | Debian revisions, per-project and scoped overrides. |
| [repo-index-page.md](features/repo-index-page.md) | The `index` command and landing page template. |
| [keyring-package.md](features/keyring-package.md) | The `keyring` command and getting the package published. |
| [doctor.md](features/doctor.md) | The `doctor` checks, exit codes, notifications. |

## Runbooks (the procedures) - [runbooks/index.md](runbooks/index.md)

| Doc | What's here |
|---|---|
| [first-time-setup.md](runbooks/first-time-setup.md) | Host bring-up: Aptly, GPG and `systemd-creds`, units and timers, rootless Docker, landing page, keyring. |
| [aptly.md](runbooks/aptly.md) | Manual Aptly commands: repo, snapshot, publish, switch, reset, dual-arch migration. |
| [http-server.md](runbooks/http-server.md) | Caddy and Nginx site blocks, cache headers, Cloudflare rules. |

## Find by question

| If you're asking... | Go to |
|---|---|
| How do I add a project? | [features/deb-mirroring.md](features/deb-mirroring.md), [features/build-mode.md](features/build-mode.md) |
| Why was a project skipped / not updated? | [features/mirror-run.md](features/mirror-run.md), [architecture/pipeline.md](architecture/pipeline.md) |
| Upstream renamed its assets, what do I change? | [features/deb-mirroring.md](features/deb-mirroring.md) |
| How do I ship a packaging fix without a new upstream release? | [features/revisions.md](features/revisions.md) |
| How do I add completions, man pages or a copyright file? | [features/extra-files.md](features/extra-files.md) |
| Which config key sets the docker image, the timeouts, or the default `--versions`? | [architecture/config.md](architecture/config.md) |
| Why is a new snapshot published on every run? | [architecture/pipeline.md](architecture/pipeline.md) |
| What happens if publishing failed halfway? | [architecture/aptly.md](architecture/aptly.md) |
| Why is the `publish switch` argument order what it is? | [architecture/aptly.md](architecture/aptly.md) |
| How do I add arm64 to an amd64-only publication? | [runbooks/aptly.md](runbooks/aptly.md) |
| How is the signing passphrase supplied without a human? | [runbooks/first-time-setup.md](runbooks/first-time-setup.md) |
| The signing key is expiring, what now? | [features/doctor.md](features/doctor.md), [features/keyring-package.md](features/keyring-package.md) |
| Why do apt clients get hash mismatches? | [runbooks/http-server.md](runbooks/http-server.md) |
| What does CI run, and how do I cut a release? | [operations.md](operations.md) |

## Maintaining the brain

This brain is **load-bearing documentation**: it must stay true to the code. When
a change makes a brain doc wrong, fix the doc in the same branch. When you
discover the brain disagrees with reality, the code wins: correct the brain. The
enforceable version of this rule is in the repo's `AGENTS.md` ("The brain
(knowledge base)"), and the `brain` skill is the procedure. New feature -> new
`features/<name>.md` + a row in [features/index.md](features/index.md) + a row
here.
