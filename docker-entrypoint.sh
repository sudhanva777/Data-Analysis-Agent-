#!/bin/sh
set -e

# Render provides PORT environment variable (e.g., 10000)
# Default to 80 for local development
PORT="${PORT:-80}"
case "$PORT" in
    *[!0-9]*|8000) echo "PORT must be numeric and differ from the internal API port." >&2; exit 1 ;;
esac
export PORT

# Create Nginx runtime directories BEFORE nginx -t
# These are lost at container startup because /tmp is a fresh tmpfs
mkdir -p /tmp/nginx/client_body \
         /tmp/nginx/proxy \
         /tmp/nginx/fastcgi \
         /tmp/nginx/uwsgi \
         /tmp/nginx/scgi

# Request bodies may contain private datasets. Restrict temp storage to workers.
chown www-data:www-data /tmp/nginx /tmp/nginx/*
chmod 700 /tmp/nginx /tmp/nginx/*

# Substitute PORT in nginx configuration
envsubst '${PORT}' < /etc/nginx/conf.d/default.conf.template > /etc/nginx/conf.d/default.conf

# Verify nginx configuration
nginx -t

# Start supervisord as root (so it can start nginx as root for port binding)
# FastAPI will run as appuser via supervisord config
exec /usr/bin/supervisord -c /etc/supervisor/conf.d/supervisord.conf
