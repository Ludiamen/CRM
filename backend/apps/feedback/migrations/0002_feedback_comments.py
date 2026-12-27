"""Комментарии к обращениям обратной связи (SPEC-046)."""
import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("feedback", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="FeedbackComment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("text", models.TextField()),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("edited_at", models.DateTimeField(blank=True, null=True)),
                ("deleted_at", models.DateTimeField(blank=True, null=True)),
                ("author", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.user")),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="comments", to="feedback.feedbackitem")),
            ],
            options={"ordering": ("created_at", "id"), "default_permissions": ()},
        ),
        migrations.AddIndex(
            model_name="feedbackcomment",
            index=models.Index(fields=["item", "created_at", "id"], name="feedback_comment_item_idx"),
        ),
    ]
