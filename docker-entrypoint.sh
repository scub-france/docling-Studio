#!/bin/sh
# Starts the Docling Studio image: nginx serves the frontend on :3000 and
# proxies /api to uvicorn, which runs in the foreground as PID 1 so that
# `docker stop` reaches it directly.
set -e

envsubst '${NGINX_MAX_BODY_SIZE}' \
    < /etc/nginx/default.template \
    > /etc/nginx/sites-enabled/default

nginx

exec uvicorn main:app --host 127.0.0.1 --port 8000
