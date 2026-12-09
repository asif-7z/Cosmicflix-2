import json

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from upload_video.models import Series_Name, video
from .models import Watch_History


class WatchProgressApiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='viewer', password='test-pass')
        self.other_user = get_user_model().objects.create_user(username='other', password='test-pass')
        self.series = Series_Name.objects.create(Name='Example', type='movie')
        self.movie = video.objects.create(
            series=self.series,
            title='Example Movie',
            slug='example-movie',
            file='video/example.mp4',
            image='images/example.jpg',
            content='Example description',
        )
        self.url = reverse('watch_progress', kwargs={'video_id': self.movie.pk})
        self.client.force_login(self.user)

    def test_progress_is_saved_and_stale_revision_cannot_overwrite_it(self):
        response = self.client.post(
            self.url,
            data=json.dumps({'position': 120, 'duration': 600, 'revision': 0}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['revision'], 1)

        stale_response = self.client.post(
            self.url,
            data=json.dumps({'position': 60, 'duration': 600, 'revision': 0}),
            content_type='application/json',
        )
        self.assertEqual(stale_response.status_code, 409)
        self.assertEqual(stale_response.json()['position'], 120)
        self.assertEqual(
            Watch_History.objects.get(user=self.user, video_name=self.movie).position_seconds,
            120,
        )

    def test_users_have_separate_progress_for_the_same_video(self):
        self.client.post(
            self.url,
            data=json.dumps({'position': 120, 'duration': 600, 'revision': 0}),
            content_type='application/json',
        )
        self.client.force_login(self.other_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['position'], 0)
        self.assertEqual(Watch_History.objects.filter(video_name=self.movie).count(), 1)

    def test_completed_progress_resumes_from_zero_and_can_be_removed(self):
        response = self.client.post(
            self.url,
            data=json.dumps({'position': 590, 'duration': 600, 'revision': 0}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['position'], 0)

        remove_response = self.client.delete(self.url)

        self.assertEqual(remove_response.status_code, 204)
        self.assertTrue(
            Watch_History.objects.get(user=self.user, video_name=self.movie).hidden_from_continue
        )

    def test_invalid_progress_is_rejected(self):
        response = self.client.post(
            self.url,
            data=json.dumps({'position': 700, 'duration': 600, 'revision': 0}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)

    def test_progress_requires_authentication(self):
        self.client.logout()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_session_authenticated_writes_require_csrf(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)

        response = csrf_client.post(
            self.url,
            data=json.dumps({'position': 120, 'duration': 600, 'revision': 0}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
