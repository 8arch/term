#!/bin/sh
set -eu

LAB_USER="${LAB_USER:-admin}"
LAB_PASSWORD="${LAB_PASSWORD:-}"

if [ -z "$LAB_PASSWORD" ]; then
    echo "[nginx-proxy] ERROR: LAB_PASSWORD is empty. Please set it in your .env file." >&2
    exit 1
fi

htpasswd -cbB /etc/nginx/.htpasswd "$LAB_USER" "$LAB_PASSWORD" >/dev/null 2>&1
chmod 600 /etc/nginx/.htpasswd

nginx -t
echo "[nginx-proxy] HTTP Basic Auth enabled for user '${LAB_USER}'."
exec nginx -g "daemon off;"
