#!/usr/bin/env bash
# Copia diaria de la base. Guarda 30 días. Programalo con cron (ver README).
set -euo pipefail
APP=/opt/puntos-palermo
DEST=/var/backups/puntos-palermo
mkdir -p "$DEST"
cd "$APP"
set -a; source "$APP/.env"; set +a
"$APP/.venv/bin/python" manage.py backup "$DEST/puntos-$(date +%F).db"
find "$DEST" -name 'puntos-*.db' -mtime +30 -delete
