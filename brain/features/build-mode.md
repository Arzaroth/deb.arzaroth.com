# Build mode (repackaging)

`type: build` projects ship no `.deb`, only a tarball, zip, or bare binary. DEB
Party downloads it and builds a package around the binary.

```yaml
- name: atuin
  repo: atuinsh/atuin
  type: build
  patterns:
    - "^atuin-{arch}-unknown-linux-musl\\.tar\\.gz$"
    - "^atuin-{arch}-unknown-linux-gnu\\.tar\\.gz$"
  extra_files: [...]
```

- Only with `mirror --build-missing`; without it a stale build project prints
  `= latest release missing locally but --build-missing not set` and is skipped.
- Needs Docker (`dpkg-deb` runs in `debian:bookworm`). No Rust, Go or Debian
  toolchain on the host.
- `patterns` pick the archive; if none matches, any archive naming the arch is
  used.
- The package is `<name>` (or `<name>-musl` for a musl asset), version
  `<tag>-<revision>` ([revisions.md](revisions.md)), the binary installed as
  `/usr/bin/<name>`, docs from the archive collected into
  `/usr/share/doc/<package>/`, plus whatever `extra_files` declares
  ([extra-files.md](extra-files.md)).
- The control file has no `Depends`: a dynamically linked glibc build relies on
  the target having a compatible libc, which is why musl patterns come first.

The step by step mechanics are in
[../architecture/packaging.md](../architecture/packaging.md).

## Adding a build project

1. Find the release asset names for amd64 and arm64; write `patterns` with
   `{arch}`, musl first.
2. Add `extra_files` for completions, man pages and a `raw` `copyright`.
3. Dry run: `uv run python -m apt_mirror --config projects.yaml mirror --out
   /tmp/deb-party-mirror --arch amd64 --arch arm64 --build-missing --aptly-mode
   none --only <name>`, then `dpkg-deb -c` the result and read the `!` lines.

## Sources

- `apt_mirror/pipeline.py` (`_process_build_project`)
- `apt_mirror/package.py` (`build_deb_from_release`)
- `projects.yaml` (`type: build` entries)
