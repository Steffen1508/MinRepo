#!/usr/bin/env bash
# Simulér datatab og gendan fra seneste backup. "En backup du ikke har testet, er ikke en backup."
set -euo pipefail
VOLUME="${VOLUME:-ai-data}"
DEST="${DEST:-/srv/backups/ai-api}"
LATEST="$(ls -1t "$DEST"/ai_api-*.db.gz | head -1)"
echo "Seneste backup: $LATEST"

count() { docker run --rm -v "$VOLUME":/data alpine:3.20 sh -c "apk add -q --no-cache sqlite && sqlite3 /data/ai_api.db 'select count(*) from users;'" 2>/dev/null || echo "DB mangler"; }

echo "Brugere før:  $(count)"
docker stop ai-server
docker run --rm -v "$VOLUME":/data alpine:3.20 rm -f /data/ai_api.db          # katastrofe!
echo "Brugere efter sletning: $(count)"

gunzip -c "$LATEST" > /tmp/restore.db
docker run --rm -v "$VOLUME":/data -v /tmp/restore.db:/restore.db alpine:3.20 sh -c "cp /restore.db /data/ai_api.db && chown 1000:1000 /data/ai_api.db"
docker start ai-server
echo "Brugere efter gendannelse: $(count)"
