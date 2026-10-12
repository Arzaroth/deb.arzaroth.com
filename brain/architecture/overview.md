# Overview

DEB Party is one Python package, `apt_mirror/`, behind one Click CLI. A run reads
`projects.yaml`, asks GitHub for each project's latest release, puts one `.deb`
per project and architecture into a flat output pool (downloaded as is, or
repackaged from an upstream archive), prunes old versions, then hands whatever is
new to Aptly. There is no daemon, database or state beyond the files in the pool:
the pool *is* the state.

## Data flow

```
projects.yaml --load_config_and_projects--> Config + [Project]
   |  select_projects (--only / --skip)
   v
for arch in --arch:                      (cli._run_arches)
  for project:                           (cli._process_projects)
    latest_release(repo) -> GitHub API
    discover_local_versions(pool)        <- the pool is the state
    have_latest?  yes -> prune, skip
    type=deb   -> choose_asset -> http_download  -> <name>_<ver>_<arch>.deb
    type=build -> build_deb_from_release -> docker dpkg-deb -> <name>_<ver>-<rev>_<arch>.deb
    prune_local_debs(keep=--versions)
    (api mode: upload + import this deb now)
new debs -> cli._publish_new_debs
   cli  mode: repo add (batch) -> snapshot -> publish snapshot | publish switch
   api  mode: PUT/POST publish
   none mode: nothing
```

## Modules

| Module | Role |
|---|---|
| `cli.py` | Click group (`mirror`, `index`, `keyring`, `doctor`), option plumbing (`CliInvocation` -> `CliOptions`), the run loop, Aptly CLI finalisation and stale-publish recovery, lock and signal handling. |
| `projects.py` | Pydantic models (`Config`, `Project`, `ExtraFile`), YAML/JSON loading, `select_projects`. See [config.md](config.md). |
| `pipeline.py` | Per-project decision: version parsing, freshness, asset choice, download, Debian revision, pruning. See [pipeline.md](pipeline.md). |
| `package.py` | Repackaging an upstream archive or binary into a `.deb`, `extra_files`, `dpkg-deb` in Docker. See [packaging.md](packaging.md). |
| `aptly.py` | Thin wrappers over the `aptly` binary and the Aptly REST API. See [aptly.md](aptly.md). |
| `github.py`, `net_http.py`, `retry.py`, `gh_types.py` | GitHub release lookup, urllib JSON/download with retry and the 401 fallback. See [github.md](github.md). |
| `arch.py`, `patterns.py`, `constants.py` | Architecture aliases, `{arch}` pattern compilation, shared regexes and defaults. |
| `locking.py` | `flock` on `<out>/.apt-mirror.lock`. |
| `keyring.py`, `repo_index.py`, `templates/index.html.j2` | The `keyring` and `index` commands. |
| `doctor.py` | The `doctor` health checks. |

## Rules the layout depends on

- Business logic stays inside `apt_mirror/`; the CLI module only wires options
  to it.
- Diagnostics go to stderr with a one-character prefix (`+` downloaded/built,
  `=` skipped, `-` pruned, `!` problem, `*` repackaging); the CLI's own progress
  lines go through `rich`.
- One project failing never stops the run: `_process_projects` catches every
  exception per project and moves on.
- Every subprocess (`aptly`, `docker`, `gpg`) and HTTP call has a timeout
  (`SUBPROCESS_TIMEOUT`, `HTTP_TIMEOUT` in `constants.py`).

## Sources

- `apt_mirror/cli.py`
- `apt_mirror/pipeline.py`
- `apt_mirror/constants.py`
