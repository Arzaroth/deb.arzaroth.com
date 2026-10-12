# Prebuilt `.deb` mirroring

`type: deb` projects publish their own `.deb` on GitHub releases; DEB Party
downloads the right one per architecture and renames it into the pool.

```yaml
- name: bat
  repo: sharkdp/bat
  type: deb
  patterns:
    - "bat_.*_{arch}\\.deb$"
    - "bat-musl_.*_musl-linux-{arch}\\.deb$"
```

- `patterns` are tried in order, most preferred first; within one pattern a
  `musl` asset beats a glibc one. If none matches, any `.deb` asset naming the
  arch is taken. Details in
  [../architecture/pipeline.md](../architecture/pipeline.md).
- The file lands as `<name>_<tag>_<arch>.deb`, or `<name>-musl_...` when the asset
  is a musl build. The package inside keeps upstream's own name and metadata;
  only the pool file name is ours.
- Up to date when a local file's version, ignoring a Debian revision, equals the
  tag.
- Upstream renamed its assets -> the project prints `! no matching asset in
  release <tag> for arch=<arch>`; fix `patterns`.

## Build fallback

`build_fallback: true` with `build_patterns` repackages from an archive when the
release has no `.deb` for an arch (several upstreams ship an amd64 `.deb` but only
an arm64 tarball). It needs `--build-missing` like any build, and the result is a
build in every respect: Debian revision, `extra_files`, `/usr/bin/<name>`. See
[build-mode.md](build-mode.md), and the known re-publish interaction in
[../architecture/pipeline.md](../architecture/pipeline.md).

## Sources

- `apt_mirror/pipeline.py` (`_process_deb_project`, `choose_asset`)
- `projects.yaml` (`type: deb` entries; `du-dust` for `build_fallback`)
- `tests/test_pipeline.py`
