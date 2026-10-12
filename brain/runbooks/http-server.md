# HTTP server configuration for APT publishing

This document provides production-ready examples for serving the Aptly publish
directory from `/srv/www/arzaroth.com/deb/htdocs`. Back to [index.md](index.md).

Goals:
- expose the Debian repo (`/dists` and `/pool`)
- avoid apt metadata hash mismatch issues
- keep package payload caching efficient

## Caddy (full site block)

```caddy
deb.arzaroth.com {
    root * /srv/www/arzaroth.com/deb/htdocs

    # APT metadata must stay coherent across requests.
    @apt_meta path /dists/*
    header @apt_meta Cache-Control "no-store, no-cache, must-revalidate, max-age=0"
    header @apt_meta Pragma "no-cache"
    header @apt_meta Expires "0"

    # Package payloads are immutable; cache aggressively.
    @apt_pool path /pool/*
    header @apt_pool Cache-Control "public, max-age=31536000, immutable"

    file_server browse
}
```

Apply and reload:

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

## Nginx (full server block)

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name deb.arzaroth.com;
    rewrite ^ https://$host$request_uri permanent;
}

server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name deb.arzaroth.com;
    http2 on;

    ssl_certificate /etc/letsencrypt/live/deb.arzaroth.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/deb.arzaroth.com/privkey.pem;

    root /srv/www/arzaroth.com/deb/htdocs;
    autoindex on;

    location /dists/ {
        add_header Cache-Control "no-store, no-cache, must-revalidate, max-age=0" always;
        add_header Pragma "no-cache" always;
        add_header Expires "0" always;
        try_files $uri =404;
    }

    location /pool/ {
        add_header Cache-Control "public, max-age=31536000, immutable" always;
        try_files $uri =404;
    }

    location / {
        try_files $uri $uri/ =404;
    }
}
```

Apply and reload:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

## Cloudflare note (if DNS proxy is enabled)

If Cloudflare proxy is enabled (orange cloud), add cache rules:
- bypass cache for `/dists/*`
- cache package payloads under `/pool/*.deb`
- bypass cache (or set very short TTL) for directory listings under `/pool/`

After changing rules, purge cached `/dists/*` files once.

Recommended rule order (top to bottom):
1. `hostname == deb.arzaroth.com` and `path starts with /dists/` -> Bypass cache
2. `hostname == deb.arzaroth.com` and `path matches /pool/*.deb` -> Eligible for cache (long TTL)
3. `hostname == deb.arzaroth.com` and `path starts with /pool/` -> Bypass cache

This keeps apt metadata coherent and package downloads fast while ensuring
directory browse pages (`/pool/`, `/pool/main/.../`) are not stale.
