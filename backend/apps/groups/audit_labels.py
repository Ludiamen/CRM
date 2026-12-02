"""Подписи журнала групп (срез 021, CAP-49)."""


def audit_labels() -> dict:
    return {
        "actions": {
            "groups.created": "Группа создана",
            "groups.changed": "Группа изменена",
            "groups.privacy_changed": "Конфиденциальность изменена",
            "groups.archived": "Группа в архиве",
            "groups.restored": "Группа восстановлена",
            "groups.deleted": "Группа удалена",
            "groups.member_added": "Участник добавлен",
            "groups.member_removed": "Участник исключён",
            "groups.role_changed": "Роль участника изменена",
            "groups.invited": "Приглашение отправлено",
            "groups.requested": "Заявка подана",
            "groups.request_decided": "Решение по заявке",
            "groups.owner_transferred": "Владение передано",
        },
        "fields": {
            "title": "название",
            "kind": "вид",
            "privacy": "конфиденциальность",
            "deadline": "срок",
            "role": "роль",
            "user": "сотрудник",
            "group": "группа",
            "owner": "владелец",
            "decision": "решение",
            "moderator": "модератор",
        },
        "object_types": {
            "groups.group": "группа",
            "groups.member": "участник группы",
            "groups.invite": "приглашение",
            "groups.request": "заявка",
            "groups.flow": "поток группы",
        },
        "values": {},
    }
