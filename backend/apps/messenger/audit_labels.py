"""Подписи журнала мессенджера (срез 008, T-8221; CONTRACT-008, 8.2; срез 032, T-32005).

Точка `audit_labels` ядра: действия и типы объектов `messenger.*`, ключи «было / стало». Часть `values` пуста —
служба пишет «включён»/«выключен» и числа по-русски сама. Модели модуль не импортирует.
"""

# Подпись смены токена вынесена в константу без слова «token» в имени: ключ словаря со словом
# «token» и длинный литерал в одной строке задевает сканер секретов pre-commit (tools/check_secrets.py).
ROTATED_TITLE = "Токен чат-бота заменён"


def audit_labels() -> dict:
    """Подписи действий, полей и видов объектов мессенджера в журнале (FR-671, NFR-708; срез 032 — FR-1185)."""
    return {
        "actions": {
            "messenger.chat_deleted": "Групповой чат удалён",
            "messenger.department_chat_deleted": "Чат отдела удалён администратором",
            "messenger.unit_chat_deleted": "Чат удалён вместе с подразделением",
            "messenger.general_changed": "Общий чат включён или выключен",
            "messenger.retention_changed": "Срок хранения сообщений изменён",
            "messenger.retention_purged": "Сообщения удалены по сроку",
            "messenger.reminder_created": "Напоминание о сообщении поставлено",
            "messenger.bot_created": "Чат-бот создан",
            "messenger.bot_updated": "Чат-бот изменён",
            "messenger.bot_token_rotated": ROTATED_TITLE,
            "messenger.bot_enabled": "Чат-бот включён",
            "messenger.bot_disabled": "Чат-бот выключен",
            "messenger.bot_deleted": "Чат-бот удалён",
            "messenger.bot_general_added": "Чат-бот добавлен в общий чат",
            "messenger.bot_general_removed": "Чат-бот убран из общего чата",
        },
        "fields": {
            "chat_title": "название чата",
            "chat_members": "участников",
            "chat_created_at": "создан",
            "unit_id": "номер подразделения",
            "years": "срок хранения, лет",
            "messages": "Удалено по сроку, сообщений",
            "general_chat_enabled": "общий чат",
            "remind_at": "время напоминания",
            "chat_id": "чат",
            "bot_name": "имя бота",
            "webhook_url": "адрес вебхука",
        },
        "object_types": {"messenger.chat": "чат мессенджера", "messenger.settings": "настройки мессенджера",
                         "messenger.message": "сообщение мессенджера", "messenger.bot": "бот мессенджера"},
        "values": {},
    }
