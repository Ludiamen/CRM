from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    initial = True
    dependencies = [("core", "0028_feedback_permission")]

    operations = [
        migrations.CreateModel(
            name="FeedbackItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("remark", "Замечание"), ("idea", "Предложение")], max_length=16)),
                ("title", models.CharField(max_length=200)),
                ("text", models.TextField()),
                ("status", models.CharField(choices=[("new", "Новое"), ("review", "На рассмотрении"), ("accepted", "Принято"), ("in_progress", "В работе"), ("done", "Сделано"), ("rejected", "Отклонено")], default="new", max_length=16)),
                ("release_label", models.CharField(blank=True, default="", max_length=100)),
                ("rank", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("updated_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("author", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.user")),
            ],
            options={"ordering": ("-created_at", "-id"), "default_permissions": ()},
        ),
        migrations.AddConstraint(model_name="feedbackitem", constraint=models.CheckConstraint(condition=models.Q(("kind__in", ["remark", "idea"])), name="feedback_item_kind_chk")),
        migrations.AddConstraint(model_name="feedbackitem", constraint=models.CheckConstraint(condition=models.Q(("status__in", ["new", "review", "accepted", "in_progress", "done", "rejected"])), name="feedback_item_status_chk")),
        migrations.AddIndex(model_name="feedbackitem", index=models.Index(fields=["status", "release_label", "rank", "id"], name="feedback_item_queue_idx")),
        migrations.AddIndex(model_name="feedbackitem", index=models.Index(fields=["author", "-created_at", "-id"], name="feedback_item_author_idx")),
        migrations.AddIndex(model_name="feedbackitem", index=models.Index(fields=["-created_at", "-id"], name="feedback_item_new_idx")),
        migrations.CreateModel(
            name="FeedbackLink",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("url", models.CharField(max_length=500)),
                ("label", models.CharField(blank=True, default="", max_length=200)),
                ("order", models.PositiveIntegerField(default=0)),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="links", to="feedback.feedbackitem")),
            ],
            options={"ordering": ("order", "id"), "default_permissions": ()},
        ),
        migrations.CreateModel(
            name="FeedbackAttachment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=255)),
                ("thumb", models.CharField(blank=True, default="", max_length=255)),
                ("uploaded_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("file", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.storedfile")),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="attachments", to="feedback.feedbackitem")),
                ("uploaded_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.user")),
            ],
            options={"ordering": ("id",), "default_permissions": ()},
        ),
        migrations.CreateModel(
            name="FeedbackSupport",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("item", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="supports", to="feedback.feedbackitem")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="core.user")),
            ],
            options={"default_permissions": ()},
        ),
        migrations.AddConstraint(model_name="feedbacksupport", constraint=models.UniqueConstraint(fields=("item", "user"), name="feedback_support_item_user_uniq")),
        migrations.AddIndex(model_name="feedbacksupport", index=models.Index(fields=["item", "-created_at"], name="feedback_support_item_time")),
    ]
