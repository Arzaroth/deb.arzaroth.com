---
name: feature-treatment
description: Ship a finished DEB Party feature branch the full way - rebase onto master, run a max-effort multi-agent review with this repo's lenses (asset selection, packaging, Aptly publishing, secrets), fix everything confirmed as new layers, update the brain/ knowledge base, pass the gate, fast-forward master, push, cut a release, and remove the worktree. Use when the user says "feature treatment", "treat this branch", "review and merge this feature", or names a worktree or branch to ship.
---

# Feature treatment

The pipeline a finished feature branch goes through before it lands:
**rebase -> max review -> fix -> update the brain -> gate -> merge -> release ->
clean up**. Nothing merges without an adversarial review and a green gate.

The branch comes from the argument. If none is given, `wt list` and pick the
non-master worktree under `<main checkout>.worktrees/`; ask if more than one is
a candidate. Work inside that worktree, never in the main checkout (the user
works in it live). Paths are absolute, since `wt switch` cannot move the
agent's shell and worktrees nest by branch name:

```bash
MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
WT="$MAIN.worktrees/<branch>"
```

## 1. Rebase onto master

`origin` is the Forgejo repository (`box.arzaroth.com`), push-mirrored to
GitHub `Arzaroth/deb.arzaroth.com`, where CI runs. There are no PRs: branches
land on master by fast-forward. If the branch was already pushed and someone
else may have it, ask before rewriting it. Otherwise:

```bash
cd "$WT" && git branch --show-current && git fetch origin && git rebase origin/master
```

Use the `resolving-merge-conflicts` skill on conflicts.

Then check the size rule: `git diff --name-only origin/master...HEAD | wc -l`
must be at most 149. Over it, stop and propose a split along a seam (one
subsystem per branch) before reviewing anything.

## 2. Max-effort review (parallel finders)

Diff: `git diff origin/master...HEAD -- . ':(exclude)uv.lock'`.

Spawn independent finder agents in one message, each over the same diff with a
different lens. Scale to the feature, 3-5 is typical. Point each one at the
matching `brain/architecture/*.md` leaf and at `AGENTS.md` so it reviews against
the documented behaviour rather than rediscovering it.

- **Correctness** - line by line: inverted conditions, off-by-one, version
  comparison and sorting (upstream tags are not all semver), the incremental
  "already have it" check, pruning that could delete the newest package or
  another project's, `{arch}` / `{package}` placeholders left unfilled, arch
  aliases (`amd64` vs `x86_64`, `arm64` vs `aarch64`), Debian revision math
  and scoped revision overrides, a pydantic model that rejects an existing
  `projects.yaml` or legacy `.json` config.
- **Asset selection / packaging** - pattern order (most to least preferred,
  musl before glibc), a regex that now matches a checksum, signature or a
  different arch, `build_fallback` and `build_patterns` paths, `extra_files`
  globs that match nothing or several files, paths escaping the package root,
  the `dpkg-deb` call inside Docker (`DOCKER_IMAGE` in `constants.py`), temp dirs not cleaned up.
- **Aptly / publishing** - the three `--aptly-mode`s (`cli`, `api`, `none`)
  kept in step, snapshot naming, first publish vs `publish switch`, GPG key and
  passphrase handling, a failure mid-run that leaves the publication pointing at
  a half-built snapshot, the flock lock, the generated index page and keyring.
- **Security / secrets** - `GITHUB_TOKEN` or a GPG passphrase reaching stderr,
  an exception message or the index page; release URLs not sanitized in logs;
  shell injection through a project name, tag or asset name reaching a
  `subprocess` call or Docker command line; archive extraction that trusts
  member paths (`..`, absolute paths, symlinks).
- **Tests / reuse** - new branches without a test, a test that reaches the
  network, Docker or aptly (CI has none of them, and the suite monkeypatches
  every boundary), re-implemented helpers that already exist in `patterns.py`,
  `arch.py`, `net_http.py` or `retry.py`.

Each finder returns JSON findings `{file, line, severity, summary,
failure_scenario}`, verified by quoting the line, most severe first, and fixes
nothing. Optionally run one sweep finder over the merged list that hunts only
for gaps.

## 3. Fix what is confirmed

Re-verify each claim against the code before acting; finders produce plausible
wrong items too. Fix every confirmed correctness or security finding and the
worthwhile quality ones. Real but out of scope gets reported back to the user,
not dropped.

Fixes land as **new layers on top**, one kind of work per commit, each leaving
the tree green: `[<branch>] fix(<area>): ...`. Do not fold them into the
feature commits.

## 4. Update the brain

Apply the `brain` skill's maintain checklist to what the branch changed: a new
feature gets `brain/features/<name>.md` plus its index rows, a moved subsystem
its `brain/architecture/*.md`, a decision with real alternatives goes in
`brain/decisions.md`, a new term in `brain/glossary.md`, a rule a change could
break in `AGENTS.md`, and user-visible flags or config keys in `README.md`. A
`projects.yaml` schema change also updates the config leaf. Commit as its own
`[<branch>] docs(brain): ...` layer so it ships in the same merge.

## 5. Gate

What `.github/workflows/ci.yml` runs, all green:

```bash
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run ty check apt_mirror
```

If the branch touched asset selection, packaging or Aptly, also run the
dry-run from `AGENTS.md` against a scratch output dir with `--aptly-mode none`
(and `--build-missing --only <project>` for build mode), which needs
`GITHUB_TOKEN` and Docker. Report its output, sanitized.

Re-count files against the 149 limit after the fixes.

## 6. Merge

From the worktree, fast-forward the remote master to the branch tip, without
touching the main checkout:

```bash
cd "$WT" && git fetch origin && git merge-base --is-ancestor origin/master HEAD
git push origin HEAD:master
```

If `origin/master` moved since the rebase, go back to step 1. The push reaches GitHub through the mirror and triggers CI there:

```bash
gh run list -R Arzaroth/deb.arzaroth.com -L 1
gh run watch -R Arzaroth/deb.arzaroth.com <id> --exit-status
```

## 7. Release

Run the `release` skill. Minor for a user-facing feature, patch for fix-only.
Skip only if the user says to batch it with the next one.

## 8. Clean up

```bash
wt remove <branch>
```

## Done when

The feature is on master and pushed, CI on GitHub is green, the brain reflects
the change, a tag is pushed (unless skipped), and the worktree is gone. Report
the version and one line on what the review caught.
