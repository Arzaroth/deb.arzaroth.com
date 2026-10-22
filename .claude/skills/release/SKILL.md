---
name: release
description: Cut a DEB Party release, the whole shebang - docs sweep (README, AGENTS.md, the brain/ audit), version bump with bump-my-version and the uv.lock refresh in one [master] chore(release) commit, the gate, an annotated vX.Y.Z tag, push, then watch CI on the GitHub mirror. Use when the user says "cut a release", "release 0.5.0", "ship a version", or "the whole release shebang" in this repository.
---

# Cutting a DEB Party release

There is no release workflow and no changelog file: a release is a version bump,
a tag and a push. The value of this skill is the docs sweep, and keeping the
lockfile in the tagged commit (the old flow left it to a follow-up "Sync
lockfile" commit, so nearly every tag up to `v0.4.5` points at a stale `uv.lock`).

## 1. Pre-flight

- **Never commit in, or release from, the main checkout** - the user works in
  it live, usually on master. Release from a throwaway worktree cut from
  `origin/master` (Forgejo, push-mirrored to GitHub `Arzaroth/deb.arzaroth.com`)
  and push its tip to master. Paths are absolute, since `wt switch` cannot move
  the agent's shell:

  ```bash
  MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
  git -C "$MAIN" fetch origin
  wt switch --create release/vx.y.z --base origin/master
  cd "$MAIN.worktrees/release/vx.y.z" && git branch --show-current
  ```

  Every later command runs from there. Every branch meant for this release is
  already on `origin/master`.
- Previous version: `git describe --tags --abbrev=0` (tags are `vX.Y.Z`).
- Next version: minor for a new feature, flag, config key or subcommand, patch
  for fix-only. The project is pre-1.0; nothing is a major.

## 2. Docs sweep (against `git log v<last>..HEAD`)

- **`README.md`**: new flags, subcommands, config keys, prerequisites.
- **`AGENTS.md`**: commands and rules still match `apt_mirror/cli.py` and
  `.github/workflows/ci.yml`.
- **`brain/`**: run the `brain` skill's audit scoped to what the release
  touched (`git diff --stat v<last>..HEAD -- apt_mirror projects.yaml`).
- Commit anything here as its own layer, `[master] docs(release): ...`, before
  the bump.

## 3. Bump

The version lives in `pyproject.toml`, `apt_mirror/__init__.py` (both driven
by `.bumpversion.toml`) and the `deb-party` entry of `uv.lock`. Let
bump-my-version edit, but not commit or tag, so the lockfile joins the same
commit:

```bash
uv run bump-my-version bump <patch|minor> --no-commit --no-tag
uv lock
git diff --stat          # exactly .bumpversion.toml, pyproject.toml, apt_mirror/__init__.py, uv.lock
```

`uv lock` must touch only the `deb-party` version line; if it moves any
dependency, stop and ask, a dependency refresh is its own change.

## 4. Gate (all green before the commit)

```bash
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run ty check apt_mirror
uv run python -c 'import apt_mirror; print(apt_mirror.__version__)'
```

The last line must print the new version.

## 5. Commit, tag, push

```bash
git commit -am "[master] chore(release): x.y.z" -m "<body>"
git tag -a vx.y.z -m "<subject line of the theme>" -m "<the changes since v<last>, one line each>"
git fetch origin && git merge-base --is-ancestor origin/master HEAD
git push origin HEAD:master vx.y.z
```

If `origin/master` moved meanwhile, rebase the release commit onto it, re-run
the gate, and re-create the tag before pushing.

The commit body is one or two short paragraphs of prose on what the release is
about, the theme rather than a list. The tag message is the release notes,
since there is no changelog: one line per user-visible change from
`git log v<last>..HEAD --oneline`, internal-only commits left out. No
trailers: no `Co-Authored-By`, no `Claude-Session`.

## 6. Watch

The push reaches GitHub through the push mirror (allow a minute) and runs
`ci.yml` there:

```bash
gh run list -R Arzaroth/deb.arzaroth.com -L 1
gh run watch -R Arzaroth/deb.arzaroth.com <id> --exit-status
git ls-remote --tags https://github.com/Arzaroth/deb.arzaroth.com vx.y.z
```

If CI fails after the tag is out, fix on master and cut the next patch rather
than moving a published tag.

Deploying is separate and only on request: the host runs the tool from a
checkout at `/opt/deb-party` under the systemd units in
`brain/runbooks/first-time-setup.md`; updating it is a checkout of the tag plus
`uv sync` there.

## Done when

The commit and the tag are on origin and on the GitHub mirror, CI is green
there, and `pyproject.toml`, `apt_mirror/__init__.py` and `uv.lock` agree with
the tag. `wt remove release/vx.y.z` (and `git branch -D` it if wt keeps the
branch). Report the version and the one-line theme, and that the main
checkout's master is now behind `origin/master` until the user pulls.
