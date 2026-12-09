from django.contrib import admin
from django import forms
from django.db import models
from .models import SubtitleTrack, video,Series_Name

# Register your models here.
admin.site.register(Series_Name)


@admin.register(video)
class VideoAdmin(admin.ModelAdmin):
    readonly_fields = ('hls_status', 'hls_generated_at', 'hls_error')
    exclude = ('hls_master_playlist', 'hls_variants')


@admin.register(SubtitleTrack)
class SubtitleTrackAdmin(admin.ModelAdmin):
    list_display = ('label', 'language_code', 'video', 'is_default')
    list_filter = ('language_code', 'is_default')
    formfield_overrides = {
        models.FileField: {'widget': forms.FileInput},
    }
