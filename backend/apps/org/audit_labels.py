"""Подписи событий журнала оргструктуры (PLAN-002, «Где живёт код»; CONTRACT-002, §§ 5–6, дополнения 29, 62).

Регистрируется в точке ядра `audit_labels`; ядро сливает словари со своими (поздние побеждают) в одном месте,
общем для страницы `/audit/` и выгрузки CSV.
"""

ACTIONS = dict([
    ("unit.created", "Узел создан"), ("unit.updated", "Узел изменён"), ("unit.deleted", "Узел удалён"),
    ("unit.moved", "Узел перемещён"), ("unit.marks_changed", "Руководители и заместители узла изменены"),
    ("unit.roles_changed", "Роли узла изменены"),
    ("membership.added", "Сотрудник добавлен в узел"), ("membership.removed", "Сотрудник исключён из узла"),
    ("membership.transferred", "Сотрудник переведён между узлами"),
    ("user.dismissed", "Сотрудник уволен"), ("user.rehired", "Сотрудник возвращён"),
    ("photo.uploaded", "Фото загружено"), ("photo.checked", "Фото проверено"), ("photo.deleted", "Фото удалено"),
    ("staff_import.completed", "Загрузка сотрудников выполнена"),
    ("calendar.settings_changed", "Настройки календаря изменены"), ("calendar.year_loaded", "Год календаря загружен"),
    ("calendar.day_changed", "День календаря изменён"),
    ("absence.created", "Отсутствие создано"), ("absence.updated", "Отсутствие изменено"),
    ("absence.cancelled", "Отсутствие отменено"), ("absence.approved", "Отсутствие согласовано"),
    ("absence.rejected", "Отсутствие отклонено"), ("absence.migrated", "Старые отметки перенесены"),
    ("absence.purged", "Срок хранения отсутствий истёк"),
    ("report.submitted", "Рабочий отчёт сдан"), ("report.updated", "Рабочий отчёт изменён"),
    ("report.confirmed", "Рабочий отчёт подтверждён"), ("report.reopened", "Подтверждение отчёта отменено"),
    ("report.text_cleared", "Текст рабочего отчёта очищен"), ("report.purged", "Срок хранения отчётов истёк"),
    ("report.settings_changed", "Настройки рабочих отчётов изменены"),
    ("announcements.settings_changed", "Настройки автосообщений изменены"),
])
FIELDS = dict([
    ("kind", "вид"), ("description", "описание"), ("parent", "вышестоящий узел"),
    ("parent_id", "номер вышестоящего узла"), ("heads", "руководители"), ("deputies", "заместители"),
    ("unit", "узел"), ("unit_id", "номер узла"), ("mode", "режим"), ("mark", "отметка"),
    ("units", "подразделения"), ("internal_phone", "внутренний телефон"), ("workplace", "место работы"),
    ("birth_date", "дата рождения"), ("file_id", "номер файла"), ("size", "размер, байт"),
    ("content_type", "тип содержимого"), ("signature", "сигнатура"), ("files", "файлы"),
    ("file_name", "имя файла"), ("send_invites", "отправка приглашений"), ("created", "создано"),
    ("skipped", "пропущено"), ("errors", "с ошибками"), ("units_created", "создано узлов"),
    ("work_weekdays", "Рабочие дни"), ("day_start", "начало дня"), ("day_end", "конец дня"),
    ("year", "год"), ("totals", "итоги"), ("date", "дата"),
    # вложенные ключи итогов календаря (дополнение 29)
    ("holidays_on_weekdays", "праздники в будние дни"), ("moved_days_off", "перенесённые выходные"),
    ("moved_workdays", "перенесённые рабочие дни"), ("short_days", "сокращённые дни"),
    ("work_days", "рабочих дней в году"),
    ("type", "тип"), ("type_code", "код типа"), ("start_date", "начало"), ("end_date", "окончание"),
    ("state", "состояние"), ("version", "версия"), ("migrated", "перенесено"),
    ("legacy_stage", "стадия переноса"), ("count", "количество"),
    ("week_start", "начало недели"), ("week_end_exclusive", "следующий понедельник"),
    ("rating", "оценка"), ("basis", "основание получателя"),
    ("text_retention_months", "срок текста, месяцев"),
    ("history_retention_months", "срок истории, месяцев"),
    ("chat_on_hire", "чат при приёме"), ("feed_on_hire", "лента при приёме"),
    ("chat_on_dismiss", "чат при увольнении"),
])
OBJECT_TYPES = dict([("unit", "узел"), ("staff_import", "загрузка"), ("calendar", "календарь"),
                     ("absence", "отсутствие"), ("absence_type", "тип отсутствия"),
                     ("absence_settings", "настройки отсутствий"),
                     ("work_report", "рабочий отчёт"), ("report_settings", "настройки отчётов"),
                     ("announcement_settings", "настройки автосообщений")])
VALUES = {
    "kind": dict([
        ("", "обычный день"), ("department", "отдел"), ("team", "команда"), ("holiday", "праздник"), ("day_off", "перенесённый выходной"),
        ("workday", "перенесённый рабочий день"), ("short", "сокращённый день"),
    ]),
    "mode": dict([("transfer", "перевод"), ("concurrent", "совместительство")]),
    "mark": dict([("head", "руководитель"), ("deputy", "заместитель")]),
    "reason": dict([("manual", "вручную"), ("transfer", "перевод"), ("dismissal", "увольнение")]),
    "result": dict([("clean", "чисто"), ("quarantine", "карантин")]),
    "state": dict([("dismissed", "уволен"), ("pending", "на согласовании"), ("approved", "согласовано"),
                   ("rejected", "отклонено"), ("cancelled", "отменено"), ("submitted", "сдан"),
                   ("confirmed", "подтверждён")]),
    "rating": dict([("positive", "положительная"), ("negative", "отрицательная"), ("none", "без оценки")]),
    "basis": dict([("head", "руководитель"), ("deputy", "заместитель"), ("manage", "управление структурой")]),
    # дополнение 62: в событии — целые 0…6, ключи — строки
    "work_weekdays": dict([("0", "Пн"), ("1", "Вт"), ("2", "Ср"), ("3", "Чт"), ("4", "Пт"), ("5", "Сб"), ("6", "Вс")]),
}


def audit_labels() -> dict:
    """Функция точки `audit_labels`: названия событий, полей, видов объекта и значений среза."""
    return {"actions": ACTIONS, "fields": FIELDS, "object_types": OBJECT_TYPES, "values": VALUES}
