#!/bin/sh
# Резервная копия портала (NFR-08, FR-1230, FR-1231): дамп базы и архивы томов protected и media.
# Адрес базы берётся из DATABASE_MIGRATE_URL (учётная запись владельца схемы); пароль в скрипте не хранится.
# Успех подтверждается маркером /backup-status/last-backup.json: дата, три файла, размеры и sha256.
# Маркер пишется атомарно (временный файл + mv) и только после того, как все три артефакта готовы.
set -eu

DAY=$(date +%F)
OUT=/backups
STATUS=/backup-status
mkdir -p "$OUT" "$STATUS"

DUMP="crm-$DAY.dump"
PROTECTED="protected-$DAY.tgz"
MEDIA="media-$DAY.tgz"

pg_dump -Fc -d "$DATABASE_MIGRATE_URL" -f "$OUT/$DUMP"
tar -czf "$OUT/$PROTECTED" -C /data/protected .
tar -czf "$OUT/$MEDIA" -C /data/media .

# Контрольные суммы отдельным файлом: по нему проверяет целостность verify.sh и вывоз export.sh
sha256sum "$OUT/$DUMP" "$OUT/$PROTECTED" "$OUT/$MEDIA" > "$OUT/backup-$DAY.sha256"

TMP=$(mktemp "$STATUS/.last-backup.XXXXXX")
{
    printf '{"date":"%s","ok":true,"finished":"%s","files":[' "$DAY" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    first=1
    for NAME in "$DUMP" "$PROTECTED" "$MEDIA"; do
        [ "$first" -eq 1 ] || printf ','
        first=0
        printf '{"name":"%s","size":%s,"sha256":"%s"}' \
            "$NAME" "$(stat -c %s "$OUT/$NAME")" "$(sha256sum "$OUT/$NAME" | cut -d' ' -f1)"
    done
    printf ']}\n'
} > "$TMP"
chmod 0644 "$TMP"
mv "$TMP" "$STATUS/last-backup.json"

# Копии старше 14 дней стираются (локальное хранение; вывезенные — отдельно, 90 дней)
find "$OUT" -type f \( -name 'crm-*.dump' -o -name 'protected-*.tgz' -o -name 'media-*.tgz' \
    -o -name 'backup-*.sha256' \) -mtime +14 -delete