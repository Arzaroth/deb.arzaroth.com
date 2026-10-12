# Aptly usage quick reference

This page is a practical command reference for the Aptly workflow used by this
project: the same add -> snapshot -> publish/switch sequence that `mirror
--aptly-mode cli` runs ([../architecture/aptly.md](../architecture/aptly.md)),
by hand. Run the commands as the `aptly` user (`sudo -u aptly ...`) on the
production host. Back to [index.md](index.md).

Examples assume:
- Aptly config at `/var/lib/aptly/.aptly.conf`
- Filesystem publish endpoint named `local`
- Published tree under `/srv/www/arzaroth.com/deb/htdocs`
- Repository name `upstream`
- Distribution `all`
- Component `main`

Adjust names/paths to your host as needed.

## Variables used below

```bash
REPO=upstream
DISTRIBUTION=all
COMPONENT=main
ENDPOINT=filesystem:local:.
ARCHES=amd64
```

For dual-arch publication, use:

```bash
ARCHES="amd64,arm64"
```

## Reset to a clean state

Use this when you want to wipe publish/snapshots/repo and recreate from scratch.

```bash
REPO=upstream
DISTRIBUTION=all
ENDPOINT=filesystem:local:.

# 1) Drop current publication (ignore if missing)
aptly publish drop "${DISTRIBUTION}" "${ENDPOINT}" || true

# 2) Drop all snapshots for this repo prefix
for SNAP in $(aptly snapshot list -raw | grep "^${REPO}-"); do
  aptly snapshot drop "${SNAP}"
done

# 3) Drop and recreate repo
aptly repo drop "${REPO}" || true
aptly repo create -distribution=all -component=main "${REPO}"
```

Notes:
- Use `filesystem:local:.` (no trailing slash).
- If you want a selective cleanup, drop only the snapshots you choose.

## Repository management

Create a repo:

```bash
aptly repo create \
  -distribution=all \
  -component="${COMPONENT}" \
  "${REPO}"
```

List repos:

```bash
aptly repo list
```

Show repo details:

```bash
aptly repo show "${REPO}"
```

Drop a repo (irreversible):

```bash
aptly repo drop "${REPO}"
```

## Add/remove packages in a repo

Add packages:

```bash
aptly repo add "${REPO}" \
  /path/to/pkg1.deb \
  /path/to/pkg2.deb
```

Remove packages matching a query:

```bash
aptly repo remove "${REPO}" 'Name (% ripgrep), $Architecture (amd64)'
```

Search in repo:

```bash
aptly repo search "${REPO}" 'Name (% ripgrep)'
```

## Snapshot workflow

Create a timestamped snapshot from repo:

```bash
SNAPSHOT="${REPO}-$(date -u +%Y%m%d-%H%M%S-%6N)"
aptly snapshot create "${SNAPSHOT}" from repo "${REPO}"
```

List snapshots:

```bash
aptly snapshot list
```

Show snapshot details:

```bash
aptly snapshot show "${SNAPSHOT}"
```

Drop snapshot:

```bash
aptly snapshot drop "${SNAPSHOT}"
```

## Publish workflow

Check what is currently published:

```bash
aptly publish list -raw
```

First publish (when nothing exists yet):

Tip: publish with both arches from the start (`amd64,arm64`) to avoid
recreating the publication later.

```bash
aptly publish snapshot \
  -component="${COMPONENT}" \
  -distribution="${DISTRIBUTION}" \
  -architectures="${ARCHES}" \
  "${SNAPSHOT}" \
  "${ENDPOINT}"
```

Switch an existing publication to a newer snapshot:

Note: on Aptly 1.6.x, distribution is positional for `publish switch`
(`aptly publish switch <distribution> [[<endpoint>:]<prefix>] <new-source>`),
so there is no `-distribution` flag.

```bash
aptly publish switch \
  -component="${COMPONENT}" \
  -architectures="${ARCHES}" \
  "${DISTRIBUTION}" \
  "${ENDPOINT}" \
  "${SNAPSHOT}"
```

