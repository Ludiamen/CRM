#!/bin/sh
# Ручной вывоз копий на сетевое хранилище (FR-1232…FR-1234, решение владельца 2026-12-10).
# Запускает администратор; автоматического таймера на боевом контуре нет.
# Перед вывозом проверяются контрольные суммы ночной копии, файлы шифруются age,
# запись атомарная. Хранение вывезенных копий — 90 дней; самая свежая копия не удаляется.
set -eu

OUT=/backups
STATUS=/backup-status
DEST=${BACKUP_EXPORT_DIR:?задайте BACKUP_EXPORT_DIR в .env}
KEY=${BACKUP_AGE_KEY_FILE:?задайте BACKUP_AGE_KEY_FILE в .env}

if [ ! -r "$KEY" ]; then
    echo "export: нет файла получателя age: $KEY" >&2
    exit 1
fi

DAY=$(date +%F)
DUMP="$OUT/crm-$DAY.dump"
PROTECTED="$OUT/protected-$DAY.tgz"
MEDIA="$OUT/media-$DAY.tgz"
CHECKSUMS="$OUT/backup-$DAY.sha256"

if [ ! -f "$DUMP" ] || [ ! -f "$PROTECTED" ] || [ ! -f "$MEDIA" ]; then
    echo "export: нет полного набора копии за $DAY" >&2
    exit 1
fi

# Контрольные суммы ночной копии: повреждённый файл не вывозим
(cd "$OUT" && sha256sum -c "$(basename "$CHECKSUMS")") > /dev/null

mkdir -p "$DEST" "$STATUS"

TMPFILES=""
cleanup() {
    for FILE in $TMPFILES; do rm -f "$FILE"; done
}
trap cleanup EXIT

for NAME in "crm-$DAY.dump" "protected-$DAY.tgz" "media-$DAY.tgz"; do
    TMP="$DEST/.$NAME.$$"
    TMPFILES="$TMPFILES $TMP"
    age -R "$KEY" -o "$TMP" "$OUT/$NAME"
    chmod 0644 "$TMP"
    mv "$TMP" "$DEST/$NAME.age"
done
if [ -f "$CHECKSUMS" ]; then
    cp -f "$CHECKSUMS" "$DEST/backup-$DAY.sha256"
fi

TMP=$(mktemp "$STATUS/.last-export.XXXXXX")
printf '{"date":"%s","source_date":"%s","encrypted":true,"files":["crm-%s.dump.age","protected-%s.tgz.age","media-%s.tgz.age"],"finished":"%s"}\n' \
    "$DAY" "$DAY" "$DAY" "$DAY" "$DAY" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$TMP"
chmod 0644 "$TMP"
mv "$TMP" "$STATUS/last-export.json"
cp -f "$STATUS/last-export.json" "$DEST/last-export.json"

# Ротация вывезенных копий: старше 90 дней, кроме самой свежей (FR-1234)
NEWEST=$(ls -1t "$DEST"/crm-*.dump.age 2>/dev/null | head -n 1 || true)
NEWEST_DATE=$(basename "${NEWEST:-none}" .dump.age)
NEWEST_DATE=${NEWEST_DATE#crm-}
for FILE in $(find "$DEST" -type f \( -name '*.age' -o -name 'backup-*.sha256' \) -mtime +90); do
    case "$FILE" in
        *"$NEWEST_DATE"*) ;;
        *) rm -f "$FILE" ;;
    esac
done