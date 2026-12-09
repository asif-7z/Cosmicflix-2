import json
import shutil
import subprocess
import uuid
from pathlib import Path

from django.conf import settings


class EpisodeThumbnailError(RuntimeError):
    """Raised when an episode thumbnail cannot be generated."""


def _resolve_binary(configured):
    configured = str(configured)
    path = Path(configured)
    if path.is_file():
        return str(path.resolve())
    resolved = shutil.which(configured)
    if resolved:
        return resolved
    raise EpisodeThumbnailError(f'{configured} is not installed or is not on PATH.')


def _source_fingerprint(item):
    if not item.file or not item.file.name:
        raise EpisodeThumbnailError('The episode has no source video.')
    try:
        source = Path(item.file.path)
        stat = source.stat()
    except (NotImplementedError, OSError, ValueError) as error:
        raise EpisodeThumbnailError('The episode source video is unavailable locally.') from error
    if not source.is_file():
        raise EpisodeThumbnailError('The episode source video is missing.')
    return source, {
        'source_name': item.file.name,
        'source_size': stat.st_size,
        'source_mtime_ns': stat.st_mtime_ns,
    }


def _paths(item):
    directory = Path(settings.MEDIA_ROOT) / 'episode_thumbnails'
    return directory, directory / f'{item.pk}.jpg', directory / f'{item.pk}.json'


def _thumbnail_url(relative_path):
    media_url = settings.MEDIA_URL.rstrip('/')
    return f'{media_url}/{relative_path.as_posix()}'


def get_episode_thumbnail_url(item):
    """Return a valid cached thumbnail URL without running FFmpeg."""
    try:
        _, fingerprint = _source_fingerprint(item)
    except EpisodeThumbnailError:
        return None

    _, thumbnail_path, metadata_path = _paths(item)
    if not thumbnail_path.is_file() or not metadata_path.is_file():
        return None
    try:
        metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return None
    if any(metadata.get(key) != value for key, value in fingerprint.items()):
        return None
    return _thumbnail_url(Path('episode_thumbnails') / thumbnail_path.name)


def generate_episode_thumbnail(item, *, force=False):
    """Generate and cache one 16:9 JPEG frame without altering the source video."""
    source, fingerprint = _source_fingerprint(item)
    if not force:
        cached_url = get_episode_thumbnail_url(item)
        if cached_url:
            return cached_url

    ffmpeg = _resolve_binary(settings.FFMPEG_BINARY)
    ffprobe = _resolve_binary(settings.FFPROBE_BINARY)
    directory, thumbnail_path, metadata_path = _paths(item)
    directory.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    temporary_thumbnail = directory / f'.{item.pk}.{token}.tmp.jpg'
    temporary_metadata = directory / f'.{item.pk}.{token}.tmp.json'

    try:
        probe = subprocess.run(
            [
                ffprobe, '-v', 'error', '-show_entries',
                'format=duration:stream=duration', '-of', 'json', str(source),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        probe_data = json.loads(probe.stdout)
        duration = float((probe_data.get('format') or {}).get('duration') or 0)
        if duration <= 0:
            stream_durations = [
                float(stream['duration'])
                for stream in probe_data.get('streams', [])
                if stream.get('duration')
            ]
            duration = max(stream_durations, default=0)
        if duration <= 0:
            raise EpisodeThumbnailError('FFprobe could not determine the video duration.')

        timestamp = min(duration * 0.10, max(0, duration - 0.1))
        subprocess.run(
            [
                ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                '-ss', f'{timestamp:.3f}', '-i', str(source),
                '-frames:v', '1', '-vf', "scale=w='min(480,iw)':h=-2",
                '-q:v', '4', str(temporary_thumbnail),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if not temporary_thumbnail.is_file() or temporary_thumbnail.stat().st_size == 0:
            raise EpisodeThumbnailError('FFmpeg did not produce a thumbnail image.')

        temporary_metadata.write_text(json.dumps(fingerprint), encoding='utf-8')
        temporary_thumbnail.replace(thumbnail_path)
        temporary_metadata.replace(metadata_path)
    except EpisodeThumbnailError:
        raise
    except (OSError, ValueError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        raise EpisodeThumbnailError(f'Frame extraction failed for episode {item.pk}.') from error
    finally:
        temporary_thumbnail.unlink(missing_ok=True)
        temporary_metadata.unlink(missing_ok=True)

    return _thumbnail_url(Path('episode_thumbnails') / thumbnail_path.name)
