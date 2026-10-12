# First-time Aptly + GPG + systemd setup

This runbook sets up DEB Party with:
- Aptly running under a dedicated `aptly` user
- A passphrase-protected GPG signing key
- `systemd-creds` for encrypted passphrase storage
- A daily `systemd` timer that runs `apt-mirror`

All commands below are intended for Debian-like hosts. The host also needs `uv`
(it provides the Python 3.14 interpreter and the virtualenv) and a checkout of
this repository at `/opt/deb-party`. Back to [index.md](index.md).

## 1) Install Aptly and create service user

```bash
sudo apt update
sudo apt install -y aptly gnupg

# Create user only if it does not already exist
id aptly >/dev/null 2>&1 || sudo adduser --system --home /var/lib/aptly --group aptly
```

## 2) Create a GPG key for Aptly signing

Run this as `aptly` and keep a passphrase on the key.

```bash
sudo -u aptly gpg --full-generate-key
sudo -u aptly gpg --list-keys --keyid-format long
```

Copy the signing key id (long key id or fingerprint), for example:
`85A6E22D6D9EB81B`.

## 3) Configure Aptly for filesystem publishing

```bash
sudo -u aptly tee /var/lib/aptly/.aptly.conf >/dev/null <<'EOF'
{
  "rootDir": "/var/lib/aptly",
  "gpgProvider": "gpg",
  "gpgKey": "85A6E22D6D9EB81B",
  "gpgDisableSign": false,
  "FileSystemPublishEndpoints": {
    "local": {
      "rootDir": "/srv/www/arzaroth.com/deb/htdocs",
      "linkMethod": "copy",
      "verifyMethod": "md5"
    }
  }
}
EOF
```

Create the publish/output directories:

```bash
sudo mkdir -p /srv/www/arzaroth.com/deb/{htdocs,logs,tmp}
sudo chown -R aptly:aptly /srv/www/arzaroth.com/deb
```

Create the Aptly local repo once:

```bash
sudo -u aptly aptly repo create -distribution=all -component=main upstream
```

If it already exists, Aptly will report an error and you can continue.

For web server configuration (Nginx/Caddy), see [http-server.md](http-server.md).

## 4) Prepare GPG agent for loopback pinentry

```bash
sudo install -d -m 700 -o aptly -g aptly /var/lib/aptly/.gnupg
sudo tee /var/lib/aptly/.gnupg/gpg-agent.conf >/dev/null <<'EOF'
allow-loopback-pinentry
default-cache-ttl 86400
max-cache-ttl 604800
EOF
sudo chown -R aptly:aptly /var/lib/aptly/.gnupg
sudo chmod 700 /var/lib/aptly/.gnupg
sudo -u aptly gpgconf --kill gpg-agent
```

## 5) Store GPG passphrase with systemd-creds

Create a temporary file with only the passphrase, then encrypt it:

```bash
sudo install -m 600 -o aptly -g aptly /dev/null /var/lib/aptly/.gnupg/passphrase
sudoedit /var/lib/aptly/.gnupg/passphrase

sudo systemd-creds --name=aptly-gpg-pass encrypt \
  /var/lib/aptly/.gnupg/passphrase \
  /etc/credstore.encrypted/aptly-gpg-pass.cred

sudo shred -u /var/lib/aptly/.gnupg/passphrase
```

## 6) systemd overrides for host-specific values

Use a drop-in override for each unit style you run:
- single unit: `/etc/systemd/system/deb-party-mirror.service.d/override.conf`
- templated unit: `/etc/systemd/system/deb-party-mirror@.service.d/override.conf`

