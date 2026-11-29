"""Подписи журнала задач (срез 009, T-9213; CONTRACT-009, 10.2).

Точка `audit_labels`: действия и типы объектов `tasks.*`, ключи «было/стало». `values` пуст — службы пишут значения
по-русски сами.
"""


def audit_labels() -> dict:
    """Подписи действий, полей и видов объектов задач."""
    return {
        "actions": {
            "tasks.created": "Задача создана",
            "tasks.template_created": "Шаблон задачи создан",
            "tasks.template_updated": "Шаблон задачи изменён",
            "tasks.template_deleted": "Шаблон задачи удалён",
            "tasks.template_schedule_saved": "Расписание шаблона сохранено",
            "tasks.template_schedule_paused": "Расписание шаблона приостановлено",
            "tasks.template_schedule_resumed": "Расписание шаблона возобновлено",
            "tasks.template_run_created": "Задача создана по расписанию",
            "tasks.template_run_denied": "Плановый запуск приостановлен",
            "tasks.subtask_linked": "Подзадача связана с родительской задачей",
            "tasks.checklist_created": "Чек-лист создан",
            "tasks.checklist_renamed": "Чек-лист переименован",
            "tasks.checklist_deleted": "Чек-лист удалён",
            "tasks.checklist_item_added": "Пункт чек-листа добавлен",
            "tasks.checklist_item_renamed": "Пункт чек-листа переименован",
            "tasks.checklist_item_deleted": "Пункт чек-листа удалён",
            "tasks.checklist_item_marked": "Отметка пункта чек-листа изменена",
            "tasks.changed": "Задача изменена",
            "tasks.comment_changed": "Комментарий изменён или удалён",
            "tasks.deleted": "Задача удалена",
            "tasks.reminder_set": "Напоминание поставлено",
            "tasks.reminder_failed": "Напоминание не создано",
            "tasks.retention_changed": "Срок хранения задач изменён",
            "tasks.retention_purged": "Задачи удалены по сроку",
        },
        "fields": {
            "title": "название",
            "deleted": "удалён",
            "changed_fields": "изменённые поля",
            "parent_id": "родительская задача",
            "deadline": "срок",
            "members": "состав",
            "category": "категория",
            "plan_column": "колонка плана",
            "years": "срок хранения, лет",
            "tasks": "Удалено по сроку, задач",
            "comments": "Удалено по сроку, комментариев",
            "files": "Удалено по сроку, файлов",
            "reminder": "напоминание",
            "user": "сотрудник",
            "moment": "момент",
            "task": "задача",
            "checklist_id": "чек-лист",
            "item_id": "пункт",
            "done": "выполнен",
        },
        "object_types": {
            "tasks.task": "задача",
            "tasks.template": "шаблон задачи",
            "tasks.template_schedule": "расписание шаблона",
            "tasks.template_run": "плановый запуск",
            "tasks.subtask_link": "связь подзадачи",
            "tasks.comment": "комментарий задачи",
            "tasks.settings": "настройки задач",
        },
        "values": {},
    }
