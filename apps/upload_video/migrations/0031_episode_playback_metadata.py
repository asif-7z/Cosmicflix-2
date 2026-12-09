from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('upload_video', '0030_alter_series_name_type'),
    ]

    operations = [
        migrations.AddField(
            model_name='video',
            name='season_number',
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='video',
            name='episode_number',
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='video',
            name='intro_start_seconds',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='video',
            name='intro_end_seconds',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='video',
            name='recap_start_seconds',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='video',
            name='recap_end_seconds',
            field=models.FloatField(blank=True, null=True),
        ),
    ]