```bash
sudo install -d /etc/systemd/system/deb-party-mirror.service.d
sudo tee /etc/systemd/system/deb-party-mirror.service.d/override.conf >/dev/null <<'EOF'
[Service]
Environment=HOME=/var/lib/aptly
Environment=DEB_PARTY_ROOT=/opt/deb-party
Environment=SRV_FILE_ROOT=/srv/www/arzaroth.com/deb
Environment=GPG_SIGNING_KEY_FPR=YOUR_KEY_ID
Environment=GITHUB_TOKEN=YOUR_GITHUB_TOKEN
Environment=XDG_RUNTIME_DIR=/run/user/YOUR_APTLY_UID
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/YOUR_APTLY_UID/bus
Environment=DOCKER_HOST=unix:///run/user/YOUR_APTLY_UID/docker.sock
Environment=TMPDIR=/srv/www/arzaroth.com/deb/tmp

# Encrypted passphrase credential
LoadCredentialEncrypted=aptly-gpg-pass:/etc/credstore.encrypted/aptly-gpg-pass.cred
EOF

sudo install -d /etc/systemd/system/deb-party-mirror@.service.d
sudo tee /etc/systemd/system/deb-party-mirror@.service.d/override.conf >/dev/null <<'EOF'
[Service]
Environment=HOME=/var/lib/aptly
Environment=DEB_PARTY_ROOT=/opt/deb-party
Environment=SRV_FILE_ROOT=/srv/www/arzaroth.com/deb
Environment=GPG_SIGNING_KEY_FPR=YOUR_KEY_ID
Environment=GITHUB_TOKEN=YOUR_GITHUB_TOKEN
Environment=XDG_RUNTIME_DIR=/run/user/YOUR_APTLY_UID
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/YOUR_APTLY_UID/bus
Environment=DOCKER_HOST=unix:///run/user/YOUR_APTLY_UID/docker.sock
Environment=TMPDIR=/srv/www/arzaroth.com/deb/tmp

# Encrypted passphrase credential
LoadCredentialEncrypted=aptly-gpg-pass:/etc/credstore.encrypted/aptly-gpg-pass.cred
EOF
```

Set `DEB_PARTY_ROOT` to your checked-out repo path if different, and set
`GPG_SIGNING_KEY_FPR` to your real key id/fingerprint.
Set `XDG_RUNTIME_DIR`, `DBUS_SESSION_BUS_ADDRESS`, and `DOCKER_HOST` for the
`aptly` user (`id -u aptly` -> `/run/user/<uid>`).
Keep `TMPDIR` under `SRV_FILE_ROOT` when `PrivateTmp=yes`, so Docker bind mounts
can still access build directories.

## 7) systemd service + timer

### 7a) Single service + timer (legacy)

Service unit:

```bash
sudo tee /etc/systemd/system/deb-party-mirror.service >/dev/null <<'EOF'
[Unit]
Description=DEB Party mirror run (Aptly + GPG)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=aptly
Group=aptly
WorkingDirectory=/opt/deb-party

# 1) Warm gpg-agent cache (loopback + systemd credential file)
ExecStart=/usr/bin/gpg --batch --yes \
  --pinentry-mode loopback \
  --passphrase-file %d/aptly-gpg-pass \
  --local-user "${GPG_SIGNING_KEY_FPR}" \
  --output /dev/null \
  --sign /dev/null

# 1b) Ensure Docker is reachable for build-mode projects
ExecStartPre=/usr/bin/docker info

# 2) Run mirror
ExecStart=/opt/deb-party/.venv/bin/python -m apt_mirror \
  --config "${DEB_PARTY_ROOT}/projects.yaml" mirror \
  --out "${SRV_FILE_ROOT}/tmp/mirror" \
  --arch amd64 --versions 5 --build-missing \
  --aptly-mode cli --aptly-repo upstream --aptly-endpoint filesystem:local:. \
  --aptly-component main --aptly-architectures amd64 --aptly-gpg-key "${GPG_SIGNING_KEY_FPR}"

NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=/var/lib/aptly /var/lib/aptly/.gnupg /opt/deb-party /srv/www/arzaroth.com/deb
EOF
```

Before enabling the service, initialize the venv once:

```bash
cd /opt/deb-party
uv sync
```

Timer unit:

```bash
sudo tee /etc/systemd/system/deb-party-mirror.timer >/dev/null <<'EOF'
[Unit]
Description=Run DEB Party mirror daily

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
EOF
```

### 7b) Templated service + per-arch timers (recommended)

This variant runs one architecture per unit instance (`%i`) and keeps logs/timers
separate for `amd64` and `arm64`.

Keep both publish architectures (`amd64` and `arm64`) on each run to avoid
publication architecture drift when instances run at different times.

