#!/usr/bin/env bash
set -euo pipefail
# Isolated CI runner only. No deployment or published ports.
prefix="ff-hardening-$$"
net="$prefix"
cleanup() {
  for svc in frontend postgres rabbitmq redis; do
    docker rm -f "$prefix-$svc" >/dev/null 2>&1 || true
  done
  docker network rm "$net" >/dev/null 2>&1 || true
}
trap cleanup EXIT
docker network create "$net" >/dev/null
wait_ready() {
  local svc="$1"
  shift
  for _ in $(seq 1 60); do
    if docker exec "$prefix-$svc" "$@" >/dev/null 2>&1; then
      echo "$svc passed non-root/read-only runtime smoke test"
      return
    fi
    if [[ "$(docker inspect -f '{{.State.Running}}' "$prefix-$svc")" != true ]]; then
      break
    fi
    sleep 2
  done
  echo "::error::$svc failed non-root/read-only readiness"
  docker inspect -f '{{.State.Status}} {{.State.ExitCode}}' "$prefix-$svc"
  return 1
}
common=(--detach --network "$net" --read-only --cap-drop ALL --security-opt no-new-privileges)
pg_credential="$(openssl rand -hex 32)"
mq_credential="$(openssl rand -hex 32)"
docker run "${common[@]}" --name "$prefix-postgres" --user 999:999 \
  --network-alias firefusion-api.firefusion.svc.cluster.local \
  --tmpfs /var/lib/postgresql:uid=999,gid=999,mode=0770 \
  --tmpfs /var/run/postgresql:uid=999,gid=999,mode=0770 \
  --tmpfs /tmp:mode=1777 \
  -e POSTGRES_PASSWORD="$pg_credential" postgres:18 >/dev/null
docker run "${common[@]}" --name "$prefix-rabbitmq" --user 999:999 \
  --tmpfs /var/lib/rabbitmq:uid=999,gid=999,mode=0770 \
  --tmpfs /var/log/rabbitmq:uid=999,gid=999,mode=0770 \
  --tmpfs /tmp:mode=1777 \
  -e RABBITMQ_DEFAULT_USER=firefusion -e RABBITMQ_DEFAULT_PASS="$mq_credential" \
  rabbitmq:4.3-rc-management >/dev/null
docker run "${common[@]}" --name "$prefix-redis" --user 999:999 \
  --tmpfs /data:uid=999,gid=999,mode=0770 --tmpfs /tmp:mode=1777 \
  redis:8.6.2 >/dev/null
wait_ready postgres pg_isready -U postgres -d postgres -h 127.0.0.1
wait_ready rabbitmq rabbitmq-diagnostics -q ping
wait_ready redis redis-cli ping
docker build -t "$prefix-frontend" -f infrastructure/docker/frontend/Dockerfile .
docker run "${common[@]}" --name "$prefix-frontend" --user 101:101 \
  --tmpfs /var/cache/nginx:uid=101,gid=101,mode=0770 \
  --tmpfs /var/run:uid=101,gid=101,mode=0770 \
  --tmpfs /tmp:mode=1777 "$prefix-frontend" >/dev/null
wait_ready frontend wget -q -O /dev/null http://127.0.0.1:8080/
