"""Подписи журнала коллаб (SPEC-033, T-33017, FR-1198, NFR-863).

Журнал только дописывается. Код приглашения, пароль, почта гостя и текст
переписки в «было / стало» не попадают: службы пишут номера, роли и заголовки.
"""


def audit_labels() -> dict:
    return {
        "actions": {
            "collab.created": "Коллаба создана",
            "collab.renamed": "Коллаба переименована",
            "collab.deleted": "Коллаба удалена",
            "collab.member_added": "Участник добавлен",
            "collab.member_removed": "Участник исключён",
            "collab.role_changed": "Роль участника изменена",
            "collab.left": "Участник вышел из коллабы",
            "collab.invite_sent": "Приглашение гостя отправлено",
            "collab.invite_reissued": "Приглашение гостя перевыпущено",
            "collab.invite_revoked": "Приглашение гостя отозвано",
            "collab.invite_accepted": "Приглашение гостя принято",
            "collab.guest_login": "Гость вошёл в коллабу",
            "collab.guest_anonymized": "Гость обезличен",
        },
        "fields": {
            "collab": "коллаба",
            "chat": "чат",
            "disk": "диск",
            "owner": "владелец",
            "user": "участник",
            "guest": "гость",
            "role": "роль",
            "invite": "приглашение",
            "members": "состав чата",
        },
        "object_types": {
            "collab": "Коллаба",
            "collab_invite": "Приглашение в коллабу",
        },
        "values": {
            "role": {
                "owner": "владелец",
                "moderator": "модератор",
                "member": "участник",
            },
        },
    }