# Debian revisions

Every package DEB Party builds is versioned `<upstream>-<revision>`, so a
repackaging fix can ship without a new upstream release. Downloaded upstream
`.deb` files keep upstream's version.

- **Global**: `config.build_debian_revision` (default `1`). A revision below 1,
  or a tag that already contains `-`, leaves the version as the tag
  (`with_debian_revision`).
- **Per project, unscoped**: `build_debian_revision: N` on a project applies only
  when the pool already holds a package of the latest upstream version. A new
  upstream version is first built at the global revision; on the next run that
  version is in the pool, so the override applies and it is rebuilt at `-N`.
  Left in place, an unscoped override ships every new upstream version twice.
- **Scoped**: add `build_debian_revision_for: "<version>"` (leading `v`
  ignored) and the override applies exactly when the latest tag is that version,
  whether or not it is already in the pool, and is inert for every other version.
  This is the form to use, and the one `projects.yaml` uses for fzf (`2` for
  `0.68.0`).

Freshness for builds is an exact match on `<tag>-<revision>`, so raising a
revision makes the next run rebuild and publish that package. The older revision
counts as one more version against `--versions` when pruning.

To ship a packaging fix for one project: set `build_debian_revision` and
`build_debian_revision_for` to the current tag, run with `--build-missing`, and
remove both keys after the next upstream release if you want the file tidy
(they are inert by then).

## Sources

- `apt_mirror/pipeline.py` (`process_project`, `with_debian_revision`, `strip_debian_revision`, `ProjectContext.have_latest`)
- `apt_mirror/projects.py` (`Config.build_debian_revision`, `Project.build_debian_revision*`)
- `tests/test_pipeline.py` (`test_process_project_build_*revision*`, `test_process_project_build_scoped_revision_override`)
