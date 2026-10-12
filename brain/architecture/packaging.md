# Packaging

`package.build_deb_from_release` turns one release asset into a `.deb` without a
Debian toolchain on the host: the tree is staged in a temp dir and `dpkg-deb
--build` runs in a throwaway container. Docker is required (`ensure_docker`);
`mirror --build-missing` is what allows this path at all.

## Steps

1. **Short-circuit**: if `<package>_<version>_<arch>.deb` is already in the pool,
   return it.
2. **Asset**: the one chosen by the pipeline, else `select_release_asset`
   (`patterns`, then any archive whose name contains an arch alias).
3. **Download** into `tempfile.mkdtemp(prefix="<name>-pkg-")`, so `TMPDIR`
   decides where builds happen.
4. **Payload**:
   - archive (`.tar.gz`, `.tgz`, `.tar.xz`, `.tar.bz2`, `.tar`, `.zip`, or
     anything `tarfile`/`zipfile` recognises): extracted (tar with
     `filter="data"`); a single top-level directory becomes the payload root
     (`__MACOSX` ignored).
   - bare `.bz2`: decompressed to one binary.
   - anything else: treated as the binary itself.
5. **Primary binary** (`find_primary_binary`): `<root>/<name>`, then the name
   without `-` or `_`, then an executable named `<name>` anywhere, then the
   shallowest executable, then the shallowest file (made executable). Installed
   as `/usr/bin/<project name>`.
6. **Package name**: `<name>`, or `<name>-musl` when the asset name contains
   `musl`.
7. **Docs**: every payload file whose lower-cased name contains `readme`,
   `license`, `copying`, `changelog` or `changes` -> `/usr/share/doc/<package>/`;
   a generated `changelog.Debian` and a minimal `copyright` are written next to
   them.
8. **`extra_files`** applied ([../features/extra-files.md](../features/extra-files.md)).
9. **`DEBIAN/control`**: `Section: utils`, `Priority: optional`,
   `Architecture: <canonical arch>`, `Maintainer` from config, `Homepage:
   https://github.com/<repo>`, description from the release name plus
   `(repackaged from upstream release artifacts)`. No `Depends`.
10. **Build**: `docker run --rm -v <tmp>:<tmp> -w <tmp> debian:bookworm dpkg-deb
    --build pkg`, move the result into the pool as
    `<package>_<version>_<arch>.deb`, print `+ built`.
11. **Cleanup**: the temp dir is removed with a handler that chmods and retries,
    because container-built files can be owned or moded unexpectedly.

The bind mount uses the same absolute path inside and outside the container, so
the temp dir must be visible to the Docker daemon. Under systemd with
`PrivateTmp=yes` that means pointing `TMPDIR` at a real directory
([../runbooks/first-time-setup.md](../runbooks/first-time-setup.md)).

## Repo sources and repo builds

`source: repo` and `repo_build` entries download the source tarball
`https://github.com/<repo>/archive/refs/tags/<tag>.tar.gz` once per build into
the temp dir. `repo_build` runs `build_command` with `sh -lc` in
`debian:bookworm`, working directory `build_workdir`, once per distinct
`(repo, tag, workdir, command)` within a package, then a second container chowns
the tree back to the caller's uid/gid and opens its permissions so the host can
copy and delete it.

## Sources

- `apt_mirror/package.py` (`build_deb_from_release`, `select_release_asset`, `find_primary_binary`, `docker_dpkg_build`, `_copy_repo_entry`, `_run_repo_build`, `write_control_file`)
- `apt_mirror/constants.py` (`ARCHIVE_EXTS`, `DOCKER_IMAGE`, `SUBPROCESS_TIMEOUT`)
- `tests/test_package.py`
