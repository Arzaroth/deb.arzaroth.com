# Repository Guidelines

How DEB Party works lives in `brain/` (start at `brain/BRAIN.md`); this file
holds the rules a change can break. **The brain is load-bearing (hard rule):** a
change that makes a brain doc wrong fixes that doc in the same branch, and an
inconsistency you spot gets fixed with the code as the source of truth. See
"The brain (knowledge base)" below.

## Project Structure & Module Organization
- `apt_mirror/` at repo root hosts the entire runtime package (CLI, pipeline, Aptly integration, repackaging); keep business logic inside it.
- `projects.yaml` is the primary curated project list; `.json` configs remain supported for backward compatibility. Keep `{arch}` placeholders intact in patterns. The schema is in `brain/architecture/config.md`.
- Scratch output should live outside the repo (e.g., `/tmp/deb-party-*`).

## Build, Test, and Development Commands
- The gate is what `.github/workflows/ci.yml` runs: `uv run pytest -q`, `uv run ruff check .`, `uv run ty check apt_mirror`. All three green before a branch lands.
- `uv run python -m apt_mirror --help` (or `uv run apt-mirror --help`) exercises the Click CLI; rerun after option edits.
- Dry run against a scratch dir, no Aptly (set `GITHUB_TOKEN` first): `uv run python -m apt_mirror --config projects.yaml mirror --out /tmp/deb-party-mirror --arch amd64 --arch arm64 --versions 5 --aptly-mode none`. Add `--build-missing --only <project>` to exercise build mode, which needs Docker (`dpkg-deb` runs inside a container).
- Other invocations, the Aptly modes and releases: `brain/operations.md`, `brain/features/mirror-run.md`, and the `release` skill.

## Coding Style & Naming Conventions
- Mirror the legacy style: print diagnostics to stderr, keep Click entrypoints plain, favour simple helpers over decorators.
- Use Python 3.14 stdlib features (`requires-python = ">=3.14"`, `string.templatelib` is used); manage deps via `pyproject.toml` + uv.
- Indent with 4 spaces, keep line length ≤ 100, and choose clarity over cleverness.
- Functions/variables stay `snake_case`, classes `CamelCase`, constants `UPPER_SNAKE`.

## Testing Guidelines
- Use `pytest` for tests in `tests/test_<feature>.py`; prefer small unit tests for CLI, pipeline, config loading, and Aptly helpers.
- Tests never reach the network, Docker or aptly: CI has none of them, so monkeypatch the boundary.
- For integration checks, run the dry run above and share sanitized snippets showing downloads and pruning.
- Exercise new regex patterns via `Project` objects in tests or a quick REPL run.

## Commit & Pull Request Guidelines
- Keep commit subjects short/imperative (≤ 72 chars) and add body context when useful.
- Each change should explain motivation, note `projects.yaml` (or legacy `.json`) edits, and list the validation command with output paths.
- Attach sanitized logs when touching Aptly or build-mode flows.

## Security & Configuration Tips
- Never commit real tokens; load `GITHUB_TOKEN` from env or `.envrc` ignored by Git.
- Sanitize release artifact URLs in logs and prefer local home-directory paths during testing.

## The brain (knowledge base)

`brain/` is the committed knowledge base describing how DEB Party works:
architecture, features, runbooks, decisions, glossary. It exists so a developer
or AI can understand the project **without reading the source**.
`brain/BRAIN.md` is the entry index - it links to the `architecture/`,
`features/` and `runbooks/` sub-indexes, which link to leaf docs. Read it before
hunting for where something lives, and navigate via the indexes rather than
grepping the whole tree. The `brain` skill is the procedure.

- It is load-bearing: keep it TRUE to the code. When a change makes a brain doc
  wrong, fix the doc in the same branch, as its own docs layer on top of the
  behaviour commit.
- The code is the source of truth. If the brain disagrees with reality, reality
  wins: correct the brain.
- New feature -> add `brain/features/<name>.md`, plus a row in
  `brain/features/index.md` and the features table in `brain/BRAIN.md`. New
  cross-cutting subsystem -> add or update a `brain/architecture/*.md` and its
  index rows. A changed host procedure -> the matching `brain/runbooks/*.md`.
- Capture the WHY in `brain/decisions.md` (a decision with real alternatives gets
  the next `NNNN` number) and new or renamed terms in `brain/glossary.md`, with
  an `Avoid:` list, as they happen.
- A new rule a future change could break goes in this file; the brain doc links
  to it rather than repeating it.
- Don't restate code: cite source paths, end every leaf with `## Sources`, and
  cross-link sibling docs with relative markdown links. Dense, skimmable,
  present tense, no em-dashes.
