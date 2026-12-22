#!/usr/bin/env bash
# Start a throwaway local PostgreSQL for the integration profile (no Docker needed).
# Usage: scripts/pg-local.sh start|stop   → prints ACI_TEST_POSTGRES_URL on start.
# Data lives under $ACI_PG_DIR (default: /tmp/aci-pg). Listens on 127.0.0.1 only, trust auth, no secrets.
set -euo pipefail
BIN="$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1 || true)"
[ -n "$BIN" ] || { echo "PostgreSQL binaries not found; the postgres profile is unavailable here" >&2; exit 3; }
DIR="${ACI_PG_DIR:-/tmp/aci-pg}"; PORT="${ACI_PG_PORT:-54329}"
run() { if [ "$(id -u)" = 0 ]; then su postgres -s /bin/bash -c "$*"; else bash -c "$*"; fi; }
case "${1:-start}" in
  start)
    mkdir -p "$DIR"; [ "$(id -u)" = 0 ] && chown postgres "$DIR"
    [ -f "$DIR/data/PG_VERSION" ] || run "$BIN/initdb -D $DIR/data -A trust -U aci >/dev/null"
    run "$BIN/pg_ctl -D $DIR/data status >/dev/null 2>&1" || run "$BIN/pg_ctl -D $DIR/data -o '-p $PORT -c listen_addresses=127.0.0.1 -c unix_socket_directories=$DIR' -l $DIR/log -w start >/dev/null"
    run "$BIN/psql -h 127.0.0.1 -p $PORT -U aci -d postgres -tc \"SELECT 1 FROM pg_database WHERE datname='aci_test'\" | grep -q 1 || $BIN/createdb -h 127.0.0.1 -p $PORT -U aci aci_test"
    echo "postgresql://aci@127.0.0.1:$PORT/aci_test" ;;
  stop) run "$BIN/pg_ctl -D $DIR/data -m fast -w stop >/dev/null" ;;
esac
