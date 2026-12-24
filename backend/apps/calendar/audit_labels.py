"""Русские подписи журнала встреч (PLAN-016, T-16011).

В журнал не попадают название, описание, место, состав участников и комментарий ответа.
"""

LABELS = {
    "calendar.event_created": "Встреча создана",
    "calendar.event_changed": "Встреча изменена",
    "calendar.event_cancelled": "Встреча отменена",
    "calendar.answer": "Ответ на приглашение",
    "calendar.meeting_state": "Состояние планёрки изменено",
    "calendar.agenda_changed": "Повестка планёрки изменена",
    "calendar.protocol_changed": "Протокол планёрки изменён",
    "calendar.task_from_agenda": "Задача из повестки создана",
    "calendar.room_created": "Переговорная создана",
    "calendar.room_updated": "Переговорная изменена",
    "calendar.room_archived": "Переговорная в архиве",
    "calendar.room_unarchived": "Переговорная возвращена",
    "calendar.public_link_created": "Публичная ссылка создана",
    "calendar.public_link_revoked": "Публичная ссылка отозвана",
    "calendar.public_booking_created": "Заявка по публичной ссылке создана",
    "calendar.external_created": "Внешний календарь подключён",
    "calendar.external_updated": "Внешний календарь изменён",
    "calendar.external_deleted": "Внешний календарь удалён",
}
FIELDS = {
    "calendar_kind": "вид календаря",
    "start_at": "начало",
    "recurrence": "повтор",
    "revision": "ревизия",
    "changed": "изменённые поля",
            "answer_count": "число ответов",
    "state": "состояние",
    "position": "порядок",
    "action": "действие",
    "done": "исполнено",
    "task_number": "номер задачи",
    "capacity": "вместимость",
    "link": "ссылка",
}
OBJECT_TYPES = {
    "calendar.event": "встреча",
    "calendar.meeting": "планёрка",
    "calendar.agenda": "пункт повестки",
    "calendar.protocol": "пункт протокола",
    "calendar.room": "переговорная",
    "calendar.public_link": "публичная ссылка",
    "calendar.booking": "заявка по ссылке",
    "calendar.external": "внешний календарь",
}


def audit_labels() -> dict:
    return {"actions": dict(LABELS), "fields": dict(FIELDS), "object_types": dict(OBJECT_TYPES), "values": {}}
