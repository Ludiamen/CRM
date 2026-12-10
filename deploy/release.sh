#!/bin/sh
# Выпуск портала (FR-1240…FR-1242). Запускает администратор в каталоге deploy/.
# Порядок: сборка образа с тегом версии → миграции → пересоздание служб →
# перезапуск nginx → health-gate → запись в docs/ops/releases.md.
set -eu
cd "$(dirname "$0")"

TAG=${IMAGE_TAG:-$(git -C .. rev-parse --short HEAD 2>/dev/null || echo local)}
export IMAGE_TAG="$TAG"
HEALTH_URL=${NGINX_HEALTH_URL:-http://127.0.0.1:8031/health/}
JOURNAL="../docs/ops/releases.md"

record() {
    printf '| %s | `%s` | %s | %s | %s |\n' \
        "$(date '+%Y-%m-%d %H:%M:%S%z')" "$TAG" "${USER:-admin}" "$1" "$2" >> "$JOURNAL"
}

gate() {
    try=0
    while [ "$try" -lt 30 ]; do
        if curl -ksfL --max-time 3 "$HEALTH_URL" 2>/dev/null | grep -qx ok; then
            return 0
        fi
        try=$((try + 1))
        sleep 2
    done
    return 1
}

docker compose build web nginx
docker compose run --rm migrate
docker compose up -d --no-deps web web-heavy worker worker-mail worker-inbox worker-notify scheduler notify-poller
docker compose restart nginx

if gate; then
    record "выпуск" "здоров"
    echo "release: $TAG — выпуск завершён"
else
    record "выпуск" "health-gate не прошёл"
    echo "release: health-gate не прошёл, нужен откат" >&2
    exit 1
fi
