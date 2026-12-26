from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("polls", "0002_vote_question_index"), ("feedback", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="polloption",
            name="feedback_item",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name="poll_options", to="feedback.feedbackitem"),
        ),
        migrations.AddIndex(
            model_name="polloption",
            index=models.Index(fields=["feedback_item"], name="polls_option_feedback_idx"),
        ),
    ]
