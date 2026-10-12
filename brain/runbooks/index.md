# Runbooks

Step by step procedures for the production host, with the commands and unit files
to paste. The brain's other docs explain the mechanism; these say what to type.
Back to the root map: [../BRAIN.md](../BRAIN.md).

| Runbook | When |
|---|---|
| [first-time-setup.md](first-time-setup.md) | Bringing up a host: Aptly user and config, passphrase-protected GPG key in `systemd-creds`, mirror and doctor units and timers, rootless Docker, landing page, public key and keyring package. |
| [aptly.md](aptly.md) | Doing by hand what `mirror --aptly-mode cli` does, resetting the repo, migrating a single-arch publication to dual-arch, snapshot cleanup. |
| [http-server.md](http-server.md) | Serving the published tree with Caddy or Nginx, cache headers for `/dists/` and `/pool/`, Cloudflare rules. |

Host layout assumed throughout: checkout and venv in `/opt/deb-party`, Aptly
home `/var/lib/aptly`, publish root `/srv/www/arzaroth.com/deb/htdocs`, pool and
temp under `/srv/www/arzaroth.com/deb/tmp`, endpoint `filesystem:local:.`, repo
`upstream`, distribution `all`, component `main`.
