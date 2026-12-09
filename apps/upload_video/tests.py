from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from unittest.mock import patch
from pathlib import Path
import json
import tempfile
from types import SimpleNamespace

from .management.commands.transcode_hls import available_renditions
from .models import Review, Series_Name, SubtitleTrack, video
from .storage import PrivateSubtitleStorage


class MetadataServiceTests(SimpleTestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    @override_settings(TMDB_API_KEY='test-key')
    def test_tmdb_request_uses_expected_search_endpoint_and_json_headers(self):
        from .services.tmdb import _request

        response = SimpleNamespace(
            status_code=200,
            headers={'Content-Type': 'application/json'},
            json=lambda: {'results': []},
        )
        with patch('upload_video.services.tmdb.requests.get', return_value=response) as get:
            result = _request('search/movie', {'query': 'Example', 'primary_release_year': 2024})

        self.assertEqual(result, {'results': []})
        args, kwargs = get.call_args
        self.assertEqual(args[0], 'https://api.themoviedb.org/3/search/movie')
        self.assertEqual(kwargs['params']['api_key'], 'test-key')
        self.assertEqual(kwargs['params']['query'], 'Example')
        self.assertEqual(kwargs['params']['primary_release_year'], 2024)
        self.assertEqual(kwargs['headers']['Accept'], 'application/json')
        self.assertEqual(kwargs['timeout'], 15)

    @override_settings(TMDB_API_KEY='private-test-key')
    def test_tmdb_timeout_is_reported_and_logged_without_credentials(self):
        import requests
        from .services.tmdb import TMDBServiceError, _request

        with patch(
            'upload_video.services.tmdb.requests.get',
            side_effect=requests.Timeout('timed out with api_key=private-test-key'),
        ), self.assertLogs('upload_video.services.tmdb', level='WARNING') as captured:
            with self.assertRaisesRegex(TMDBServiceError, 'timed out'):
                _request('search/movie', {'query': 'Example'})

        log_output = '\n'.join(captured.output)
        self.assertIn('timed out', log_output)
        self.assertNotIn('private-test-key', log_output)

    @override_settings(TMDB_API_KEY='test-key')
    def test_tmdb_http_credentials_error_includes_status_in_log(self):
        from .services.tmdb import TMDBServiceError, _request

        response = SimpleNamespace(status_code=401, headers={'Content-Type': 'application/json'})
        with patch('upload_video.services.tmdb.requests.get', return_value=response), \
                self.assertLogs('upload_video.services.tmdb', level='WARNING') as captured:
            with self.assertRaisesRegex(TMDBServiceError, 'credentials'):
                _request('search/movie', {'query': 'Example'})

        self.assertIn('status=401', '\n'.join(captured.output))

    @override_settings(TMDB_API_KEY='test-key')
    def test_tmdb_invalid_json_is_not_reported_as_connection_failure(self):
        from .services.tmdb import TMDBServiceError, _request

        response = SimpleNamespace(
            status_code=200,
            headers={'Content-Type': 'text/html'},
            json=lambda: (_ for _ in ()).throw(ValueError('not JSON')),
        )
        with patch('upload_video.services.tmdb.requests.get', return_value=response), \
                self.assertLogs('upload_video.services.tmdb', level='ERROR') as captured:
            with self.assertRaisesRegex(TMDBServiceError, 'unreadable response'):
                _request('search/movie', {'query': 'Example'})

        self.assertIn('status=200', '\n'.join(captured.output))

    @override_settings(TMDB_API_KEY='test-key')
    def test_tmdb_movie_and_series_search_filter_year_and_cache_results(self):
        from .services.tmdb import search_titles

        payload = {'results': [{
            'id': 123,
            'title': 'Example Film',
            'release_date': '2024-05-01',
            'overview': 'A factual overview.',
            'poster_path': '/poster.jpg',
            'backdrop_path': '/backdrop.jpg',
        }]}
        with patch('upload_video.services.tmdb._request', return_value=payload) as request:
            results = search_titles('Example Film', 'movie', 2024)
            cached_results = search_titles('Example Film', 'movie', 2024)
        self.assertEqual(results[0]['title'], 'Example Film')
        self.assertEqual(results[0]['poster_url'], 'https://image.tmdb.org/t/p/w500/poster.jpg')
        self.assertEqual(cached_results, results)
        request.assert_called_once()
        self.assertEqual(request.call_args.args[1]['primary_release_year'], 2024)

        with patch('upload_video.services.tmdb._request', return_value={'results': [{
            'id': 456, 'name': 'Example Series', 'first_air_date': '2020-01-01',
        }]}) as request:
            series = search_titles('Example Series', 'series', 2020)
        self.assertEqual(series[0]['media_type'], 'series')
        self.assertEqual(request.call_args.args[1]['first_air_date_year'], 2020)

    @override_settings(TMDB_API_KEY='test-key')
    def test_tmdb_details_normalize_facts_credits_and_seasons(self):
        from .services.tmdb import fetch_title_details

        title_data = {
            'name': 'Example Series', 'overview': 'Known overview.', 'genres': [{'name': 'Drama'}],
            'first_air_date': '2020-02-03', 'original_language': 'en',
            'poster_path': '/poster.jpg', 'seasons': [{'season_number': 1, 'name': 'Season One'}],
            'credits': {
                'cast': [{'name': 'Actor', 'character': 'Lead'}],
                'crew': [{'name': 'Creator', 'job': 'Creator'}],
            },
        }
        with patch('upload_video.services.tmdb._request', side_effect=[title_data, {
            'name': 'Season One', 'episodes': [{'episode_number': 1, 'name': 'Pilot', 'runtime': 42}]
        }]):
            result = fetch_title_details('series', 987)
        self.assertEqual(result['genres'], ['Drama'])
        self.assertEqual(result['cast'][0]['name'], 'Actor')
        self.assertEqual(result['seasons'][0]['episodes'][0]['runtime'], 42)
        self.assertIsNone(result['runtime'])

    def test_enrichment_validates_json_and_rejects_invalid_model_output(self):
        from .services.enrichment import MetadataEnrichmentError, generate_enrichment, validate_enrichment

        expected = {
            'short_description': 'A tense character study.',
            'semantic_description': 'An atmospheric conflict-driven story.',
            'mood': 'Tense and reflective',
            'themes': ['identity'],
            'keywords': ['character drama'],
            'story_elements': ['personal conflict'],
            'content_tags': ['reflective'],
            'recommendation_context': ['slow-burn drama'],
        }
        with patch('ai.rag.llm.generate_text', return_value=json.dumps(expected)) as generate:
            result = generate_enrichment({'title': 'Example', 'media_type': 'movie', 'overview': 'Factual source synopsis.'})
        self.assertEqual(result, expected)
        self.assertIn('Factual source synopsis.', generate.call_args.args[0])
        self.assertNotIn('cast', result)

        with self.assertRaises(MetadataEnrichmentError):
            validate_enrichment({'short_description': 3})
        with patch('ai.rag.llm.generate_text', return_value='not json'):
            with self.assertRaises(MetadataEnrichmentError):
                generate_enrichment({'title': 'Example', 'overview': 'Overview'})


class MetadataUploadWorkflowTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username='metadata-admin', email='metadata-admin@example.test', password='test-pass',
        )
        self.client.force_login(self.admin)

    def test_tmdb_search_and_enrichment_endpoints_are_admin_only(self):
        from django.urls import reverse

        non_admin = get_user_model().objects.create_user(username='metadata-user', password='test-pass')
        self.client.force_login(non_admin)
        self.assertEqual(self.client.get(reverse('tmdb_search'), {'query': 'Title', 'type': 'movie'}).status_code, 403)
        self.assertEqual(self.client.post(reverse('tmdb_enrich'), data='{}', content_type='application/json').status_code, 403)

    def test_admin_can_search_tmdb_using_json_endpoint(self):
        from django.urls import reverse

        with patch('upload_video.views.search_titles', return_value=[{'id': 1, 'title': 'Selected Film'}]) as search:
            response = self.client.get(reverse('tmdb_search'), {'query': 'Selected Film', 'type': 'movie', 'year': '2024'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['results'][0]['title'], 'Selected Film')
        search.assert_called_once_with('Selected Film', 'movie', '2024')

    def test_tmdb_images_are_downloaded_into_model_storage_when_upload_is_saved(self):
        from io import BytesIO
        from django.core.files.base import ContentFile
        from PIL import Image

        image_buffer = BytesIO()
        Image.new('RGB', (2, 2), color=(30, 70, 100)).save(image_buffer, format='JPEG')
        image_bytes = image_buffer.getvalue()

        details = {
            'tmdb_id': 77, 'media_type': 'movie', 'title': 'Image Film',
            'overview': 'A film.', 'genres': ['Drama'], 'release_date': '2024-01-01',
            'poster_path': '/poster77.jpg', 'backdrop_path': '/backdrop77.jpg',
            'cast': [], 'crew': [], 'seasons': [],
        }
        def downloaded(path, kind):
            return ContentFile(b'valid test image bytes', name=f'{kind}-77.jpg')

        with tempfile.TemporaryDirectory(prefix='tmdb-images-') as media_root, \
                override_settings(MEDIA_ROOT=media_root), \
                patch('upload_video.views.fetch_title_details', return_value=details), \
                patch('upload_video.views.download_tmdb_image', side_effect=downloaded) as download:
            response = self.client.post('/upload/', {
                'Name': 'Image Film', 'type': 'movie', 'genre': 'Drama', 'detail': 'A film.',
                'title': 'Image Film', 'slug': 'image-film', 'content': 'A film.',
                'file': SimpleUploadedFile('movie.mp4', b'movie-bytes', content_type='video/mp4'),
                'image': SimpleUploadedFile('thumb.jpg', image_bytes, content_type='image/jpeg'),
                'tmdb_metadata': json.dumps({'media_type': 'movie', 'tmdb_id': 77}),
            })

            self.assertEqual(response.status_code, 302)
            title = Series_Name.objects.get(Name='Image Film')
            self.assertTrue(title.poster.name.startswith('posters/'))
            self.assertTrue(title.backdrop.name.startswith('backdrops/'))
            self.assertTrue(title.poster.storage.exists(title.poster.name))
            self.assertTrue(title.backdrop.storage.exists(title.backdrop.name))
            self.assertEqual(download.call_count, 2)

    def test_manual_image_uploads_override_tmdb_downloads(self):
        from io import BytesIO
        from PIL import Image

        image_buffer = BytesIO()
        Image.new('RGB', (2, 2), color=(30, 70, 100)).save(image_buffer, format='JPEG')
        image_bytes = image_buffer.getvalue()
        details = {
            'tmdb_id': 78, 'media_type': 'movie', 'title': 'Manual Film',
            'overview': 'A film.', 'genres': [], 'release_date': '',
            'poster_path': '/poster78.jpg', 'backdrop_path': '/backdrop78.jpg',
            'cast': [], 'crew': [], 'seasons': [],
        }
        with tempfile.TemporaryDirectory(prefix='tmdb-manual-images-') as media_root, \
                override_settings(MEDIA_ROOT=media_root), \
                patch('upload_video.views.fetch_title_details', return_value=details), \
                patch('upload_video.views.download_tmdb_image') as download:
            response = self.client.post('/upload/', {
                'Name': 'Manual Film', 'type': 'movie', 'genre': '', 'detail': 'A film.',
                'title': 'Manual Film', 'slug': 'manual-film', 'content': 'A film.',
                'file': SimpleUploadedFile('movie.mp4', b'movie-bytes', content_type='video/mp4'),
                'image': SimpleUploadedFile('thumb.jpg', image_bytes, content_type='image/jpeg'),
                'poster': SimpleUploadedFile('manual.jpg', image_bytes, content_type='image/jpeg'),
                'backdrop': SimpleUploadedFile('manual-wide.jpg', image_bytes, content_type='image/jpeg'),
                'tmdb_metadata': json.dumps({'media_type': 'movie', 'tmdb_id': 78}),
            })
            self.assertEqual(response.status_code, 302)
            title = Series_Name.objects.get(Name='Manual Film')
            self.assertTrue(title.poster.name.endswith('manual.jpg'))
            self.assertTrue(title.backdrop.name.endswith('manual-wide.jpg'))
            download.assert_not_called()

    def test_existing_upload_saves_server_fetched_tmdb_facts_and_edited_ai_fields(self):
        from io import BytesIO
        from PIL import Image
        from django.test import override_settings

        image_buffer = BytesIO()
        Image.new('RGB', (2, 2), color=(40, 80, 120)).save(image_buffer, format='PNG')
        image_bytes = image_buffer.getvalue()
        selected = {
            'tmdb_id': 55,
            'media_type': 'movie',
            'title': 'Verified Film',
            'overview': 'Verified TMDB overview.',
            'genres': ['Drama'],
            'release_date': '2024-01-02',
            'cast': [{'name': 'Factual Actor', 'character': 'Lead'}],
            'crew': [],
            'seasons': [],
        }
        with tempfile.TemporaryDirectory(prefix='metadata-upload-') as media_root, \
                override_settings(MEDIA_ROOT=media_root), \
                patch('upload_video.views.fetch_title_details', return_value=selected) as fetch_details:
            response = self.client.post('/upload/', {
                'Name': 'Verified Film',
                'type': 'movie',
                'genre': 'Drama',
                'detail': 'Verified TMDB overview.',
                'title': 'Verified Film',
                'slug': 'verified-film',
                'content': 'Verified TMDB overview.',
                'file': SimpleUploadedFile('movie.mp4', b'movie-bytes', content_type='video/mp4'),
                'image': SimpleUploadedFile('thumbnail.png', image_bytes, content_type='image/png'),
                'poster': SimpleUploadedFile('poster.png', image_bytes, content_type='image/png'),
                'tmdb_metadata': json.dumps({'media_type': 'movie', 'tmdb_id': 55, 'title': 'Forged Client Title'}),
                'ai_short_description': 'Edited semantic line.',
                'ai_themes': 'resilience, identity',
            })
        self.assertEqual(response.status_code, 302)
        target = Series_Name.objects.get(Name='Verified Film')
        self.assertEqual(target.metadata['tmdb']['title'], 'Verified Film')
        self.assertEqual(target.metadata['ai']['short_description'], 'Edited semantic line.')
        self.assertEqual(target.metadata['ai']['themes'], ['resilience', 'identity'])
        fetch_details.assert_called_once_with('movie', 55)


class MetadataIndexingTests(TestCase):
    def setUp(self):
        self.series = Series_Name.objects.create(
            Name='Indexed Story',
            genre='Drama',
            detail='Official synopsis.',
            type='series',
            metadata={
                'tmdb': {'tmdb_id': 444, 'cast': [{'name': 'Factual Actor'}]},
                'ai': {
                    'short_description': 'An interpretive summary.',
                    'semantic_description': 'A reflective character journey.',
                    'mood': 'Reflective',
                    'themes': ['identity', 'belonging'],
                    'keywords': ['found family'],
                    'story_elements': ['personal discovery'],
                    'content_tags': ['emotional'],
                    'recommendation_context': ['character-led drama'],
                },
            },
        )

    def test_extractor_preserves_document_schema_and_adds_approved_enrichment_text(self):
        from ai.rag import extract_data

        with tempfile.TemporaryDirectory(prefix='cosmicflix-extract-') as temp_root:
            output_file = Path(temp_root) / 'movies.json'
            with patch.object(extract_data, 'OUTPUT_DIR', Path(temp_root)), \
                    patch.object(extract_data, 'OUTPUT_FILE', output_file):
                extract_data.extract_movies()
            document = json.loads(output_file.read_text(encoding='utf-8'))[0]

        self.assertEqual(document['id'], self.series.pk)
        self.assertEqual(document['title'], 'Indexed Story')
        self.assertIn('description', document)
        self.assertIn('videos', document)
        self.assertIn('metadata', document)
        self.assertIn('identity', document['text'])
        self.assertIn('character-led drama', document['text'])
        self.assertNotIn('Factual Actor', document['text'])

    def test_existing_faiss_builder_uses_same_embedding_model_and_document_ids(self):
        from ai.rag import build_index
        import numpy as np

        document = {
            'id': self.series.pk,
            'title': 'Indexed Story',
            'type': 'series',
            'genre': 'Drama',
            'description': 'Official synopsis.',
            'videos': [],
            'metadata': self.series.metadata,
            'text': 'Official synopsis. Reflective character journey. identity',
        }
        with tempfile.TemporaryDirectory(prefix='cosmicflix-faiss-') as temp_root:
            root = Path(temp_root)
            data_file = root / 'movies.json'
            data_file.write_text(json.dumps([document]), encoding='utf-8')
            metadata_file = root / 'metadata.json'
            index_file = root / 'faiss.index'
            captured = {}

            class FakeIndex:
                def __init__(self, dimension):
                    captured['dimension'] = dimension
                    self.ntotal = 0

                def add(self, embeddings):
                    captured['embeddings'] = embeddings
                    self.ntotal = len(embeddings)

            encoder = SimpleNamespace(encode=lambda texts, **kwargs: np.ones((len(texts), 384), dtype='float32'))
            with patch.object(build_index, 'DATA_FILE', data_file), \
                    patch.object(build_index, 'INDEX_DIR', root), \
                    patch.object(build_index, 'INDEX_FILE', index_file), \
                    patch.object(build_index, 'METADATA_FILE', metadata_file), \
                    patch.object(build_index, 'SentenceTransformer', return_value=encoder) as model_factory, \
                    patch.object(build_index.faiss, 'IndexFlatIP', side_effect=FakeIndex), \
                    patch.object(build_index.faiss, 'write_index', side_effect=lambda index, path: Path(path).write_bytes(b'index')):
                build_index.build_index()

            self.assertEqual(model_factory.call_args.args[0], 'sentence-transformers/all-MiniLM-L6-v2')
            self.assertEqual(captured['dimension'], 384)
            self.assertEqual(json.loads(metadata_file.read_text(encoding='utf-8'))[0]['id'], self.series.pk)
            self.assertEqual(captured['embeddings'].dtype, np.float32)

    def test_runtime_reloads_cached_faiss_search_when_index_artifact_changes(self):
        from ai.rag import runtime

        with tempfile.TemporaryDirectory(prefix='cosmicflix-runtime-') as temp_root:
            index_file = Path(temp_root) / 'faiss.index'
            metadata_file = Path(temp_root) / 'metadata.json'
            index_file.write_bytes(b'index-one')
            metadata_file.write_text('[]', encoding='utf-8')
            engine_one = object()
            engine_two = object()
            runtime.get_search_engine.cache_clear()
            with patch.object(runtime, 'INDEX_FILE', index_file), \
                    patch.object(runtime, 'METADATA_FILE', metadata_file), \
                    patch.object(runtime, 'CosmicFlixSearch', side_effect=[engine_one, engine_two]) as constructor:
                self.assertIs(runtime.get_search_engine(), engine_one)
                self.assertIs(runtime.get_search_engine(), engine_one)
                index_file.write_bytes(b'index-two-is-newer')
                self.assertIs(runtime.get_search_engine(), engine_two)
                self.assertEqual(constructor.call_count, 2)
            runtime.get_search_engine.cache_clear()


class EpisodeThumbnailServiceTests(SimpleTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix='episode-thumbnails-')
        self.addCleanup(self.temp_dir.cleanup)
        self.media_root = Path(self.temp_dir.name) / 'media'
        self.source = Path(self.temp_dir.name) / 'episode.mp4'
        self.source.write_bytes(b'video-source')
        self.item = SimpleNamespace(
            pk=71,
            file=SimpleNamespace(name='video/episode.mp4', path=str(self.source)),
        )

    @override_settings(FFMPEG_BINARY='ffmpeg', FFPROBE_BINARY='ffprobe')
    def test_extracts_frame_at_ten_percent_and_reuses_cached_thumbnail(self):
        from .episode_thumbnails import generate_episode_thumbnail, get_episode_thumbnail_url

        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if command[0] == 'ffprobe-bin':
                return SimpleNamespace(stdout='{"format":{"duration":"100"},"streams":[]}')
            Path(command[-1]).write_bytes(b'jpeg-frame')
            return SimpleNamespace(stdout='')

        with override_settings(MEDIA_ROOT=self.media_root), \
                patch('upload_video.episode_thumbnails.shutil.which', side_effect=lambda name: f'{name}-bin'), \
                patch('upload_video.episode_thumbnails.subprocess.run', side_effect=fake_run) as run:
            url = generate_episode_thumbnail(self.item)
            self.assertEqual(url, '/media/episode_thumbnails/71.jpg')
            self.assertEqual(calls[1][calls[1].index('-ss') + 1], '10.000')
            self.assertEqual(get_episode_thumbnail_url(self.item), url)
            run.reset_mock()
            self.assertEqual(generate_episode_thumbnail(self.item), url)
            run.assert_not_called()

            self.source.write_bytes(b'changed-video-source')
            generate_episode_thumbnail(self.item)
            self.assertEqual(run.call_count, 2)

    def test_missing_source_returns_no_cached_thumbnail_and_generation_fails_safely(self):
        from .episode_thumbnails import EpisodeThumbnailError, generate_episode_thumbnail, get_episode_thumbnail_url

        self.source.unlink()
        with override_settings(MEDIA_ROOT=self.media_root):
            self.assertIsNone(get_episode_thumbnail_url(self.item))
            with self.assertRaises(EpisodeThumbnailError):
                generate_episode_thumbnail(self.item)

    @override_settings(FFMPEG_BINARY='ffmpeg', FFPROBE_BINARY='ffprobe')
    def test_unavailable_ffmpeg_is_reported_for_callers_to_fallback(self):
        from .episode_thumbnails import EpisodeThumbnailError, generate_episode_thumbnail

        with override_settings(MEDIA_ROOT=self.media_root), \
                patch('upload_video.episode_thumbnails.shutil.which', return_value=None):
            with self.assertRaises(EpisodeThumbnailError):
                generate_episode_thumbnail(self.item)


class EpisodeNavigationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='episode-viewer', password='test-pass')
        self.series = Series_Name.objects.create(
            Name='Ordered Series',
            poster='images/ordered-series.jpg',
            genre='Drama,Action',
            type='series',
        )
        self.client.force_login(self.user)

    def create_episode(self, title, slug, season, episode):
        return video.objects.create(
            series=self.series,
            title=title,
            slug=slug,
            file=f'video/{slug}.mp4',
            image=f'images/{slug}.jpg',
            content='Episode description',
            season_number=season,
            episode_number=episode,
        )

    def test_episode_list_and_next_episode_use_season_episode_order(self):
        from watchhistory.models import Watch_History

        third = self.create_episode('Episode Three', 'episode-three', 1, 3)
        first = self.create_episode('Episode One', 'episode-one', 1, 1)
        second = self.create_episode('Episode Two', 'episode-two', 1, 2)
        Watch_History.objects.create(
            user=self.user,
            video_name=second,
            position_seconds=60,
            duration_seconds=120,
        )

        response = self.client.get('/play/episode-one/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual([episode.pk for episode in response.context['list']], [first.pk, second.pk, third.pk])
        self.assertEqual(response.context['next_episode'].pk, second.pk)
        self.assertContains(response, 'class="item-li has-episodes"')
        self.assertContains(response, f'href="/play/{first.slug}/" class="episode-link" aria-current="page"')
        self.assertContains(response, f'href="/play/{second.slug}/" class="episode-link"')
        self.assertContains(response, 'class="episode-card active"')
        self.assertContains(response, 'episode-one.jpg')
        self.assertContains(response, 'episode-two.jpg')
        self.assertContains(response, 'class="episode-playing">Playing</span>')
        self.assertContains(response, '2:00')
        self.assertContains(response, 'aria-valuenow="50"')
        self.assertContains(response, 'Season 1')
        self.assertContains(response, 'Episode 1')
        rendered = response.content.decode()
        self.assertLess(rendered.index('Episodes'), rendered.index('More like this'))
        self.assertLess(rendered.index('More like this'), rendered.index('</aside>'))
        self.assertNotContains(response, 'Most Watched')

        switched_episode = self.client.get('/play/episode-two/')
        self.assertContains(switched_episode, 'href="/play/episode-two/" class="episode-link" aria-current="page"')

    def test_movie_player_keeps_movie_layout_without_episode_panel(self):
        movie_series = Series_Name.objects.create(
            Name='Layout Movie',
            poster='images/layout-movie.jpg',
            genre='Drama',
            type='movie',
        )
        movie = video.objects.create(
            series=movie_series,
            title='Layout Movie',
            slug='layout-movie',
            file='video/layout-movie.mp4',
            content='Movie description',
        )

        response = self.client.get(f'/play/{movie.slug}/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="item-li"')
        self.assertNotContains(response, 'has-episodes')
        self.assertNotContains(response, 'class="item-list"')
        self.assertContains(response, 'Up next')
        self.assertNotContains(response, 'More like this')
        self.assertNotContains(response, 'Most Watched')

    def test_final_episode_has_no_next_episode(self):
        self.create_episode('Episode One', 'episode-one', 1, 1)
        final = self.create_episode('Episode Two', 'episode-two', 1, 2)

        response = self.client.get(f'/play/{final.slug}/')

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['next_episode'])
        self.assertNotContains(response, 'cf-next')

    def test_skip_markers_require_valid_complete_ranges(self):
        item = video(intro_start_seconds=10, intro_end_seconds=None)

        with self.assertRaises(ValidationError):
            item.clean()

    def test_subtitle_tracks_render_in_settings_only_when_present(self):
        episode = self.create_episode('Episode One', 'episode-one', 1, 1)
        response_without_subtitles = self.client.get('/play/episode-one/')
        self.assertNotContains(response_without_subtitles, 'id="cf-subtitles"')

        default_track = SubtitleTrack.objects.create(
            video=episode,
            file='subtitles/english.vtt',
            language_code='en',
            label='English',
            is_default=True,
        )
        SubtitleTrack.objects.create(
            video=episode,
            file='subtitles/french.vtt',
            language_code='fr',
            label='Français',
        )

        response = self.client.get('/play/episode-one/')

        self.assertContains(response, 'id="cf-subtitles"')
        self.assertContains(response, 'English')
        self.assertContains(response, 'Français')
        self.assertContains(response, f'data-subtitle-id="{default_track.pk}"')
        self.assertContains(response, f'/private-subtitles/{default_track.pk}/')

    def test_only_one_default_subtitle_can_be_selected_per_video(self):
        episode = self.create_episode('Episode One', 'episode-one', 1, 1)
        SubtitleTrack.objects.create(
            video=episode,
            file='subtitles/english.vtt',
            language_code='en',
            is_default=True,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                SubtitleTrack.objects.create(
                    video=episode,
                    file='subtitles/french.vtt',
                    language_code='fr',
                    is_default=True,
                )

    def test_subtitle_files_are_not_exposed_as_media_urls(self):
        track = SubtitleTrack(
            video=self.create_episode('Episode One', 'episode-one', 1, 1),
            file='subtitles/english.vtt',
            language_code='en',
        )

        with self.assertRaises(ValueError):
            _ = track.file.url

    def test_subtitle_delivery_requires_login_and_serves_vtt_to_authenticated_users(self):
        track = SubtitleTrack.objects.create(
            video=self.create_episode('Episode One', 'episode-one', 1, 1),
            file='subtitles/english.vtt',
            language_code='en',
            label='English',
        )
        url = reverse('subtitle_file', kwargs={'track_id': track.pk})
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

        self.client.force_login(self.user)
        with patch.object(FileSystemStorage, '_open', return_value=ContentFile(b'WEBVTT\n\n')):
            response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/vtt; charset=utf-8')
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(b''.join(response.streaming_content), b'WEBVTT\n\n')

    def test_hls_renditions_never_upscale_and_follow_available_heights(self):
        profiles = available_renditions(1280, 720)

        self.assertEqual([profile['height'] for profile in profiles], [360, 480, 720])
        self.assertEqual(profiles[-1]['width'], 1280)
        self.assertEqual(available_renditions(640, 240), [])

    def test_private_hls_playlists_rewrite_variant_and_segment_urls(self):
        episode = self.create_episode('Episode One', 'episode-one', 1, 1)
        storage = PrivateSubtitleStorage()
        video_root = Path(storage.path(f'hls/{episode.pk}'))
        video_root.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix='test-hls-', dir=video_root) as temp_root:
            generation = Path(temp_root)
            (generation / 'vs0').mkdir()
            (generation / 'master.m3u8').write_text(
                '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360\nvs0/index.m3u8\n',
                encoding='utf-8',
            )
            (generation / 'vs0' / 'index.m3u8').write_text(
                '#EXTM3U\n#EXTINF:6.0,\nsegment_00000.ts\n#EXT-X-ENDLIST\n',
                encoding='utf-8',
            )
            (generation / 'vs0' / 'segment_00000.ts').write_bytes(b'test-segment')

            relative_generation = generation.relative_to(Path(storage.location)).as_posix()
            episode.hls_master_playlist.name = f'{relative_generation}/master.m3u8'
            episode.hls_variants = {
                '360': {'height': 360, 'width': 640, 'path': 'vs0/index.m3u8'}
            }
            episode.hls_status = 'ready'
            episode.save(update_fields=['hls_master_playlist', 'hls_variants', 'hls_status'])

            page = self.client.get('/play/episode-one/')
            self.assertContains(page, 'id="cf-quality"')
            self.assertContains(page, '360p')

            master_url = reverse(
                'hls_asset',
                kwargs={'video_id': episode.pk, 'asset_path': 'master.m3u8'},
            )
            self.client.logout()
            self.assertEqual(self.client.get(master_url).status_code, 302)
            self.client.force_login(self.user)
            master_response = self.client.get(master_url)
            variant_url = reverse(
                'hls_asset',
                kwargs={'video_id': episode.pk, 'asset_path': 'vs0/index.m3u8'},
            )
            self.assertIn(variant_url, master_response.content.decode())

            variant_response = self.client.get(variant_url)
            segment_url = reverse(
                'hls_asset',
                kwargs={'video_id': episode.pk, 'asset_path': 'vs0/segment_00000.ts'},
            )
            self.assertIn(segment_url, variant_response.content.decode())
            segment_response = self.client.get(segment_url)
            self.assertEqual(segment_response['Content-Type'], 'video/mp2t')
            self.assertEqual(b''.join(segment_response.streaming_content), b'test-segment')


class ReviewFeatureTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='reviewer', password='test-pass')
        self.other_user = get_user_model().objects.create_user(username='other-reviewer', password='test-pass')
        self.movie = Series_Name.objects.create(Name='Review Movie', genre='Drama', type='movie')
        self.series = Series_Name.objects.create(Name='Review Series', genre='Drama', type='series')
        self.episode_one = self.create_episode('Review Series Episode One', 'review-episode-one', 1)
        self.episode_two = self.create_episode('Review Series Episode Two', 'review-episode-two', 2)
        self.movie_video = video.objects.create(
            series=self.movie,
            title='Review Movie',
            slug='review-movie',
            file='video/review-movie.mp4',
            image='images/review-movie.jpg',
            content='Movie content',
        )
        self.client.force_login(self.user)

    def create_episode(self, title, slug, number):
        return video.objects.create(
            series=self.series,
            title=title,
            slug=slug,
            file=f'video/{slug}.mp4',
            image=f'images/{slug}.jpg',
            content='Episode content',
            season_number=1,
            episode_number=number,
        )

    def submit_url(self, target):
        return reverse('review_submit', kwargs={'target_id': target.pk})

    def test_user_can_create_then_update_a_single_review_for_title(self):
        response = self.client.post(
            self.submit_url(self.movie),
            {'rating': '4', 'comment': 'Good movie', 'next': '/play/review-movie/'},
        )
        self.assertEqual(response.status_code, 302)
        review = Review.objects.get(target=self.movie, user=self.user)

        self.client.post(
            self.submit_url(self.movie),
            {'rating': '5', 'comment': 'Excellent on rewatch', 'next': '/play/review-movie/'},
        )
        review.refresh_from_db()
        self.assertEqual(Review.objects.filter(target=self.movie, user=self.user).count(), 1)
        self.assertEqual((review.rating, review.comment), (5, 'Excellent on rewatch'))

    def test_database_prevents_duplicate_reviews_for_same_user_and_title(self):
        Review.objects.create(target=self.movie, user=self.user, rating=3, comment='First')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Review.objects.create(target=self.movie, user=self.user, rating=4, comment='Duplicate')

    def test_rating_validation_rejects_values_outside_one_to_five(self):
        from .review_forms import ReviewForm

        for rating in ('0', '6'):
            with self.subTest(rating=rating):
                form = ReviewForm(data={'rating': rating, 'comment': 'Invalid rating'})
                self.assertFalse(form.is_valid())
                self.assertIn('rating', form.errors)

    def test_reviews_require_login_and_users_cannot_delete_another_users_review(self):
        review = Review.objects.create(target=self.movie, user=self.user, rating=4, comment='Owner review')
        self.client.logout()
        anonymous_response = self.client.post(
            self.submit_url(self.movie), {'rating': 5, 'comment': 'Anonymous', 'next': '/'}
        )
        self.assertEqual(anonymous_response.status_code, 302)

        self.client.force_login(self.other_user)
        denied = self.client.post(
            reverse('review_delete', kwargs={'review_id': review.pk}), {'next': '/play/review-movie/'}
        )
        self.assertEqual(denied.status_code, 404)
        review.refresh_from_db()
        self.assertEqual(review.comment, 'Owner review')

    def test_series_playback_shares_reviews_across_all_episodes_and_shows_database_average(self):
        Review.objects.create(target=self.series, user=self.user, rating=5, comment='Excellent series')
        Review.objects.create(target=self.series, user=self.other_user, rating=3, comment='Good series')

        response = self.client.get(f'/play/{self.episode_two.slug}/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['review_target'].pk, self.series.pk)
        self.assertEqual(response.context['review_count'], 2)
        self.assertEqual(response.context['review_average'], 4)
        self.assertContains(response, 'Ratings &amp; Reviews')
        self.assertContains(response, 'Excellent series')
        self.assertContains(response, 'Good series')
        self.assertNotContains(response, 'Comment Section')

    def test_movie_reviews_are_attached_to_movie_title_not_video(self):
        Review.objects.create(target=self.movie, user=self.user, rating=4, comment='Movie review')

        response = self.client.get(f'/play/{self.movie_video.slug}/')

        self.assertEqual(response.context['review_target'].pk, self.movie.pk)
        self.assertEqual(response.context['review_count'], 1)
        self.assertContains(response, 'Movie review')
        self.assertNotContains(response, 'Comment Section')

    def test_review_delete_is_post_only_and_owner_can_delete(self):
        review = Review.objects.create(target=self.movie, user=self.user, rating=4, comment='To delete')
        delete_url = reverse('review_delete', kwargs={'review_id': review.pk})
        self.assertEqual(self.client.get(delete_url).status_code, 405)
        response = self.client.post(delete_url, {'next': '/play/review-movie/'})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Review.objects.filter(pk=review.pk).exists())


class BrowseEpisodesPageTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='browse-viewer', password='test-pass')
        self.series = Series_Name.objects.create(
            Name='Browse Series',
            poster='images/browse-series.jpg',
            genre='Sci-Fi,Adventure',
            detail='A story across several seasons.',
            type='series',
        )
        self.episode_one = self.create_episode('First Signal', 'browse-first-signal', 1, 1)
        self.episode_two = self.create_episode('Second Signal', 'browse-second-signal', 1, 2)
        self.episode_three = self.create_episode('New Season', 'browse-new-season', 2, 1)

    def create_episode(self, title, slug, season, number):
        return video.objects.create(
            series=self.series,
            title=title,
            slug=slug,
            file=f'video/{slug}.mp4',
            image=f'images/{slug}.jpg',
            content=f'{title} story description.',
            season_number=season,
            episode_number=number,
        )

    def browse_url(self, query=''):
        return f'/{self.series.Name}/detail/episodes/{query}'

    def test_browse_page_renders_cinematic_series_and_episode_cards(self):
        with patch('upload_video.views.get_episode_thumbnail_url', return_value='/media/episode_thumbnails/cached.jpg'):
            response = self.client.get(self.browse_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Browse Series')
        self.assertContains(response, 'Sci-Fi,Adventure')
        self.assertContains(response, 'Watch Series')
        self.assertContains(response, '/media/episode_thumbnails/cached.jpg')
        self.assertContains(response, 'First Signal story description.')
        self.assertEqual(response.context['episode_count'], 3)

    def test_season_filter_and_episode_play_urls_are_preserved(self):
        response = self.client.get(self.browse_url('?season=2'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item.pk for item in response.context['list']], [self.episode_three.pk])
        self.assertContains(response, f'href="{self.episode_three.get_url()}"')
        self.assertNotContains(response, self.episode_one.title)
        self.assertContains(response, 'Season 2')

    def test_partially_watched_episode_is_resume_target_and_cached_thumbnails_are_reused(self):
        from watchhistory.models import Watch_History

        self.client.force_login(self.user)
        Watch_History.objects.create(
            user=self.user,
            video_name=self.episode_two,
            position_seconds=40,
            duration_seconds=100,
        )
        with patch('upload_video.views.get_episode_thumbnail_url', return_value='/media/episode_thumbnails/cached.jpg'), \
                patch('upload_video.views.generate_episode_thumbnail') as generate:
            response = self.client.get(self.browse_url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['continue_episode'].pk, self.episode_two.pk)
        episode = next(item for item in response.context['list'] if item.pk == self.episode_two.pk)
        self.assertEqual(episode.progress_percent, 40)
        self.assertEqual(episode.duration_label, '1:40')
        self.assertContains(response, 'Continue Watching')
        self.assertContains(response, '40% watched')
        generate.assert_not_called()

class HomepageDashboardTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='dashboard-viewer', password='test-pass', first_name='Cosmic'
        )

    def create_title(self, name, title_type, slug):
        series = Series_Name.objects.create(
            Name=name,
            genre='Drama, Adventure',
            type=title_type,
            detail=f'{name} story summary',
        )
        item = video.objects.create(
            series=series,
            title=name,
            slug=slug,
            file=f'video/{slug}.mp4',
            image=f'images/{slug}.jpg',
            content=f'{name} video',
        )
        return series, item

    def test_guest_homepage_shows_database_movies_series_and_navigation(self):
        movie_series, _ = self.create_title('Featured Movie', 'movie', 'featured-movie')
        tv_series, episode = self.create_title('Featured Series', 'series', 'featured-series')

        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Popular Movies')
        self.assertContains(response, 'TV Series')
        self.assertContains(response, 'Featured Movie')
        self.assertContains(response, 'Featured Series')
        self.assertContains(response, 'Most Watched')
        self.assertContains(response, 'Based on title views')
        self.assertContains(response, f'/play/{episode.slug}/')
        self.assertContains(response, f'/{movie_series.detail_url()}/')
        self.assertContains(response, f'/{tv_series.detail_url()}/')
        self.assertContains(response, 'href="/category/movie/"')
        self.assertContains(response, 'href="/category/series/"')
        self.assertNotContains(response, 'Upload Content')
        self.assertNotContains(response, 'href="/admin/"')

    def test_homepage_most_watched_uses_existing_view_counts_for_movies_and_series(self):
        movie_series, _ = self.create_title('Frequently Viewed Movie', 'movie', 'viewed-movie')
        tv_series, _ = self.create_title('Frequently Viewed Series', 'series', 'viewed-series')
        movie_series.count_views = 4
        tv_series.count_views = 9
        movie_series.save(update_fields=['count_views'])
        tv_series.save(update_fields=['count_views'])

        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['most_watched']), [tv_series, movie_series])
        self.assertContains(response, 'Frequently Viewed Movie')
        self.assertContains(response, 'Frequently Viewed Series')
        self.assertContains(response, '9 views')

    def test_existing_most_watched_page_remains_available(self):
        self.create_title('Most Viewed Detail', 'movie', 'most-viewed-detail')
        self.client.force_login(self.user)

        response = self.client.get('/most_watched/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Most Watched')
        self.assertContains(response, 'Most Viewed Detail')

    def test_authenticated_homepage_keeps_continue_watching_and_my_list(self):
        from mylist.models import mylist
        from watchhistory.models import Watch_History

        series, episode = self.create_title('Saved Series', 'series', 'saved-series')
        episode.season_number = 2
        episode.episode_number = 4
        episode.save(update_fields=['season_number', 'episode_number'])
        Watch_History.objects.create(
            user=self.user,
            video_name=episode,
            position_seconds=120,
            duration_seconds=600,
        )
        mylist.objects.create(user=self.user, my_list=series)
        self.client.force_login(self.user)

        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Continue Watching')
        self.assertContains(response, 'S2 E4')
        self.assertContains(response, 'aria-valuenow="20"')
        self.assertContains(response, 'My List')
        self.assertContains(response, 'Saved Series')
        self.assertContains(response, 'View watch history')

    def test_detail_page_adds_and_removes_saved_title(self):
        from mylist.models import mylist

        series, _ = self.create_title('Listable Movie', 'movie', 'listable-movie')
        self.client.force_login(self.user)
        detail_url = f'/{series.Name}/detail/'

        page = self.client.get(detail_url)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'href="https://www.imdb.com/title/tt')

        added = self.client.post(detail_url)
        self.assertEqual(added.status_code, 302)
        self.assertTrue(mylist.objects.filter(user=self.user, my_list=series).exists())

        removed = self.client.post(detail_url)
        self.assertEqual(removed.status_code, 302)
        self.assertFalse(mylist.objects.filter(user=self.user, my_list=series).exists())

    def test_authenticated_search_and_superuser_upload_page_still_work(self):
        self.create_title('Searchable Feature', 'movie', 'searchable-feature')
        self.client.force_login(self.user)
        search_response = self.client.get('/search/', {'q': 'Searchable'})
        self.assertEqual(search_response.status_code, 200)
        self.assertContains(search_response, 'Searchable Feature')

        superuser = get_user_model().objects.create_superuser(
            username='dashboard-admin', password='test-pass', email='admin@example.test'
        )
        self.client.force_login(superuser)
        self.assertEqual(self.client.get('/upload/').status_code, 200)

    def test_superuser_upload_submission_still_creates_movie_and_video(self):
        from io import BytesIO
        from PIL import Image
        from django.test import override_settings

        superuser = get_user_model().objects.create_superuser(
            username='upload-admin', password='test-pass', email='upload@example.test'
        )
        self.client.force_login(superuser)
        image_buffer = BytesIO()
        Image.new('RGB', (2, 2), color=(220, 20, 30)).save(image_buffer, format='PNG')
        image_bytes = image_buffer.getvalue()
        with tempfile.TemporaryDirectory(prefix='dashboard-upload-') as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post('/upload/', {
                    'Name': 'Uploaded Dashboard Movie',
                    'type': 'movie',
                    'genre': 'Drama',
                    'detail': 'Uploaded through the existing form.',
                    'title': 'Uploaded Dashboard Movie',
                    'slug': 'uploaded-dashboard-movie',
                    'content': 'Uploaded movie content.',
                    'file': SimpleUploadedFile('movie.mp4', b'movie-bytes', content_type='video/mp4'),
                    'image': SimpleUploadedFile('thumbnail.png', image_bytes, content_type='image/png'),
                    'poster': SimpleUploadedFile('poster.png', image_bytes, content_type='image/png'),
                })

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Series_Name.objects.filter(Name='Uploaded Dashboard Movie', type='movie').exists())
        self.assertTrue(video.objects.filter(slug='uploaded-dashboard-movie').exists())
