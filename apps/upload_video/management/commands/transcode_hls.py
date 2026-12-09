import json
import math
import os
import shutil
import subprocess
import tempfile
import uuid
from fractions import Fraction
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from upload_video.models import video
from upload_video.storage import PrivateSubtitleStorage


RENDITIONS = {
    360: (800_000, 1_000_000),
    480: (1_400_000, 1_700_000),
    720: (2_800_000, 3_300_000),
    1080: (5_000_000, 5_800_000),
}


def available_renditions(source_width, source_height):
    """Return non-upscaled rendition dimensions and target bitrates."""
    result = []
    for height, (bitrate, maxrate) in RENDITIONS.items():
        if height > source_height:
            continue
        width = max(2, int((source_width * height / source_height) // 2) * 2)
        result.append({
            'width': width,
            'height': height,
            'bitrate': bitrate,
            'maxrate': maxrate,
        })
    return result


def find_executable(binary):
    resolved = shutil.which(binary)
    if resolved:
        return resolved
    candidate = Path(binary)
    if candidate.is_file():
        return str(candidate.resolve())
    raise CommandError(f'Executable not found: {binary}')


class Command(BaseCommand):
    help = 'Generate optional multi-resolution HLS assets for one video.'

    def add_arguments(self, parser):
        parser.add_argument('video_id', type=int)
        parser.add_argument('--force', action='store_true', help='Regenerate existing HLS output.')
        parser.add_argument('--ffmpeg', default=settings.FFMPEG_BINARY)
        parser.add_argument('--ffprobe', default=settings.FFPROBE_BINARY)

    def handle(self, *args, **options):
        try:
            item = video.objects.get(pk=options['video_id'])
        except video.DoesNotExist as error:
            raise CommandError(f'Video {options["video_id"]} does not exist.') from error

        storage = PrivateSubtitleStorage()
        if not item.file.name:
            raise CommandError('The video has no source file.')
        try:
            source_path = Path(item.file.path)
        except (NotImplementedError, ValueError) as error:
            raise CommandError('HLS processing requires a local source file.') from error
        if not source_path.is_file():
            raise CommandError('The source video file is missing.')

        ffmpeg = find_executable(options['ffmpeg'])
        ffprobe = find_executable(options['ffprobe'])
        old_playlist = item.hls_master_playlist.name if item.hls_master_playlist else ''
        if item.hls_status == 'processing' and not options['force']:
            raise CommandError('HLS processing is already marked as running; use --force to replace it.')
        if item.hls_status == 'ready' and old_playlist and storage.exists(old_playlist) and not options['force']:
            raise CommandError('HLS output already exists; use --force to regenerate it.')

        item.hls_status = 'processing'
        item.hls_error = ''
        item.save(update_fields=['hls_status', 'hls_error'])

        staging = None
        try:
            hls_root = Path(storage.path('hls'))
            video_root = hls_root / str(item.pk)
            video_root.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(prefix='.transcode-', dir=video_root))
            probe = subprocess.run(
                [
                    ffprobe, '-v', 'error', '-show_entries',
                    'stream=codec_type,width,height,r_frame_rate', '-of', 'json',
                    str(source_path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            streams = json.loads(probe.stdout).get('streams', [])
            video_stream = next((stream for stream in streams if stream.get('codec_type') == 'video'), None)
            if not video_stream:
                raise CommandError('The source has no video stream.')
            source_width = int(video_stream.get('width') or 0)
            source_height = int(video_stream.get('height') or 0)
            if source_width <= 0 or source_height <= 0:
                raise CommandError('Could not determine the source video dimensions.')

            renditions = available_renditions(source_width, source_height)
            if not renditions:
                raise CommandError('The source is below 360p; no supported HLS rendition is available.')
            has_audio = any(stream.get('codec_type') == 'audio' for stream in streams)
            frame_rate = self._frame_rate(video_stream.get('r_frame_rate', '30/1'))
            self._run_transcode(
                ffmpeg=ffmpeg,
                source_path=source_path,
                output_dir=staging,
                renditions=renditions,
                has_audio=has_audio,
                gop=max(1, round(frame_rate * 6)),
            )

            master = staging / 'master.m3u8'
            if not master.is_file() or not all(
                (staging / f'vs{index}' / 'index.m3u8').is_file()
                for index in range(len(renditions))
            ):
                raise CommandError('FFmpeg completed without producing every expected playlist.')

            generation = uuid.uuid4().hex
            final_dir = video_root / generation
            os.replace(staging, final_dir)
            relative_master = (final_dir / 'master.m3u8').relative_to(Path(storage.location))
            variant_map = {
                str(profile['height']): {
                    'width': profile['width'],
                    'height': profile['height'],
                    'path': f'vs{index}/index.m3u8',
                }
                for index, profile in enumerate(renditions)
            }

            item.refresh_from_db()
            item.hls_master_playlist.name = relative_master.as_posix()
            item.hls_variants = variant_map
            item.hls_status = 'ready'
            item.hls_generated_at = timezone.now()
            item.hls_error = ''
            item.save(update_fields=[
                'hls_master_playlist', 'hls_variants', 'hls_status',
                'hls_generated_at', 'hls_error',
            ])
            self._remove_old_generation(storage, old_playlist, relative_master.as_posix(), video_root)
            self.stdout.write(self.style.SUCCESS(
                f'Generated HLS renditions for video {item.pk}: '
                + ', '.join(f'{profile["height"]}p' for profile in renditions)
            ))
        except Exception as error:
            if staging and staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
            item.refresh_from_db()
            old_is_available = bool(old_playlist and storage.exists(old_playlist))
            item.hls_status = 'ready' if old_is_available else 'failed'
            item.hls_error = str(error)[:4000]
            item.save(update_fields=['hls_status', 'hls_error'])
            if isinstance(error, CommandError):
                raise
            raise CommandError(f'HLS generation failed: {error}') from error

    @staticmethod
    def _frame_rate(value):
        try:
            rate = float(Fraction(value))
            return rate if math.isfinite(rate) and rate > 0 else 30.0
        except (ValueError, ZeroDivisionError, TypeError):
            return 30.0

    @staticmethod
    def _run_transcode(ffmpeg, source_path, output_dir, renditions, has_audio, gop):
        split_outputs = ''.join(f'[v{index}]' for index in range(len(renditions)))
        filter_parts = [f'[0:v:0]split={len(renditions)}{split_outputs}']
        for index, profile in enumerate(renditions):
            filter_parts.append(
                f'[v{index}]scale={profile["width"]}:{profile["height"]}[vout{index}]'
            )

        command = [
            ffmpeg, '-hide_banner', '-y', '-i', str(source_path),
            '-filter_complex', ';'.join(filter_parts),
        ]
        stream_map = []
        for index, profile in enumerate(renditions):
            command.extend(['-map', f'[vout{index}]'])
            if has_audio:
                command.extend(['-map', '0:a:0'])
                stream_map.append(f'v:{index},a:{index}')
            else:
                stream_map.append(f'v:{index}')
            command.extend([
                f'-c:v:{index}', 'libx264',
                f'-preset:v:{index}', 'veryfast',
                f'-profile:v:{index}', 'main',
                f'-pix_fmt:v:{index}', 'yuv420p',
                f'-b:v:{index}', str(profile['bitrate']),
                f'-maxrate:v:{index}', str(profile['maxrate']),
                f'-bufsize:v:{index}', str(profile['maxrate'] * 2),
                f'-g:v:{index}', str(gop),
                f'-sc_threshold:v:{index}', '0',
                f'-force_key_frames:v:{index}', 'expr:gte(t,n_forced*6)',
            ])
            if has_audio:
                command.extend([f'-c:a:{index}', 'aac', f'-b:a:{index}', '128k'])

        for index in range(len(renditions)):
            (output_dir / f'vs{index}').mkdir(parents=True, exist_ok=True)

        command.extend([
            '-f', 'hls',
            '-hls_time', '6',
            '-hls_list_size', '0',
            '-hls_playlist_type', 'vod',
            '-hls_flags', 'independent_segments',
            '-master_pl_name', 'master.m3u8',
            '-var_stream_map', ' '.join(stream_map),
            '-hls_segment_filename', str(output_dir / 'vs%v' / 'segment_%05d.ts'),
            str(output_dir / 'vs%v' / 'index.m3u8'),
        ])

        log_path = output_dir / 'ffmpeg.log'
        with log_path.open('w', encoding='utf-8') as log_file:
            result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=log_file, text=True)
        if result.returncode:
            details = log_path.read_text(encoding='utf-8', errors='replace')[-4000:]
            raise CommandError(details or f'FFmpeg exited with status {result.returncode}.')
        log_path.unlink(missing_ok=True)

    @staticmethod
    def _remove_old_generation(storage, old_playlist, new_playlist, video_root):
        if not old_playlist or old_playlist == new_playlist:
            return
        old_dir = Path(storage.path(old_playlist)).resolve().parent
        allowed_parent = video_root.resolve()
        if old_dir.parent == allowed_parent and old_dir != allowed_parent and old_dir.exists():
            shutil.rmtree(old_dir)
