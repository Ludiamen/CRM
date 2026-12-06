"""Подписи журнала диска (SPEC-031, FR-1160)."""


def audit_labels() -> dict:
    return {
        "actions": {
            "disk.folder_created": "Папка создана",
            "disk.folder_renamed": "Папка переименована",
            "disk.folder_moved": "Папка перемещена",
            "disk.folder_deleted": "Папка перемещена в корзину",
            "disk.folder_restored": "Папка восстановлена",
            "disk.folder_destroyed": "Папка удалена навсегда",
            "disk.file_uploaded": "Файл загружен",
            "disk.file_deleted": "Файл перемещён в корзину",
            "disk.file_restored": "Файл восстановлен",
            "disk.file_destroyed": "Файл удалён навсегда",
            "disk.version_uploaded": "Загружена новая версия файла",
            "disk.version_deleted": "Версия файла удалена",
            "disk.version_restored": "Версия файла восстановлена",
            "disk.link_created": "Публичная ссылка создана",
            "disk.link_revoked": "Публичная ссылка отозвана",
            "disk.settings_changed": "Настройки диска изменены",
            "disk.trash_emptied": "Корзина очищена",
        },
        "fields": {
            "disk": "хранилище",
            "size": "размер",
            "version": "версия",
            "from": "прежняя версия",
            "copy": "копия",
            "file": "файл",
            "folder": "папка",
            "public_links": "публичные ссылки",
            "version_limit": "предел истории",
            "trash_days": "срок корзины",
            "deleted": "удалён",
        },
        "object_types": {
            "disk.folder": "Папка диска",
            "disk.file": "Файл диска",
            "disk": "Диск",
            "disk.link": "Публичная ссылка",
        },
    }