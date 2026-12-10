#!/bin/sh
# Откат на предыдущий образ (FR-1241, FR-1242): без отката миграций.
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
