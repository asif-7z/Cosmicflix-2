from django.db import models
from django.conf import settings
from django.db.models import Q
from upload_video.models import video


User = settings.AUTH_USER_MODEL

# Create your models here.
class Watch_History(models.Model):
    user = models.ForeignKey(User,on_delete=models.SET_NULL,null=True)
    video_name = models.ForeignKey(video,null=True,on_delete=models.SET_NULL)
    timestamp = models.DateTimeField(null=True,auto_now_add=True)
    position_seconds = models.FloatField(default=0)
    duration_seconds = models.FloatField(default=0)
    revision = models.PositiveIntegerField(default=0)
    hidden_from_continue = models.BooleanField(default=False)

    class Meta:
        indexes = [
            models.Index(fields=('user', '-timestamp'), name='watchhist_user_recent_idx'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=('user', 'video_name'),
                condition=Q(user__isnull=False, video_name__isnull=False),
                name='unique_watch_history_user_video',
            ),
        ]

    @property
    def progress_percent(self):
        if self.duration_seconds <= 0:
            return 0
        return min(100, max(0, round(self.position_seconds / self.duration_seconds * 100)))
