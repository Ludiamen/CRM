"""Выравнивание поля stage у InstructionReminder с моделью (подписи порогов)."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("instructions", "0002_initial_data")]

    operations = [
        migrations.AlterField(
            model_name="instructionreminder",
            name="stage",
            field=models.CharField(
                choices=[("d30", "30 рабочих дней"), ("d14", "14 рабочих дней"),
                         ("d7", "7 рабочих дней"), ("d3", "3 рабочих дня"),
                         ("d1", "1 рабочий день"), ("due", "день срока"),
                         ("overdue", "просрочка"), ("r3", "3 дня до отчёта"),
                         ("r1", "1 день до отчёта")],
                max_length=8, verbose_name="порог"),
        ),
    ]
