# First-time Aptly + GPG + systemd setup

This runbook sets up DEB Party with:
- Aptly running under a dedicated `aptly` user
- A passphrase-protected GPG signing key
- `systemd-creds` for encrypted passphrase storage
- A daily `systemd` timer that runs `apt-mirror`

All commands below are intended for Debian-like hosts.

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

## 6) systemd override for host-specific values

```bash
sudo install -d /etc/systemd/system/deb-party-mirror.service.d
sudo tee /etc/systemd/system/deb-party-mirror.service.d/override.conf >/dev/null <<'EOF'
[Service]
Environment=HOME=/var/lib/aptly
Environment=DEB_PARTY_ROOT=/opt/deb-party
Environment=SRV_FILE_ROOT=/srv/www/arzaroth.com/deb
Environment=GPG_SIGNING_KEY_FPR=YOUR_KEY_ID

# Encrypted passphrase credential
LoadCredentialEncrypted=aptly-gpg-pass:/etc/credstore.encrypted/aptly-gpg-pass.cred
EOF
```

Set `DEB_PARTY_ROOT` to your checked-out repo path if different, and set
`GPG_SIGNING_KEY_FPR` to your real key id/fingerprint.

## 7) systemd service + timer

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

# 2) Run mirror
ExecStart=/opt/deb-party/.venv/bin/python -m apt_mirror \
  --config "${DEB_PARTY_ROOT}/projects.yaml" \
  --out "${SRV_FILE_ROOT}/tmp/mirror" \
  --arch amd64 --versions 5 \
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

Enable and test:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now deb-party-mirror.timer
sudo systemctl start deb-party-mirror.service
sudo journalctl -u deb-party-mirror.service -n 200 --no-pager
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

## 8) Optional: export public key for clients

```bash
KEY_ID=YOUR_KEY_ID
sudo -u aptly gpg --armor --export "$KEY_ID" > /srv/www/arzaroth.com/deb/htdocs/DEB-GPG-KEY-ARMORED.asc
sudo -u aptly gpg --export "$KEY_ID" > /srv/www/arzaroth.com/deb/htdocs/DEB-GPG-KEY.gpg
```
