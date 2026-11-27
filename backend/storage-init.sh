#!/bin/sh
set -eu
attempt=0
until mc alias set mri http://minio:9000 "$ROOT_USER" "$ROOT_PASSWORD" >/dev/null 2>&1; do
    attempt=$((attempt + 1))
    [ "$attempt" -lt 60 ] || exit 1
    sleep 2
done
mc mb --ignore-existing mri/mri-private
mc anonymous set none mri/mri-private
mc admin policy create mri mri-app /run/mri/storage-policy.json
mc admin user add mri "$APP_USER" "$APP_PASSWORD" >/dev/null
mc admin policy attach mri mri-app --user "$APP_USER" >/dev/null

