from django.core.management.base import BaseCommand, CommandError

from upload_video.episode_thumbnails import (
    EpisodeThumbnailError,
    generate_episode_thumbnail,
)
from upload_video.models import video


class Command(BaseCommand):
    help = 'Generate cached preview thumbnails for series episodes.'

    def add_arguments(self, parser):
        parser.add_argument('video_id', nargs='?', type=int)
        parser.add_argument('--force', action='store_true', help='Regenerate cached thumbnails.')

    def handle(self, *args, **options):
        if options['video_id'] is not None:
            episodes = video.objects.filter(
                pk=options['video_id'], series__type='series',
            )
        else:
            episodes = video.objects.filter(series__type='series').order_by('pk')

        succeeded = 0
        failures = []
        for episode in episodes.iterator():
            try:
                thumbnail_url = generate_episode_thumbnail(episode, force=options['force'])
            except EpisodeThumbnailError as error:
                failures.append((episode.pk, str(error)))
                self.stderr.write(self.style.WARNING(f'Episode {episode.pk}: {error}'))
                continue
            succeeded += 1
            self.stdout.write(f'Episode {episode.pk}: {thumbnail_url}')

        self.stdout.write(f'Generated or reused {succeeded} episode thumbnail(s).')
        if failures:
            raise CommandError(f'{len(failures)} episode thumbnail(s) could not be generated.')
