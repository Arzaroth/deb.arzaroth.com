# The mirror run

`apt-mirror --config projects.yaml mirror --out <pool> [options]` is the one
command production runs. Each project is processed per architecture, then new
packages go to Aptly (see [../architecture/aptly.md](../architecture/aptly.md)).

| Option | Default | Effect |
|---|---|---|
| `--out` | required | The pool directory; created if missing, holds the lock file. |
| `--arch` | `amd64` | Repeatable. Architectures to fetch, processed one after the other. |
| `--versions` | `config.default_versions` (5) | Files kept per project and arch after pruning. |
| `--include-prereleases` | off | Newest release of any kind instead of `releases/latest`. |
| `--build-missing` | off | Allows repackaging (`type: build`, `build_fallback`). |
| `--only` / `--skip` | none | Repeatable project-name filters. An unknown `--only` name is an error; an unknown `--skip` name is ignored. Nothing left after filtering is an error. |
| `--aptly-mode` | `cli` | `cli`, `api` or `none`. |
| `--aptly-repo` | `upstream` | Local repo name. |
| `--aptly-distribution` | `all` | Publication distribution. |
| `--aptly-endpoint` | `filesystem:srvdeb:.` | Publish endpoint; production uses `filesystem:local:.`. |
| `--aptly-component` | `main` | Publication component. |
| `--aptly-architectures` | the `--arch` values | Repeatable. Architectures the publication declares. |
| `--aptly-gpg-key` | none | Signing key for `cli` mode. |
| `--aptly-api-url` | `http://127.0.0.1:8080` | `api` mode only. |
| `--no-publish` | off | Skip publishing. In `cli` mode nothing is added to the repo either; in `api` mode packages are still uploaded and imported. |

## Reading the output

Per project and arch, a `→ <name> [<arch>]` line, then stderr lines:

| Prefix | Meaning |
|---|---|
| `+ downloading` / `+ built` | New package in the pool. |
| `= up-to-date`, `= already present` | Nothing fetched (`already present` still counts as new, see [../architecture/pipeline.md](../architecture/pipeline.md)). |
| `= ... --build-missing not set` | A build project is stale but builds are off. |
| `* repackaging release @<tag>` | Build started. |
| `- pruned` | Old file deleted. |
| `!` | Problem with this project; the run continues. |
| `✗` | Exception for the project or a failed Aptly API step. |
| `Error:` | Click error, including a failed Aptly CLI import, snapshot, publication or recovery. |

The run can end with `✓ Done.` even when individual projects fail. Scan for
`!` and `✗`. An Aptly CLI failure stops the run before `✓ Done.` and exits
nonzero so systemd reports a failed service.

## Multi-arch publishing

A publication declares its architectures once. Running amd64 and arm64 in
separate invocations (the per-arch systemd timers) must pass both to
`--aptly-architectures` every time, or the declared architecture list follows
whichever run published last. A publication first created amd64-only has to be
dropped and recreated once to add arm64
([../runbooks/aptly.md](../runbooks/aptly.md)).

## Sources

- `apt_mirror/cli.py` (`mirror`, `_execute_cli`, `_process_projects`, `_publish_new_debs`)
- `apt_mirror/projects.py` (`select_projects`)
