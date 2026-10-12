# Extra files

`extra_files` on a build project adds files beyond the binary to the package:
completions, man pages, docs, a proper `copyright`. Applied after the binary and
the auto-collected docs, before `DEBIAN/control`, so it can overwrite them.

```yaml
extra_files:
  - source: archive            # from the extracted release asset
    path: "**/completions/_tool"
    dest: "usr/share/zsh/vendor-completions/_tool"
  - source: repo               # from the source tarball at the release tag
    path: man/man1/tool.1
    dest: "usr/share/man/man1/tool.1.gz"
    gzip: true
  - source: repo_build         # run a command in the source tree first
    path: doc/_build/html
    dest: "usr/share/doc/{package}/html"
    build_command: "make -C doc html"
    build_workdir: "."
  - source: raw                # literal text, with includes
    path: |
      License: MIT
      {include("**/LICENSE")}
    dest: "usr/share/doc/{package}/copyright"
  - source: archive
    mode: symlink              # dest becomes a symlink to path, nothing copied
    path: /usr/bin/tool
    dest: "usr/bin/tool-alias"
```

## Fields

| Field | Meaning |
|---|---|
| `source` | `archive`, `repo`, `repo_build` or `raw` (validated; `repo_build` requires `build_command`). |
| `path` | What to copy. `{arch}` (each arch alias tried in turn) and `{package}` expand. For `raw`, the text itself. |
| `dest` | Path inside the package, relative to its root. Placeholders expand; the first arch alias is used. |
| `mode` | `copy` (default) or `symlink`. A symlink points at `path` **verbatim**, without placeholder expansion, whatever the `source`. |
| `gzip` | Compress after copying. A file is compressed in place under the same name (so name the `dest` `.gz`); a directory has each file replaced by `<name>.gz`. `mtime=0`, so output is reproducible. |
| `build_command`, `build_workdir` | `repo_build` only: shell command (`sh -lc` in `debian:bookworm`) and its directory relative to the source root (default `.`). |

## Sources in detail

- **archive**: globs (`*`, `?`, `[`) take the first match; a directory is copied
  recursively. Missing -> `! archive path not found`, the package still builds.
- **repo**: the GitHub source tarball for the release tag, fetched once per
  build. A glob copies **every** match into `dest` as a directory (how
  `doc/man/*.1` -> `usr/share/man/man1` works); a plain path copies a file or
  directory to `dest`.
- **repo_build**: as `repo`, after running the command once per distinct
  command within the package (see
  [../architecture/packaging.md](../architecture/packaging.md)).
- **raw**: `path` is parsed as a Python 3.14 template string. `{include("glob")}`
  inserts the text of the first matching archive file, `{repo("path")}` the text
  of a source-tree file (no globs). Any other `{...}` is left as written with an
  `unsupported t-string expression` warning; write `{{`/`}}` for a literal brace.
  Used across `projects.yaml` to write DEP-5 `copyright` files that embed the
  upstream licence.

Failures in `extra_files` are warnings on stderr, never a failed build: check the
`[<project>] !` lines after adding an entry.

## Sources

- `apt_mirror/projects.py` (`ExtraFile`)
- `apt_mirror/package.py` (`apply_extra_files`, `_copy_archive_entry`, `_copy_repo_entry`, `_parse_raw_t_template`, `_inject_raw_path_content`, `_gzip_path_in_place`)
- `tests/test_package.py`
- `projects.yaml` (restic `repo_build`, xh/atuin `raw`, fzf `repo`)
