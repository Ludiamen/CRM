#!/bin/sh
# Откат на предыдущий образ (FR-1241, FR-1242, FR-1245): без отката миграций.
#   deploy/rollback.sh <тег>
# Миграции назад не откатываются; несовместимые изменения готовятся по схеме
# «expand/contract» (два выпуска).
set -eu
cd "$(dirname "$0")"

TAG=${1:-}
if [ -z "$TAG" ]; then
    echo "usage: rollback.sh <тег>" >&2
    exit 2
fi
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

# Гейт отката: только глубокое здоровье ядра (scope=core), 200 — годен.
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

docker compose up -d --no-deps web web-heavy worker worker-mail worker-inbox worker-notify scheduler notify-poller
docker compose restart nginx

if gate; then
    record "откат" "здоров"
    echo "rollback: $TAG — откат завершён"
else
    record "откат" "health-gate не прошёл"
    echo "rollback: health-gate не прошёл" >&2
    exit 1
fi
