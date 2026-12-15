#!/bin/sh
# Dump periódico do Postgres em /backups, apagando os mais antigos que BACKUP_KEEP_DAYS.
set -u
KEEP="${BACKUP_KEEP_DAYS:-14}"
INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"
mkdir -p /backups
while true; do
  ts="$(date +%Y%m%d-%H%M%S)"
  if pg_dump -Fc -f "/backups/pokedex-$ts.dump.tmp"; then
    mv "/backups/pokedex-$ts.dump.tmp" "/backups/pokedex-$ts.dump"
    echo "backup ok: pokedex-$ts.dump"
  else
    rm -f "/backups/pokedex-$ts.dump.tmp"
    echo "backup FALHOU em $ts" >&2
  fi
  find /backups -name 'pokedex-*.dump' -mtime +"$KEEP" -delete
  sleep "$INTERVAL"
done