```bash
sudo tee /etc/systemd/system/deb-party-mirror@.service >/dev/null <<'EOF'
[Unit]
Description=DEB Party mirror run for %i (Aptly + GPG)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=aptly
Group=aptly
WorkingDirectory=/opt/deb-party

# 1) Warm gpg-agent cache (loopback + systemd credential file)
ExecStart=/usr/bin/gpg --batch --yes \
  --pinentry-mode loopback \
  --passphrase-file %d/aptly-gpg-pass \
  --local-user "${GPG_SIGNING_KEY_FPR}" \
  --output /dev/null \
  --sign /dev/null

# 1b) Ensure Docker is reachable for build-mode projects
ExecStartPre=/usr/bin/docker info

# 2) Run mirror for one architecture instance (%i)
ExecStart=/opt/deb-party/.venv/bin/python -m apt_mirror \
  --config "${DEB_PARTY_ROOT}/projects.yaml" mirror \
  --out "${SRV_FILE_ROOT}/tmp/mirror" \
  --arch %i --versions 5 --build-missing \
  --aptly-mode cli --aptly-repo upstream --aptly-endpoint filesystem:local:. \
  --aptly-component main \
  --aptly-architectures amd64 --aptly-architectures arm64 \
  --aptly-gpg-key "${GPG_SIGNING_KEY_FPR}"

NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=/var/lib/aptly /var/lib/aptly/.gnupg /opt/deb-party /srv/www/arzaroth.com/deb
EOF

sudo tee /etc/systemd/system/deb-party-mirror@amd64.timer >/dev/null <<'EOF'
[Unit]
Description=Run DEB Party mirror daily (amd64)

[Timer]
OnCalendar=*-*-* 03:10:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

sudo tee /etc/systemd/system/deb-party-mirror@arm64.timer >/dev/null <<'EOF'
[Unit]
Description=Run DEB Party mirror daily (arm64)

[Timer]
OnCalendar=*-*-* 03:30:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
```

Enable and test:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now deb-party-mirror.timer
sudo systemctl start deb-party-mirror.service
sudo journalctl -u deb-party-mirror.service -n 200 --no-pager

# Templated multi-arch variant:
# sudo systemctl enable --now deb-party-mirror@amd64.timer deb-party-mirror@arm64.timer
# sudo systemctl start deb-party-mirror@amd64.service
# sudo systemctl start deb-party-mirror@arm64.service
```

Verification notes:
- The service is `Type=oneshot`, so a successful run ends as
  `Active: inactive (dead)`.
- Prefer checking recent logs to avoid confusion with older failures:

```bash
sudo systemctl status deb-party-mirror.service --no-pager -n 20
sudo journalctl -u deb-party-mirror.service --since "10 minutes ago" --no-pager
```

- Aptly may print messages such as "please enter your passphrase when prompted"
  even when `gpg-agent`/loopback mode already handled signing non-interactively.

### 7c) Optional daily doctor timer + notifications

`apt-mirror doctor` checks publish/signing health, including GPG key expiration.
It exits non-zero on hard failures (warnings alone exit 0), so systemd can trigger
alerts. It verifies `InRelease` against `/usr/share/keyrings/<keyring_package>.gpg`,
so install the keyring package (step 11) on the host itself or the signature
check is skipped with a warning. Check list:
[../features/doctor.md](../features/doctor.md).

```bash
sudo tee /etc/systemd/system/deb-party-doctor.service >/dev/null <<'EOF'
[Unit]
Description=DEB Party doctor checks

[Service]
Type=oneshot
User=aptly
Group=aptly
WorkingDirectory=/opt/deb-party
ExecStart=/usr/bin/env uv run apt-mirror --config /opt/deb-party/projects.yaml doctor \
  --aptly-config /var/lib/aptly/.aptly.conf \
  --aptly-endpoint filesystem:local:. \
  --distribution all \
  --warn-days 30
EOF

sudo tee /etc/systemd/system/deb-party-doctor.timer >/dev/null <<'EOF'
[Unit]
Description=Run DEB Party doctor daily

[Timer]
OnCalendar=*-*-* 05:00:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
```

Optional mail alert on failure:

```bash
sudo tee /etc/systemd/system/deb-party-doctor-alert@.service >/dev/null <<'EOF'
[Unit]
Description=Send doctor failure alert for %i

[Service]
Type=oneshot
ExecStart=/bin/sh -lc 'journalctl -u %i -n 120 --no-pager | mail -s "[deb-party] doctor failure on %H" deb@arzaroth.com'
EOF

