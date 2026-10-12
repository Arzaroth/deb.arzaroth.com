# Configuration

`projects.yaml` (or a legacy `.json` with the same shape) is the only
configuration. `load_config_and_projects` picks the parser from the file suffix
(`.yaml`/`.yml` -> PyYAML `safe_load`, anything else -> JSON) and validates the
whole document with Pydantic. Every model is `extra="forbid"` and frozen: an
unknown or misspelt key fails the load with the Pydantic error, it is never
silently ignored.

The `--config` option belongs to the group, so it comes **before** the
subcommand: `apt-mirror --config projects.yaml mirror ...`. Default:
`projects.yaml` in the working directory.

## `config:` (global, model `Config`)

| Key | Default | Used by |
|---|---|---|
| `maintainer_email` | `deb-party <deb@arzaroth.com>` | `Maintainer:` of built and keyring packages, `changelog.Debian` |
| `build_debian_revision` | `1` | Debian revision of every built package ([../features/revisions.md](../features/revisions.md)) |
| `keyring_package` | `arzaroth-archive-keyring` | `keyring`, `index`, `doctor` (expected keyring path) |
| `keyring_version` | `1.0.0` | `keyring`, `index` |
| `docker_image` | `debian:bookworm` | Image `dpkg-deb` runs in (`constants.DOCKER_IMAGE`) |
| `http_timeout` | `60.0` | Every GitHub and Aptly API request (`constants.HTTP_TIMEOUT`) |
| `subprocess_timeout` | `300` | Every `aptly`, `docker` and `gpg` call (`constants.SUBPROCESS_TIMEOUT`) |
| `default_versions` | `5` | `mirror --versions` when the flag is not given |

The three runtime values live in `constants.py` as defaults; `cli._load_config`
overwrites them from the loaded `Config` before `mirror`, `keyring` or `doctor`
does any work, which is why the modules read them as `constants.X` at call time
rather than importing the names. `index` does not apply them, since it makes no
HTTP or subprocess call.

## `projects:` (list, model `Project`)

| Key | Meaning |
|---|---|
| `name` | Package name, file name prefix, `--only`/`--skip` handle, `/usr/bin/<name>` for builds. |
| `repo` | `owner/name` on GitHub. |
| `type` | `deb` (download an upstream `.deb`, default) or `build` (repackage). |
| `patterns` | Ordered regexes over asset names, most preferred first; `{arch}` is expanded. Required for `deb`. |
| `build_fallback` | `deb` only: repackage when no `.deb` matches this arch. |
| `build_patterns` | Patterns used by the fallback build instead of `patterns`. |
| `build_debian_revision` | Per-project revision override. |
| `build_debian_revision_for` | Scope the override to one upstream version (leading `v` ignored). |
| `extra_files` | Files added to a built package ([../features/extra-files.md](../features/extra-files.md)). |

`projects.yaml` keeps prebuilt `.deb` projects first, then build projects, each
group sorted by name.

## Placeholders

- `{arch}` in `patterns` and `build_patterns` is expanded by
  `patterns.compile_patterns` to every alias of the requested arch (see
  [pipeline.md](pipeline.md)). Patterns go through `str.format`, so any other
  `{...}` fails (a named one with `Pattern '...' missing placeholder`) and a
  regex quantifier or literal brace is written `{{`/`}}`.
- `{package}` and `{arch}` in `extra_files` `path` and `dest` are expanded by
  `package._expanded_values`; `{package}` is the final package name (with
  `-musl` when applicable).

## Sources

- `apt_mirror/projects.py` (`Config`, `Project`, `ExtraFile`, `load_config_and_projects`, `select_projects`)
- `apt_mirror/cli.py` (`_load_config`), `apt_mirror/constants.py`
- `apt_mirror/patterns.py`
- `projects.yaml`
- `tests/test_projects.py`
