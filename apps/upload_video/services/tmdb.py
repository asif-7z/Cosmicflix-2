import hashlib
import json
import logging
import re

import requests
from django.core.files.base import ContentFile
from PIL import Image, UnidentifiedImageError
from io import BytesIO

from django.conf import settings
from django.core.cache import cache


TMDB_API_BASE = 'https://api.themoviedb.org/3'
TMDB_IMAGE_BASE = 'https://image.tmdb.org/t/p'
REQUEST_TIMEOUT_SECONDS = 15
CACHE_SECONDS = 60 * 60
MEDIA_TYPES = {'movie': 'movie', 'series': 'tv'}
logger = logging.getLogger(__name__)


class TMDBServiceError(RuntimeError):
    """Raised when TMDB cannot return usable metadata."""


def _cache_key(kind, *parts):
    material = json.dumps([kind, *parts], ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(material.encode('utf-8')).hexdigest()
    return f'cosmicflix:tmdb:{digest}'


def _request(path, params=None):
    api_key = getattr(settings, 'TMDB_API_KEY', '')
    if not api_key:
        raise TMDBServiceError('TMDB is not configured. Set TMDB_API_KEY in the server environment.')

    query = {'api_key': api_key, 'language': 'en-US'}
    query.update(params or {})
    endpoint = f'{TMDB_API_BASE}/{path.lstrip("/")}'
    try:
        response = requests.get(
            endpoint,
            params=query,
            headers={'Accept': 'application/json', 'User-Agent': 'CosmicFlix/1.0'},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except requests.Timeout as error:
        logger.warning(
            'TMDB request timed out endpoint=%s timeout_seconds=%s exception=%s',
            path, REQUEST_TIMEOUT_SECONDS, _safe_exception(error, api_key),
        )
        raise TMDBServiceError('TMDB request timed out. Please try again.') from error
    except requests.ConnectionError as error:
        logger.error(
            'TMDB connection failed endpoint=%s exception=%s',
            path, _safe_exception(error, api_key),
        )
        raise TMDBServiceError('Could not connect to TMDB. Check the server network and try again.') from error
    except requests.RequestException as error:
        status_code = error.response.status_code if error.response is not None else None
        logger.error(
            'TMDB request failed endpoint=%s status=%s exception_type=%s exception=%s',
            path, status_code, type(error).__name__, _safe_exception(error, api_key),
        )
        raise TMDBServiceError('TMDB request failed unexpectedly. Please try again.') from error

    status_code = response.status_code
    if status_code >= 400:
        logger.warning(
            'TMDB returned HTTP error endpoint=%s status=%s response_content_type=%s',
            path, status_code, response.headers.get('Content-Type', ''),
        )
        if status_code in (401, 403):
            raise TMDBServiceError('TMDB rejected the API credentials. Verify TMDB_API_KEY on the server.')
        if status_code == 429:
            raise TMDBServiceError('TMDB rate limit reached. Please wait and try again.')
        if status_code == 404:
            raise TMDBServiceError('TMDB could not find that title.')
        if status_code >= 500:
            raise TMDBServiceError('TMDB is temporarily unavailable. Please try again shortly.')
        raise TMDBServiceError(f'TMDB rejected the search request (HTTP {status_code}). Check the title and year.')

    try:
        data = response.json()
    except (requests.exceptions.JSONDecodeError, ValueError) as error:
        logger.error(
            'TMDB returned invalid JSON endpoint=%s status=%s response_content_type=%s exception_type=%s',
            path, status_code, response.headers.get('Content-Type', ''), type(error).__name__,
        )
        raise TMDBServiceError('TMDB returned an unreadable response. Please try again.') from error
    if not isinstance(data, dict):
        logger.error('TMDB returned an unexpected JSON type endpoint=%s status=%s type=%s', path, status_code, type(data).__name__)
        raise TMDBServiceError('TMDB returned an unexpected response format.')
    if data.get('success') is False:
        tmdb_status = data.get('status_code')
        logger.warning('TMDB returned an API error endpoint=%s http_status=%s tmdb_status=%s', path, status_code, tmdb_status)
        if tmdb_status in (7, 10, 16, 17, 30, 31, 32, 33, 34):
            raise TMDBServiceError('TMDB rejected the API credentials. Verify TMDB_API_KEY on the server.')
        if tmdb_status == 25:
            raise TMDBServiceError('TMDB is temporarily unavailable. Please try again shortly.')
        raise TMDBServiceError('TMDB returned an API error. Please check the search and try again.')
    return data


def _safe_exception(error, api_key):
    """Sanitize request exception text before writing it to logs."""
    message = str(error)
    if api_key:
        message = message.replace(api_key, '[redacted]')
    return re.sub(r'(?i)(api_key=)[^&\s]+', r'\1[redacted]', message)


def _image_url(path, size='w500'):
    return f'{TMDB_IMAGE_BASE}/{size}{path}' if path else ''


def download_tmdb_image(path, kind):
    """Return a validated image file from TMDB, or None if it cannot be fetched."""
    if not path or kind not in {'poster', 'backdrop'}:
        return None
    size = 'w500' if kind == 'poster' else 'w1280'
    url = _image_url(path, size)
    try:
        response = requests.get(url, headers={'Accept': 'image/*'}, timeout=REQUEST_TIMEOUT_SECONDS, stream=True)
        response.raise_for_status()
        content_type = response.headers.get('Content-Type', '').split(';', 1)[0].lower()
        if not content_type.startswith('image/'):
            logger.warning('TMDB %s image has invalid content type=%s', kind, content_type)
            return None
        data = bytearray()
        for chunk in response.iter_content(64 * 1024):
            data.extend(chunk)
            if len(data) > 15 * 1024 * 1024:
                logger.warning('TMDB %s image exceeded size limit', kind)
                return None
        try:
            with Image.open(BytesIO(data)) as image:
                image.verify()
                fmt = (image.format or '').lower()
        except (UnidentifiedImageError, OSError):
            logger.warning('TMDB %s image data was invalid', kind)
            return None
        extension = {'jpeg': 'jpg'}.get(fmt, fmt)
        if extension not in {'jpg', 'png', 'webp'}:
            return None
        return ContentFile(bytes(data), name=f'{path.rsplit("/", 1)[-1].lstrip(".")}.{extension}')
    except requests.RequestException as error:
        logger.warning('TMDB %s image download failed: %s', kind, type(error).__name__)
        return None
    finally:
        if 'response' in locals():
            response.close()


def search_titles(title, media_type, year=None):
    """Search TMDB and return normalized candidates for manual selection."""
    if media_type not in MEDIA_TYPES:
        raise TMDBServiceError('Choose movie or series as the content type.')
    title = (title or '').strip()
    if not title:
        raise TMDBServiceError('Enter a title to search.')

    params = {'query': title, 'include_adult': 'false'}
    if year:
        try:
            numeric_year = int(year)
        except (TypeError, ValueError) as error:
            raise TMDBServiceError('Enter a valid four-digit year.') from error
        if numeric_year < 1800 or numeric_year > 2200:
            raise TMDBServiceError('Enter a valid four-digit year.')
        params['primary_release_year' if media_type == 'movie' else 'first_air_date_year'] = numeric_year

    key = _cache_key('search', media_type, title.casefold(), params.get('primary_release_year'), params.get('first_air_date_year'))
    cached = cache.get(key)
    if cached is not None:
        return cached

    data = _request(f'search/{MEDIA_TYPES[media_type]}', params)
    results = []
    raw_results = data.get('results', [])
    for item in raw_results if isinstance(raw_results, list) else []:
        if not isinstance(item, dict):
            continue
        results.append({
            'id': item.get('id'),
            'media_type': media_type,
            'title': item.get('title') if media_type == 'movie' else item.get('name', ''),
            'release_date': item.get('release_date') if media_type == 'movie' else item.get('first_air_date', ''),
            'overview': item.get('overview') or '',
            'poster_url': _image_url(item.get('poster_path')),
            'backdrop_url': _image_url(item.get('backdrop_path'), 'w780'),
        })
    cache.set(key, results, CACHE_SECONDS)
    return results


def _credits(credits):
    cast_data = credits.get('cast')
    crew_data = credits.get('crew')
    cast_data = cast_data if isinstance(cast_data, list) else []
    crew_data = crew_data if isinstance(crew_data, list) else []
    cast = [
        {'name': person.get('name', ''), 'character': person.get('character', '')}
        for person in cast_data[:20]
        if isinstance(person, dict) and person.get('name')
    ]
    crew = [
        {'name': person.get('name', ''), 'job': person.get('job', '')}
        for person in crew_data
        if isinstance(person, dict) and person.get('name') and person.get('job') in {'Director', 'Executive Producer', 'Writer', 'Screenplay', 'Creator'}
    ]
    return cast, crew


def fetch_title_details(media_type, tmdb_id):
    """Fetch title facts, credits, and TV season/episode details."""
    if media_type not in MEDIA_TYPES:
        raise TMDBServiceError('Choose movie or series as the content type.')
    try:
        tmdb_id = int(tmdb_id)
        if tmdb_id <= 0:
            raise ValueError
    except (TypeError, ValueError) as error:
        raise TMDBServiceError('Invalid TMDB title selection.') from error

    key = _cache_key('details', media_type, tmdb_id)
    cached = cache.get(key)
    if cached is not None:
        return cached

    api_type = MEDIA_TYPES[media_type]
    raw = _request(f'{api_type}/{tmdb_id}', {'append_to_response': 'credits'})
    credit_data = raw.get('credits')
    cast, crew = _credits(credit_data if isinstance(credit_data, dict) else {})
    is_movie = media_type == 'movie'
    raw_genres = raw.get('genres')
    genres = [item.get('name', '') for item in raw_genres if isinstance(item, dict) and item.get('name')] if isinstance(raw_genres, list) else []
    details = {
        'tmdb_id': tmdb_id,
        'media_type': media_type,
        'title': raw.get('title') if is_movie else raw.get('name', ''),
        'overview': raw.get('overview') or '',
        'genres': genres,
        'release_date': raw.get('release_date') if is_movie else raw.get('first_air_date', ''),
        'runtime': raw.get('runtime') if is_movie else None,
        'episode_run_time': raw.get('episode_run_time') or [] if not is_movie else [],
        'original_language': raw.get('original_language') or '',
        'poster_path': raw.get('poster_path') or '',
        'poster_url': _image_url(raw.get('poster_path')),
        'backdrop_path': raw.get('backdrop_path') or '',
        'backdrop_url': _image_url(raw.get('backdrop_path'), 'w1280'),
        'cast': cast,
        'crew': crew,
        'seasons': [],
    }

    if not is_movie:
        seasons = []
        raw_seasons = raw.get('seasons', [])
        for season in raw_seasons if isinstance(raw_seasons, list) else []:
            if not isinstance(season, dict):
                continue
            season_number = season.get('season_number')
            if season_number is None or season_number == 0:
                continue
            season_data = _request(f'tv/{tmdb_id}/season/{season_number}')
            raw_episodes = season_data.get('episodes', [])
            if not isinstance(raw_episodes, list):
                raw_episodes = []
            seasons.append({
                'season_number': season_number,
                'name': season_data.get('name') or season.get('name', ''),
                'overview': season_data.get('overview') or season.get('overview', ''),
                'air_date': season_data.get('air_date') or season.get('air_date', ''),
                'episodes': [
                    {
                        'episode_number': episode.get('episode_number'),
                        'name': episode.get('name', ''),
                        'overview': episode.get('overview') or '',
                        'air_date': episode.get('air_date') or '',
                        'runtime': episode.get('runtime'),
                        'still_path': episode.get('still_path') or '',
                    }
                    for episode in raw_episodes if isinstance(episode, dict)
                ],
            })
        details['seasons'] = seasons

    cache.set(key, details, CACHE_SECONDS)
    return details
