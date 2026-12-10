#!/bin/sh
# Еженедельная проверка целостности последней копии (FR-1235): дамп читается pg_restore,
# архивы — tar, контрольные суммы сверяются. Результат пишется всегда: ok:true или ok:false
# (провал виден мониторингу сразу, а не только по устареванию маркера).
set -u

OUT=/backups
STATUS=/backup-status
mkdir -p "$STATUS"

write_marker() {
    OK=$1
    RESULT=$2
    TMP=$(mktemp "$STATUS/.last-verify.XXXXXX")
    printf '{"date":"%s","ok":%s,"result":"%s","finished":"%s"}\n' \
        "$(date +%F)" "$OK" "$RESULT" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$TMP"
    chmod 0644 "$TMP"
    mv "$TMP" "$STATUS/last-verify.json"
}

fail() {
    write_marker false "$1"
    echo "verify: $1" >&2
    exit 1
}

DAY=$(date +%F)
DUMP="$OUT/crm-$DAY.dump"
if [ ! -f "$DUMP" ]; then
    DUMP=$(ls -1t "$OUT"/crm-*.dump 2>/dev/null | head -n 1)
fi
if [ -z "${DUMP:-}" ] || [ ! -f "$DUMP" ]; then
    fail "нет ни одного дампа"
fi
DAY=$(basename "$DUMP" .dump)
DAY=${DAY#crm-}
PROTECTED="$OUT/protected-$DAY.tgz"
MEDIA="$OUT/media-$DAY.tgz"
CHECKSUMS="$OUT/backup-$DAY.sha256"

pg_restore --list "$DUMP" > /dev/null || fail "дамп не читается"
tar -tzf "$PROTECTED" > /dev/null || fail "архив protected не читается"
tar -tzf "$MEDIA" > /dev/null || fail "архив media не читается"
if [ -f "$CHECKSUMS" ]; then
    (cd "$OUT" && sha256sum -c "$(basename "$CHECKSUMS")") > /dev/null || fail "контрольные суммы не совпали"
fi

write_marker true "dump and archives readable"
