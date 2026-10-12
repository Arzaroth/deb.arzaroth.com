# Keyring package

`apt-mirror --config projects.yaml keyring --key-file <key> [--out-dir <dir>]`
builds `<keyring_package>_<keyring_version>_all.deb` (default
`arzaroth-archive-keyring_1.0.0_all.deb`), so clients install the signing key with
`dpkg -i` instead of curl and dearmor.

- `--key-file`: ASCII-armoured (dearmored with `gpg --dearmor`) or binary
  `.gpg` (copied). Installed as `/usr/share/keyrings/<keyring_package>.gpg`,
  the path the landing page's `signed-by=` and `doctor` expect.
- `--out-dir` (default `.`), `--description` (default `Archive keyring for
  Arzaroth DEB repository`). `Section: admin`, `Architecture: all`, maintainer
  from config.
- Built with `dpkg-deb` in Docker like every package. An existing file of the
  same name is returned untouched: rotate the key -> bump `keyring_version`.
- The command only builds the file; the mirror run never picks up files it did
  not produce itself. Add it with `aptly repo add upstream <deb>`, then either
  snapshot and switch by hand ([../runbooks/aptly.md](../runbooks/aptly.md)) or
  let the next run that has new packages snapshot it along with them.

Rotating the signing key: export the new public key, bump `keyring_version`,
build, add to the repo, publish, regenerate the index
([repo-index-page.md](repo-index-page.md)), then run `doctor`.

## Sources

- `apt_mirror/keyring.py`
- `apt_mirror/cli.py` (`keyring`)
- `apt_mirror/projects.py` (`Config.keyring_package`, `Config.keyring_version`)
- `tests/test_keyring.py`
