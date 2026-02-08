# Repository Guidelines

## Project Structure & Module Organization
- `apt_mirror/` at repo root hosts the entire runtime package (CLI, pipeline, Aptly integration, repackaging); keep business logic inside it.
- `projects.yaml` is the primary curated project list; `.json` configs remain supported for backward compatibility. Keep `{arch}` placeholders intact in patterns. For build-mode projects, use `extra_files` to declare archive globs or repository files that should be copied into the package (docs, completions, manpages, etc.). Both `{arch}` and `{package}` placeholders are supported.
- The YAML configuration includes a `config` section with global settings: `maintainer_email`, `docker_image`, `http_timeout`, `subprocess_timeout`, and `default_versions`.
- Scratch output should live outside the repo (e.g., `/tmp/deb-party-*`).

## Build, Test, and Development Commands
- `uv run python -m apt_mirror --help` (or `uv run apt-mirror --help`) exercises the Click CLI; rerun after option edits.
- `uv run python -m apt_mirror --config projects.yaml mirror --out ./mirror --arch amd64 --arch arm64 --versions 5 --aptly-mode none` downloads into `./mirror` for multiple architectures (set `GITHUB_TOKEN` first).
- `uv run python -m apt_mirror --config projects.yaml mirror ... --aptly-mode cli --aptly-repo upstream --aptly-component main --aptly-architectures amd64 --aptly-architectures arm64` stages packages, creates a snapshot, and publishes/switches it.
- CLI mode names snapshots `<repo>-YYYYMMDD-HHMMSS-ffffff`; the first publish uses `aptly publish snapshot`, subsequent runs use `aptly publish switch`.
- `uv run python -m apt_mirror --config projects.yaml mirror ... --aptly-mode api --aptly-repo upstream --aptly-endpoint filesystem:srvdeb:.` hits the REST workflow; keep `aptly api serve` running.
- `uv run python -m compileall apt_mirror` is the quick syntax check before review.
- `uv run ruff check apt_mirror` keeps formatting/lint aligned.
- `uv run pytest -q` runs the current unit test suite.
- `uv run bump-my-version bump patch` (or `minor`/`major`) updates project versions using `.bumpversion.toml` (`pyproject.toml` and `apt_mirror/__init__.py`).
- For build-mode projects, dry-run with `uv run python -m apt_mirror --config projects.yaml mirror ... --build-missing --only zellij` to trigger the repackaging flow.
- Docker must be available when repackaging binaries, as we invoke `dpkg-deb` inside a container (configurable via `docker_image` in YAML config).

## Coding Style & Naming Conventions
- Mirror the legacy style: print diagnostics to stderr, keep Click entrypoints plain, favour simple helpers over decorators.
- Use Python 3.11+ stdlib features; manage deps via `pyproject.toml` + uv.
- Indent with 4 spaces, keep line length ≤ 100, and choose clarity over cleverness.
- Functions/variables stay `snake_case`, classes `CamelCase`, constants `UPPER_SNAKE`.

## Testing Guidelines
- Use `pytest` for tests in `tests/test_<feature>.py`; prefer small unit tests for CLI, pipeline, config loading, and Aptly helpers.
- For integration checks, run against a temp output directory with `--aptly-mode none` and share sanitized snippets showing downloads and pruning.
- Exercise new regex patterns via `Project` objects in tests or a quick REPL run.

## Commit & Pull Request Guidelines
- Keep commit subjects short/imperative (≤ 72 chars) and add body context when useful.
- Each PR should explain motivation, note `projects.yaml` (or legacy `.json`) edits, and list the validation command with output paths.
- Link related tickets and attach sanitized logs or screenshots when touching Aptly or build-mode flows.

## Security & Configuration Tips
- Never commit real tokens; load `GITHUB_TOKEN` from env or `.envrc` ignored by Git.
- Sanitize release artifact URLs in logs and prefer local home-directory paths during testing.
