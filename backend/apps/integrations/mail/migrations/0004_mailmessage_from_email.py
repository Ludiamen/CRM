from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('mail', '0003_mailmessage_subject_length'),
    ]

    operations = [
        migrations.AddField(
            model_name='mailmessage',
            name='from_email',
            field=models.CharField(blank=True, default='', max_length=254),
        ),
    ]
