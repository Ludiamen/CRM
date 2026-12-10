#!/bin/sh
# Еженедельная проверка целостности последней копии (FR-1235): дамп читается pg_restore,
# архивы — tar. Результат — /backup-status/last-verify.json; ошибка даёт ненулевой код.
set -eu

OUT=/backups
STATUS=/backup-status
mkdir -p "$STATUS"

DAY=$(date +%F)
DUMP="$OUT/crm-$DAY.dump"
if [ ! -f "$DUMP" ]; then
    # Сегодняшней копии нет (например, проверка идёт до ночной копии) — берём последнюю
    DUMP=$(ls -1t "$OUT"/crm-*.dump 2>/dev/null | head -n 1)
fi
if [ -z "${DUMP:-}" ] || [ ! -f "$DUMP" ]; then
    echo "verify: нет ни одного дампа" >&2
    exit 1
fi
DAY=$(basename "$DUMP" .dump)
DAY=${DAY#crm-}
PROTECTED="$OUT/protected-$DAY.tgz"
MEDIA="$OUT/media-$DAY.tgz"
CHECKSUMS="$OUT/backup-$DAY.sha256"

pg_restore --list "$DUMP" > /dev/null
tar -tzf "$PROTECTED" > /dev/null
tar -tzf "$MEDIA" > /dev/null
if [ -f "$CHECKSUMS" ]; then
    (cd "$OUT" && sha256sum -c "$(basename "$CHECKSUMS")") > /dev/null
fi

TMP=$(mktemp "$STATUS/.last-verify.XXXXXX")
printf '{"date":"%s","source_date":"%s","ok":true,"result":"dump and archives readable","finished":"%s"}\n' \
    "$(date +%F)" "$DAY" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$TMP"
chmod 0644 "$TMP"
mv "$TMP" "$STATUS/last-verify.json"