Force metadata refresh for current publish:

```bash
aptly publish update "${DISTRIBUTION}" "${ENDPOINT}"
```

Drop publication (irreversible):

```bash
aptly publish drop "${DISTRIBUTION}" "${ENDPOINT}"
```

## With explicit signing key

If you want to pin the signing key on publish/switch:

```bash
KEY_ID=YOUR_KEY_ID

aptly publish snapshot \
  -component="${COMPONENT}" \
  -distribution="${DISTRIBUTION}" \
  -architectures="${ARCHES}" \
  -gpg-key="${KEY_ID}" \
  "${SNAPSHOT}" \
  "${ENDPOINT}"
```

```bash
aptly publish switch \
  -component="${COMPONENT}" \
  -architectures="${ARCHES}" \
  -gpg-key="${KEY_ID}" \
  "${DISTRIBUTION}" \
  "${ENDPOINT}" \
  "${SNAPSHOT}"
```

## Typical manual release sequence

```bash
REPO=upstream
DISTRIBUTION=all
COMPONENT=main
ENDPOINT=filesystem:local:.
ARCHES="amd64,arm64"

aptly repo add "${REPO}" /srv/www/arzaroth.com/deb/tmp/mirror/*.deb

SNAPSHOT="${REPO}-$(date -u +%Y%m%d-%H%M%S-%6N)"
aptly snapshot create "${SNAPSHOT}" from repo "${REPO}"

if aptly publish list -raw | awk '$1=="'"${ENDPOINT}"'" && $2=="'"${DISTRIBUTION}"'" {found=1} END{exit(found?0:1)}'; then
  aptly publish switch \
    -component="${COMPONENT}" \
    -architectures="${ARCHES}" \
    "${DISTRIBUTION}" \
    "${ENDPOINT}" \
    "${SNAPSHOT}"
else
  aptly publish snapshot \
    -component="${COMPONENT}" \
    -distribution="${DISTRIBUTION}" \
    -architectures="${ARCHES}" \
    "${SNAPSHOT}" \
    "${ENDPOINT}"
fi
```

## Quick bootstrap ("have something up")

```bash
REPO=upstream
DISTRIBUTION=all
ENDPOINT=filesystem:local:.
ARCHES="amd64,arm64"
KEY_ID=YOUR_KEY_ID

SNAP="${REPO}-$(date -u +%Y%m%d-%H%M%S-%6N)"
aptly repo add "${REPO}" mirror/*.deb
aptly snapshot create "${SNAP}" from repo "${REPO}"
aptly publish snapshot \
  -gpg-key="${KEY_ID}" \
  -distribution="${DISTRIBUTION}" \
  -architectures="${ARCHES}" \
  "${SNAP}" \
  "${ENDPOINT}"
```

## Migrating single-arch publish to dual-arch

If your publication was initially created with only `amd64`, adding arm64
packages to the repo is not enough; recreate publication metadata once:

```bash
KEY_ID=YOUR_KEY_ID
ENDPOINT=filesystem:local:.
DISTRIBUTION=all

LATEST="$(aptly snapshot list -raw | grep '^upstream-' | sort | tail -n1)"

aptly publish drop "${DISTRIBUTION}" "${ENDPOINT}" || true

aptly publish snapshot \
  -component=main \
  -distribution="${DISTRIBUTION}" \
  -architectures="amd64,arm64" \
  -gpg-key="${KEY_ID}" \
  "${LATEST}" \
  "${ENDPOINT}"
```

## Cleanup helpers

List snapshots for repo prefix:

```bash
aptly snapshot list | grep "${REPO}-"
```

Drop older snapshots manually (example):

```bash
aptly snapshot drop "${REPO}-20260208-011500-123456"
```

Show publish tree on disk:

```bash
ls -lah /srv/www/arzaroth.com/deb/htdocs
```
