"""Русские подписи журнала автоматизации (PLAN-013 T-13043; PLAN-039 T-39016)."""
LABELS = {
    "automation.rule_created": "Правило автоматизации создано",
    "automation.rule_updated": "Правило автоматизации изменено",
    "automation.rule_enabled": "Правило автоматизации включено",
    "automation.rule_disabled": "Правило автоматизации выключено",
    "automation.run": "Запуск правила автоматизации",
    "automation.action": "Действие правила автоматизации",
    "automation.action_skipped": "Действие правила пропущено",
    "automation.stage_robot_created": "Робот стадии создан",
    "automation.stage_robot_updated": "Робот стадии изменён",
    "automation.stage_robot_enabled": "Робот стадии включён",
    "automation.stage_robot_disabled": "Робот стадии выключен",
    "automation.stage_robot_run": "Запуск робота стадии",
    "automation.stage_robot_action": "Действие робота стадии",
    "automation.stage_robot_action_skipped": "Действие робота стадии пропущено",
}
FIELDS = {
    "name": "название",
    "subject_type": "субъект",
    "scope": "область",
    "stage": "стадия",
    "enabled": "включено",
    "priority": "критичность",
}
OBJECT_TYPES = {"automation.rule": "правило автоматизации",
                "automation.stage_robot": "робот стадии"}


def audit_labels() -> dict:
    return {"actions": dict(LABELS), "fields": dict(FIELDS), "object_types": dict(OBJECT_TYPES), "values": {}}
