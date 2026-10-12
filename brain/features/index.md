# Features

What the tool does for the person running it, one doc per capability. Back to the
root map: [../BRAIN.md](../BRAIN.md).

| Feature | What it is | Key files |
|---|---|---|
| [Mirror run](mirror-run.md) | The `mirror` command: every option, reading the output, multi-arch publishing | `cli.py` |
| [Prebuilt `.deb` mirroring](deb-mirroring.md) | `type: deb`: pick and download upstream's `.deb`, `build_fallback` for missing arches | `pipeline.py` |
| [Build mode](build-mode.md) | `type: build`: repackage a tarball, zip or binary into a `.deb`, adding a build project | `pipeline.py`, `package.py` |
| [Extra files](extra-files.md) | `extra_files`: archive / repo / repo_build / raw sources, symlinks, gzip, raw includes | `package.py`, `projects.py` |
| [Debian revisions](revisions.md) | `<upstream>-<revision>` for builds, global, per-project and scoped overrides | `pipeline.py` |
| [Repository landing page](repo-index-page.md) | The `index` command and its Jinja template | `repo_index.py`, `templates/index.html.j2` |
| [Keyring package](keyring-package.md) | The `keyring` command: the signing key as an installable `.deb` | `keyring.py` |
| [Doctor](doctor.md) | The `doctor` command: key expiry, InRelease signature, alerts | `doctor.py` |

Publishing to Aptly is plumbing rather than a feature of its own:
[../architecture/aptly.md](../architecture/aptly.md).
