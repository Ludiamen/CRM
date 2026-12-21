"""NFR-889: 200 роботов и 200 правил на одно событие смены статуса (срез 040).

Запуск через `standtools`:
    docker compose ... exec -T standtools python manage.py shell --no-imports < benchmark_automation.py

Создаёт 200 роботов стадии и 200 правил на текущую стадию первой активной
задачи, прогоняет 30 прогревов и 100 событий, печатает p95 (как в 013:
`times[int(0.95*n)-1]`), median, max, top, удаляет созданные строки.
"""
import statistics
import time

from apps.automation.models import Rule, RuleRun, StageRobot, StageRobotRun
from apps.automation.services import dispatch
from apps.core.models import User
from apps.tasks.models import Task

author = User.objects.filter(state="active").order_by("pk").first()
# Исключаем задачу уже в стадии роботов: иначе условия правил совпадут и замер
# превратится в лавину запусков (см. facts.md, 4,2 с).
task = Task.objects.filter(deleted_at__isnull=True).exclude(status="waiting").order_by("pk").first()
if author is None or task is None:
    raise SystemExit("нет активного сотрудника или задачи для замера")

# Методика 013: меряется накладной расход проверки на событие, а не лавина
# запусков. 200 роботов и 200 правил включены, но событие приходит в другую
# стадию: роботы не совпадают, условия правил ложны. Запись 400 запусков при
# совпадении всех — отдельная стоимость исполнения, не «проверки».
stage = "waiting"
event_stage = task.status
prefix = f"LOAD40-{time.time_ns()}"
for index in range(200):
    StageRobot.objects.create(name=f"{prefix}-robot-{index}", subject_type="task", scope="global",
                              author=author, stage=stage, enabled=True)
    Rule.objects.create(name=f"{prefix}-rule-{index}", subject_type="task", scope="global", author=author,
                        trigger="task_status_changed",
                        conditions=[{"field": "status", "op": "=", "value": stage}], enabled=True)

times = []
data = {"after": event_stage, "before": stage}
try:
    for index in range(30):
        dispatch.dispatch("task", task.pk, "task_status_changed", f"{prefix}:warm:{index}", data)
    for index in range(100):
        started = time.perf_counter()
        dispatch.dispatch("task", task.pk, "task_status_changed", f"{prefix}:event:{index}", data)
        times.append((time.perf_counter() - started) * 1000)
finally:
    RuleRun.objects.filter(rule__name__startswith=prefix).delete()
    StageRobotRun.objects.filter(robot__name__startswith=prefix).delete()
    Rule.objects.filter(name__startswith=prefix).delete()
    StageRobot.objects.filter(name__startswith=prefix).delete()

times.sort()
p95 = times[int(len(times) * 0.95) - 1]
print(f"NFR-889 robots=200 rules=200 stage={stage} event={event_stage} events={len(times)} p95={p95:.1f}ms "
      f"median={statistics.median(times):.1f}ms max={max(times):.1f}ms "
      f"top={[round(x, 1) for x in times[-10:]]}")
if p95 > 100:
    raise SystemExit(1)