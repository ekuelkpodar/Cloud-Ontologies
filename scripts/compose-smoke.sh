#!/usr/bin/env bash
# Build and start deploy/compose.yaml, check the API on loopback, then remove everything it created.
# Synthetic fixtures only; nothing outside this machine is contacted except the image and package registries.
#   scripts/compose-smoke.sh            # SQLite store
#   scripts/compose-smoke.sh postgres   # API on the compose PostgreSQL service
#   scripts/compose-smoke.sh tests      # the suite (all but the PostgreSQL lane) inside the image, without network
#   scripts/compose-smoke.sh neo4j      # the remote graph projection against the compose Neo4j service
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose -f deploy/compose.yaml)
if [ "${1:-}" = "tests" ]; then
  # The whole suite except the PostgreSQL lane, inside the shipped image: no network, read-only root, unprivileged
  # user. Tests and the files they inspect are mounted read-only; the image itself is not changed. The OPA binary for
  # the OPA tests is copied out of the pinned OPA image that compose already uses and mounted where the tests look.
  "${compose[@]}" build api
  "${compose[@]}" pull -q opa
  tools=$(mktemp -d)
  holder=$(docker create openpolicyagent/opa:1.4.2-static)
  trap 'docker rm -f "$holder" >/dev/null 2>&1 || true; rm -rf "$tools"' EXIT
  docker cp "$holder:/opa" "$tools/opa"
  chmod 755 "$tools" "$tools/opa"
  docker run --rm --network none --read-only --tmpfs /tmp -e HOME=/tmp \
    -v "$PWD/tests:/app/tests:ro" -v "$PWD/docs:/app/docs:ro" -v "$PWD/scripts:/app/scripts:ro" -v "$PWD/deploy:/app/deploy:ro" \
    -v "$tools:/app/.tools:ro" \
    -w /app ucio-local-api python -m pytest tests -m "not postgres" -p no:cacheprovider -p no:warnings -rs
  echo "compose smoke passed (tests inside the image)"
  exit 0
fi
if [ "${1:-}" = "neo4j" ]; then
  # The projection sink talks to loopback only. The check therefore runs in the shipped image inside the Neo4j
  # container's own network namespace, where Neo4j is 127.0.0.1; nothing else can reach either of them.
  compose+=(--profile neo4j)
  trap '"${compose[@]}" down -v >/dev/null 2>&1 || true' EXIT
  "${compose[@]}" build api
  "${compose[@]}" up -d neo4j
  graph=$("${compose[@]}" ps -q neo4j)
  probe=(docker run --rm --network "container:$graph" --read-only --tmpfs /tmp -e HOME=/tmp -v "$PWD/scripts:/app/scripts:ro" -w /app ucio-local-api python)
  for _ in $(seq 1 60); do
    "${probe[@]}" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7474/', timeout=3)" >/dev/null 2>&1 && break
    sleep 3
  done
  "${probe[@]}" scripts/neo4j_live_check.py http://127.0.0.1:7474
  echo "compose smoke passed (neo4j projection)"
  exit 0
fi
if [ "${1:-}" = "postgres" ]; then
  compose+=(--profile postgres)
  export ACI_DATABASE_URL="postgresql://postgres@postgres/ucio"
fi
export NO_PROXY="127.0.0.1,localhost" no_proxy="127.0.0.1,localhost"
cleanup() { "${compose[@]}" down -v >/dev/null 2>&1 || true; }
trap cleanup EXIT
"${compose[@]}" up -d --build
code=000
for _ in $(seq 1 30); do
  code=$(curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/v1/health || true)
  [ "$code" = 200 ] && break
  sleep 3
done
[ "$code" = 200 ] || { echo "API did not become healthy (last status $code)"; "${compose[@]}" logs api | tail -20; exit 1; }
auth='Authorization: Bearer demo-freight-analyst'
[ "$(curl -s -m 10 -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/v1/resources)" = 401 ] || { echo "unauthenticated read was not refused"; exit 1; }
curl -fsS -m 30 -H "$auth" 'http://127.0.0.1:8000/v1/resources?limit=1' | grep -q '"total":113' || { echo "unexpected inventory"; exit 1; }
curl -fsS -m 60 -H "$auth" 'http://127.0.0.1:8000/v1/questions/1' | grep -q '"count":4' || { echo "unexpected CQ1 answer"; exit 1; }
"${compose[@]}" exec -T api python -c "import os, urllib.request; assert os.getuid() != 0; assert urllib.request.urlopen('http://opa:8181/health', timeout=5).status == 200"
if [ "${1:-}" = "postgres" ]; then
  rows=$("${compose[@]}" exec -T postgres psql -U postgres -d ucio -tAc 'select count(*) from events')
  [ "$rows" -gt 0 ] || { echo "the API did not write to PostgreSQL"; exit 1; }
  echo "postgres: $rows events"
fi
echo "compose smoke passed (${1:-sqlite})"
