# Doctor

`apt-mirror --config projects.yaml doctor` checks that the published repository
is signed and will keep verifying on clients. Run daily by a systemd timer in
production ([../runbooks/first-time-setup.md](../runbooks/first-time-setup.md)).

Checks, in order; the first hard failure stops the rest:

| Check | Error when | Warn when |
|---|---|---|
| `aptly-config` | `--aptly-config` (default `~/.aptly.conf`) unreadable | |
| `gpg-key` | no `gpgKey` in it, or `gpg --list-keys` fails | |
| `gpg-expiry` | key expired | expires within `--warn-days` (default 30) |
| `publish-endpoint` | `--aptly-endpoint` not `filesystem:<name>:<prefix>` or unknown in `FileSystemPublishEndpoints` | |
| `published-metadata` | `<rootDir>/<prefix>/dists/<distribution>/InRelease` missing | |
| `keyring` | | `/usr/share/keyrings/<keyring_package>.gpg` not installed on this host |
| `inrelease-signature` | `gpgv` against that keyring fails | signer id not parsable |
| `signing-key-match` | signer is not `gpgKey` (suffix match on the key id) | |

- Output: one `<level> <check>: <message>` line per result, or `--json` (a list
  of `{level, check, message}`).
- `--notify-cmd "<cmd>"`: on any warn or error, runs the command (split with
  `shlex`, no shell) with the plain-text report on stdin. Its failure is only
  printed.
- Exit status 1 on any error, 0 with only warnings.
- Defaults `--aptly-endpoint filesystem:srvdeb:.` and `--distribution all`;
  production passes `filesystem:local:.`. The default `--aptly-config` must
  exist or Click rejects the invocation before any check runs.

## Sources

- `apt_mirror/doctor.py` (`run_checks`, `summarize`, `exit_code_for`)
- `apt_mirror/cli.py` (`doctor`)
- `tests/test_doctor.py`
