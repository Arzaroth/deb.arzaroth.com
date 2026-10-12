# Stack

The technologies DEB Party is built on and the tools it drives. Update this when
`pyproject.toml`, `uv.lock` or `.python-version` changes.

Sources of truth: `pyproject.toml`, `uv.lock`, `.python-version`,
`.github/workflows/ci.yml`.

## Language and toolchain

- **Python 3.14** (`requires-python = ">=3.14"`, `.python-version` `3.14`).
  3.14 is a hard floor, not a preference: `extra_files` `raw` templates parse
  with t-strings (`string.templatelib`, `ast.TemplateStr`), which do not exist
  before it.
- **uv** manages the interpreter, the virtualenv and the lockfile; there is no
  `requirements.txt` and no task runner.
- **hatchling** builds the wheel (package `apt_mirror`, `templates/*.j2`
  included). Distribution name `deb-party`, console script `apt-mirror`
  (`apt_mirror.cli:main`); `python -m apt_mirror` is equivalent.

## Runtime dependencies (locked versions)

| Package | Locked | Used for |
|---|---|---|
| click | 8.3.0 | The CLI group and its four commands |
| attrs | 25.4.0 | Frozen `CliOptions` / `CliInvocation` |
| pydantic | 2.12.5 | `projects.yaml` validation |
| pyyaml | 6.0.3 | YAML loading |
| tenacity | 9.1.3 | HTTP retry |
| rich | 14.3.2 | Console progress lines |
| jinja2 | 3.1.6 | The landing page |

HTTP is stdlib `urllib`; there is no `requests`.

## Dev dependencies

ruff 0.14.1 (lint), pytest 8.4.2, ty 0.0.15 (type check), bump-my-version 1.2.6
(version bumps, `.bumpversion.toml`).

## External tools

| Tool | Where | Needed for |
|---|---|---|
| `aptly` (1.6.x) | host | `--aptly-mode cli`; `aptly api serve` for `api` |
| `docker` | host, daemon reachable by the running user | build mode, `repo_build`, `keyring` (`dpkg-deb` and builds run in `debian:bookworm`) |
| `gpg` / `gpgv` | host | Aptly signing, `keyring` dearmor, `doctor` |
| GitHub REST API | network | release lookup and downloads; `GITHUB_TOKEN` recommended |
