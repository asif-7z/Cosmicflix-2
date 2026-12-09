from django.conf import settings
from django.db import migrations, models
from django.db.models import Count, Q


def deduplicate_user_video_history(apps, schema_editor):
    WatchHistory = apps.get_model('watchhistory', 'Watch_History')
    duplicates = (
        WatchHistory.objects
        .filter(user__isnull=False, video_name__isnull=False)
        .values('user_id', 'video_name_id')
        .annotate(row_count=Count('id'))
        .filter(row_count__gt=1)
    )
    for duplicate in duplicates.iterator():
        rows = WatchHistory.objects.filter(
            user_id=duplicate['user_id'],
            video_name_id=duplicate['video_name_id'],
        ).order_by('-timestamp', '-pk')
        keep = rows.first()
        rows.exclude(pk=keep.pk).delete()


class Migration(migrations.Migration):
    dependencies = [
        ('watchhistory', '0008_alter_watch_history_video_name'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='watch_history',
            name='position_seconds',
            field=models.FloatField(default=0),
        ),
        migrations.AddField(
            model_name='watch_history',
            name='duration_seconds',
            field=models.FloatField(default=0),
        ),
        migrations.AddField(
            model_name='watch_history',
            name='revision',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='watch_history',
            name='hidden_from_continue',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(deduplicate_user_video_history, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='watch_history',
            constraint=models.UniqueConstraint(
                condition=Q(user__isnull=False, video_name__isnull=False),
                fields=('user', 'video_name'),
                name='unique_watch_history_user_video',
            ),
        ),
    ]
