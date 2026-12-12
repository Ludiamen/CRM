#!/bin/sh
# Выпуск портала (FR-1240…FR-1242, FR-1245). Запускает администратор в каталоге deploy/.
# Порядок: сборка образа с тегом версии → миграции → пересоздание служб →
# перезапуск nginx → health-gate ядра → запись в docs/ops/releases.md.
set -eu
cd "$(dirname "$0")"

TAG=${IMAGE_TAG:-$(git -C .. rev-parse --short HEAD 2>/dev/null || echo local)}
export IMAGE_TAG="$TAG"
HEALTH_URL=${RELEASE_HEALTH_URL:-http://127.0.0.1:8031/health/deep/?scope=core}
GATE_SECONDS=${RELEASE_GATE_SECONDS:-60}
case "$GATE_SECONDS" in
    ''|*[!0-9]*) GATE_SECONDS=60 ;;
esac
[ "$GATE_SECONDS" -ge 1 ] || GATE_SECONDS=1
JOURNAL=${RELEASES_JOURNAL:-../docs/ops/releases.md}

record() {
    printf '| %s | `%s` | %s | %s | %s |\n' \
        "$(date '+%Y-%m-%d %H:%M:%S%z')" "$TAG" "${USER:-admin}" "$1" "$2" >> "$JOURNAL"
}

# Гейт выпуска: только глубокое здоровье ядра (scope=core), 200 — годен.
# Дедлайн по времени, чтобы общий отказ был ограничен GATE_SECONDS.
gate() {
    deadline=$(( $(date +%s) + GATE_SECONDS ))
    while :; do
        code=$(curl -ksL -o /dev/null -w '%{http_code}' --max-time 5 "$HEALTH_URL" 2>/dev/null || true)
        if [ "$code" = "200" ]; then
            return 0
        fi
        [ "$(date +%s)" -ge "$((deadline - 5))" ] && return 1
        sleep 2
    done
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
