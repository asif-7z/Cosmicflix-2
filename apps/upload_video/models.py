from django.db import models
from django.conf import settings
from django.db.models import Q
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, RegexValidator, MinValueValidator, MaxValueValidator
import math
from .storage import PrivateSubtitleStorage


User = settings.AUTH_USER_MODEL
# Create your models here.

class Series_NameQuerySet(models.QuerySet):
    
    def search(self,query):
        lookup=Q(Q(Name__icontains=query)|
                 Q(detail__icontains=query)|
                 Q(genre__icontains=query)|
                 Q(type__icontains=query)
                 )
        return self.filter(lookup)

class Series_nameManager(models.Manager):
    def get_queryset(self):
        return Series_NameQuerySet(self.model, using=self._db)
    
    def search(self, query=None):
        if query is None:
            return self.get_queryset().none()
        return self.get_queryset().search(query)


class Series_Name(models.Model):
    Name = models.CharField(max_length=200,null=True)
    poster = models.ImageField(upload_to='posters/',null=True, blank=True)
    backdrop = models.ImageField(upload_to='backdrops/',null=True, blank=True)
    genre = models.CharField(max_length=30,null=True)
    type = models.CharField(null=False,max_length=10,choices=[
        ('movie', 'Movie'),
        ('series', 'Series'),
    ])
    detail = models.TextField(null=True,max_length=1000)
    metadata = models.JSONField(default=dict, blank=True)
    time_stamp = models.DateTimeField(auto_now_add=True)
    count_views = models.IntegerField(default=0,null=True)

    objects = Series_nameManager()

    def detail_url(self):
        return f"{self.Name}/detail"
    
    class Meta:
        ordering = ['-time_stamp']
    
    def __str__(self):
        return self.Name


class Review(models.Model):
    target = models.ForeignKey(Series_Name, on_delete=models.CASCADE, related_name='reviews')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='cosmicflix_reviews')
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-pk']
        constraints = [
            models.UniqueConstraint(fields=('user', 'target'), name='unique_user_title_review'),
            models.CheckConstraint(
                condition=Q(rating__gte=1, rating__lte=5),
                name='review_rating_between_1_and_5',
            ),
        ]

    def __str__(self):
        return f'{self.user} review for {self.target}'
    
    
class video(models.Model):
    user = models.ForeignKey(User,on_delete=models.SET_NULL,null=True,)
    series = models.ForeignKey(Series_Name,on_delete=models.SET_NULL,null=True)
    title = models.CharField(null=False,max_length=200)
    slug = models.SlugField(unique=False)
    file = models.FileField(upload_to='video/',null=False)
    image = models.ImageField(upload_to='images/',null=False)
    content = models.TextField(null=False)
    view_count = models.IntegerField(default=0,null=True)
    season_number = models.PositiveSmallIntegerField(null=True, blank=True)
    episode_number = models.PositiveSmallIntegerField(null=True, blank=True)
    intro_start_seconds = models.FloatField(null=True, blank=True)
    intro_end_seconds = models.FloatField(null=True, blank=True)
    recap_start_seconds = models.FloatField(null=True, blank=True)
    recap_end_seconds = models.FloatField(null=True, blank=True)
    HLS_STATUS_CHOICES = [
        ('not_ready', 'Not generated'),
        ('processing', 'Processing'),
        ('ready', 'Ready'),
        ('failed', 'Failed'),
    ]
    hls_status = models.CharField(max_length=12, choices=HLS_STATUS_CHOICES, default='not_ready')
    hls_master_playlist = models.FileField(
        upload_to='', storage=PrivateSubtitleStorage(), null=True, blank=True,
    )
    hls_variants = models.JSONField(default=dict, blank=True)
    hls_generated_at = models.DateTimeField(null=True, blank=True)
    hls_error = models.TextField(blank=True)

    def clean(self):
        super().clean()
        errors = {}
        for label in ('intro', 'recap'):
            start = getattr(self, f'{label}_start_seconds')
            end = getattr(self, f'{label}_end_seconds')
            if (start is None) != (end is None):
                errors[f'{label}_start_seconds'] = f'Provide both the {label} start and end times.'
            elif start is not None and (
                not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start
            ):
                errors[f'{label}_start_seconds'] = f'Enter a valid {label} time range.'
        if errors:
            raise ValidationError(errors)

    # objects = VideoManager()

    def get_url(self):
        return f"/play/{self.slug}"
    
    def get_list(self):
        return f"{self.slug}/episodes"
    
    def edit_url(self):
        return f"{self.get_url()}/edit"
    
    def delete_url(self):
        return f"{self.get_url()}/delete"
    
    def upload_url():
        return "/upload/"

    def __str__(self):
        return self.title+' - '+self.series.Name


class SubtitleTrack(models.Model):
    video = models.ForeignKey(video, on_delete=models.CASCADE, related_name='subtitle_tracks')
    file = models.FileField(
        upload_to='subtitles/',
        storage=PrivateSubtitleStorage(),
        validators=[FileExtensionValidator(allowed_extensions=['vtt'])],
    )
    language_code = models.CharField(
        max_length=16,
        validators=[RegexValidator(
            regex=r'^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$',
            message='Enter a valid BCP 47 language code, such as en or en-US.',
        )],
    )
    label = models.CharField(max_length=64, blank=True)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ['-is_default', 'label', 'language_code', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=('video',),
                condition=Q(is_default=True),
                name='unique_default_subtitle_per_video',
            ),
        ]

    def __str__(self):
        return f'{self.label or self.language_code} — {self.video.title}'
    


# class VideoQuerySet(models.QuerySet):
    
#     def search(self,query):
#         lookup=Q(Q(title__icontains=query)|
#                  Q(content__icontains=query)|
#                  Q(slug__icontains=query)|
#                  Q(series__genre__icontains=query)|
#                  Q(series__Name__icontains=query)|
#                  Q(series__detail__icontains=query)|
#                  Q(series__type__icontains=query)|
#                  Q(user__username__icontains=query)
#                  )
#         return self.filter(lookup)

# class VideoManager(models.Manager):
#     def get_queryset(self):
#         return VideoQuerySet(self.model, using=self._db)
    
#     def search(self, query=None):
#         if query is None:
#             return self.get_queryset().none()
#         return self.get_queryset().search(query)
    

