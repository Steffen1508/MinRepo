#!/usr/bin/env bash
# Konsistent backup af SQLite-databasen i Docker-volumet "ai-data".
#  - sqlite3 .backup  -> snapshot selv hvis serveren skriver samtidig
#  - gzip + tidsstempel, behold de seneste KEEP kopier lokalt (kopi 2, andet medie: fx USB-disk)
#  - valgfrit offsite med restic (kopi 3), fx Backblaze B2:  RESTIC_REPOSITORY=b2:bucket:/ai  RESTIC_PASSWORD=...
set -euo pipefail
VOLUME="${VOLUME:-ai-data}"
DEST="${DEST:-/srv/backups/ai-api}"
KEEP="${KEEP:-14}"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DEST"

# Kør sqlite3 i en engangs-container der monterer volumet (værten behøver ikke sqlite3 installeret)
docker run --rm -v "$VOLUME":/data -v "$DEST":/backup alpine:3.20 sh -c \
  "apk add --no-cache sqlite >/dev/null && sqlite3 /data/ai_api.db \".backup '/backup/ai_api-$STAMP.db'\" \
   && sqlite3 /backup/ai_api-$STAMP.db 'PRAGMA integrity_check;' | grep -q ok"
gzip "$DEST/ai_api-$STAMP.db"
echo "$(date -Is) backup OK: $DEST/ai_api-$STAMP.db.gz"

# Rotation: slet alt ud over de nyeste $KEEP
ls -1t "$DEST"/ai_api-*.db.gz | tail -n +"$((KEEP + 1))" | xargs -r rm --

# Offsite
if [[ -n "${RESTIC_REPOSITORY:-}" ]]; then
  restic backup "$DEST" --tag ai-api
  restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune
fi
