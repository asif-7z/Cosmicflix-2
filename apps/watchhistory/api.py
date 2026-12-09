import math

from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from upload_video.models import video
from .models import Watch_History


def serialize_progress(history):
    position = history.position_seconds
    duration = history.duration_seconds
    if duration > 0 and position >= duration * 0.95 and position >= duration - 30:
        position = 0
    return {
        'position': position,
        'duration': duration,
        'revision': history.revision,
        'hidden': history.hidden_from_continue,
    }


class WatchProgressView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get_video(self, video_id):
        return get_object_or_404(video, pk=video_id)

    def get(self, request, video_id):
        item = self.get_video(video_id)
        history = Watch_History.objects.filter(user=request.user, video_name=item).first()
        if history is None:
            return Response({'position': 0, 'duration': 0, 'revision': 0, 'hidden': False})
        return Response(serialize_progress(history))

    def post(self, request, video_id):
        position = request.data.get('position')
        duration = request.data.get('duration')
        revision = request.data.get('revision')

        valid_numbers = (
            not isinstance(position, bool)
            and not isinstance(duration, bool)
            and isinstance(position, (int, float))
            and isinstance(duration, (int, float))
        )
        if valid_numbers:
            try:
                position = float(position)
                duration = float(duration)
                valid_numbers = math.isfinite(position) and math.isfinite(duration)
            except (OverflowError, ValueError):
                valid_numbers = False

        if (not valid_numbers or position < 0 or duration <= 0 or position > duration
                or isinstance(revision, bool) or not isinstance(revision, int)
                or revision < 0):
            return Response(
                {'error': 'Provide a valid position, duration, and revision.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        item = self.get_video(video_id)
        with transaction.atomic():
            history, _ = Watch_History.objects.get_or_create(
                user=request.user,
                video_name=item,
            )
            changed = Watch_History.objects.filter(
                pk=history.pk,
                revision=revision,
            ).update(
                position_seconds=position,
                duration_seconds=duration,
                timestamp=timezone.now(),
                revision=F('revision') + 1,
            )
            if not changed:
                history.refresh_from_db()
                return Response(
                    {'error': 'Progress changed on another device.', **serialize_progress(history)},
                    status=status.HTTP_409_CONFLICT,
                )

            history.refresh_from_db()
        return Response(serialize_progress(history))

    def delete(self, request, video_id):
        item = self.get_video(video_id)
        Watch_History.objects.filter(user=request.user, video_name=item).update(
            hidden_from_continue=True,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