sudo install -d /etc/systemd/system/deb-party-doctor.service.d
sudo tee /etc/systemd/system/deb-party-doctor.service.d/notify.conf >/dev/null <<'EOF'
[Unit]
OnFailure=deb-party-doctor-alert@%n.service
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now deb-party-doctor.timer
sudo systemctl start deb-party-doctor.service
```

## 8) Rootless Docker for the `aptly` user

`--build-missing` repackages build-mode projects and requires Docker access for
the service user (`aptly`). This setup keeps Docker rootless for that user.

```bash
# Install rootless Docker prerequisites (package names may vary by distro)
sudo apt install -y docker-ce-rootless-extras uidmap dbus-user-session slirp4netns fuse-overlayfs

# Allow user namespaces for aptly
grep -q '^aptly:' /etc/subuid || echo 'aptly:100000:65536' | sudo tee -a /etc/subuid
grep -q '^aptly:' /etc/subgid || echo 'aptly:100000:65536' | sudo tee -a /etc/subgid

# Keep a user runtime available without interactive login
sudo loginctl enable-linger aptly

# Install rootless dockerd for aptly
APTLY_UID="$(id -u aptly)"
sudo -u aptly env XDG_RUNTIME_DIR="/run/user/${APTLY_UID}" \
  dockerd-rootless-setuptool.sh install

# Start and enable the user-scoped Docker daemon
sudo -u aptly env XDG_RUNTIME_DIR="/run/user/${APTLY_UID}" \
  systemctl --user enable --now docker

# Optional fallback if rootless Docker cannot create cgroup scopes
sudo -u aptly install -d /var/lib/aptly/.config/docker
sudo -u aptly tee /var/lib/aptly/.config/docker/daemon.json >/dev/null <<'EOF'
{
  "exec-opts": ["native.cgroupdriver=cgroupfs"]
}
EOF
sudo -u aptly env XDG_RUNTIME_DIR="/run/user/${APTLY_UID}" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${APTLY_UID}/bus" \
  systemctl --user restart docker

# Verify Docker works as aptly
sudo -u aptly env XDG_RUNTIME_DIR="/run/user/${APTLY_UID}" \
  DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/${APTLY_UID}/bus" \
  DOCKER_HOST="unix:///run/user/${APTLY_UID}/docker.sock" \
  docker run --rm debian:bookworm true
```

Then set matching runtime variables in your service override:

```ini
[Service]
Environment=XDG_RUNTIME_DIR=/run/user/YOUR_APTLY_UID
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/YOUR_APTLY_UID/bus
Environment=DOCKER_HOST=unix:///run/user/YOUR_APTLY_UID/docker.sock
Environment=TMPDIR=/srv/www/arzaroth.com/deb/tmp
```

Replace `YOUR_APTLY_UID` with `id -u aptly`.

## 9) Install repository landing page

Copy the provided HTML page to the published root so users can copy/paste
installation commands from the browser.

```bash
cd /opt/deb-party
uv run apt-mirror --config projects.yaml index \
  --index-out /srv/www/arzaroth.com/deb/htdocs/index.html
```

Adjust `/opt/deb-party` and destination path as needed.

## 10) Optional: export public key for clients

```bash
KEY_ID=YOUR_KEY_ID
sudo -u aptly gpg --armor --export "$KEY_ID" > /srv/www/arzaroth.com/deb/htdocs/DEB-GPG-KEY-ARMORED.asc
sudo -u aptly gpg --export "$KEY_ID" > /srv/www/arzaroth.com/deb/htdocs/DEB-GPG-KEY.gpg
```

## 11) Optional: build keyring package for distribution

Instead of curl/dearmor on each client, you can distribute a keyring package:

```bash
cd /opt/deb-party
uv run apt-mirror --config projects.yaml keyring \
  --key-file /srv/www/arzaroth.com/deb/htdocs/DEB-GPG-KEY-ARMORED.asc \
  --out-dir /srv/www/arzaroth.com/deb/tmp/mirror
```

This produces `<keyring_package>_<keyring_version>_all.deb` from `projects.yaml`.
The mirror run never adds files it did not download or build itself, so add the
package to the repo and publish it once by hand; the landing page links to it
under `pool/main/<letter>/<package>/`:

```bash
sudo -u aptly aptly repo add upstream \
  /srv/www/arzaroth.com/deb/tmp/mirror/arzaroth-archive-keyring_1.0.0_all.deb
```

Then snapshot and switch as in [aptly.md](aptly.md) ("Typical manual release
sequence"), or let the next mirror run that has new packages publish it with
them. Details: [../features/keyring-package.md](../features/keyring-package.md).
