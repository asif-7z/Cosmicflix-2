from django.shortcuts import redirect, render,get_object_or_404,HttpResponse
from django.http import FileResponse, Http404, HttpResponseForbidden, HttpResponseNotAllowed, JsonResponse, StreamingHttpResponse
from pathlib import Path, PurePosixPath
import mimetypes
import posixpath
from .form import upload,RegisterModel,SeriesModel,LoginForm
from django.contrib.auth.decorators import login_required
from .models import Review, SubtitleTrack, video,Series_Name
from .review_forms import ReviewForm
from .storage import PrivateSubtitleStorage
from mylist.models import mylist
from django.utils import timezone
from django.db import transaction
from django.db.models import Avg, Count, F, Q, Value, Prefetch
from django.db.models.functions import Coalesce
from watchhistory.models import Watch_History
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.contrib.auth import login, authenticate, logout
import imdb
import os
from django.contrib.auth.views import PasswordChangeView
from django.urls import reverse, reverse_lazy
from django.utils.text import slugify
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth.models import User
import logging
from .episode_thumbnails import generate_episode_thumbnail, get_episode_thumbnail_url
from .services.enrichment import MetadataEnrichmentError, generate_enrichment
from .services.tmdb import TMDBServiceError, download_tmdb_image, fetch_title_details, search_titles
import json



imdb = imdb.IMDb()
logger = logging.getLogger(__name__)


def _review_context(target, user):
    review_query = target.reviews.select_related('user')
    aggregate = review_query.aggregate(average=Avg('rating'), count=Count('pk'))
    user_review = review_query.filter(user=user).first()
    return {
        'review_target': target,
        'reviews': review_query,
        'review_average': aggregate['average'] or 0,
        'review_count': aggregate['count'],
        'user_review': user_review,
        'review_form': ReviewForm(instance=user_review),
    }


def _review_redirect(request):
    destination = request.POST.get('next', '')
    if not url_has_allowed_host_and_scheme(destination, allowed_hosts={request.get_host()}):
        destination = reverse('home')
    return redirect(f'{destination}#reviews')


@login_required
@require_POST
def submit_review(request, target_id):
    target = get_object_or_404(Series_Name, pk=target_id)
    form = ReviewForm(request.POST)
    if form.is_valid():
        Review.objects.update_or_create(
            target=target,
            user=request.user,
            defaults=form.cleaned_data,
        )
        messages.success(request, 'Your review has been saved.')
    else:
        for field_errors in form.errors.values():
            for error in field_errors:
                messages.error(request, error)
    return _review_redirect(request)


@login_required
@require_POST
def delete_review(request, review_id):
    review = get_object_or_404(Review, pk=review_id, user=request.user)
    review.delete()
    messages.success(request, 'Your review has been deleted.')
    return _review_redirect(request)


def _generate_episode_thumbnail_after_save(item):
    if not item.series or item.series.type != 'series':
        return
    try:
        generate_episode_thumbnail(item)
    except Exception:
        # Thumbnail extraction is an enhancement; a tool/storage error must not
        # make an otherwise successful upload or source replacement fail.
        logger.info('Episode thumbnail generation deferred for video %s.', item.pk, exc_info=True)


@login_required
def upload_video(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden('Only administrators can upload catalog content.')
    template_name = "videoupload.html"
    form = upload(request.POST or None,request.FILES or None)
    s_form = SeriesModel(request.POST or None,request.FILES or None)
    if request.method == 'POST' and form.is_valid() and s_form.is_valid():
        selected_metadata = {}
        raw_metadata = request.POST.get('tmdb_metadata', '')
        if raw_metadata:
            try:
                if len(raw_metadata) > 150_000:
                    raise ValueError
                submitted_metadata = json.loads(raw_metadata)
                if (
                    not isinstance(submitted_metadata, dict)
                    or submitted_metadata.get('media_type') != s_form.cleaned_data['type']
                    or not submitted_metadata.get('tmdb_id')
                ):
                    raise ValueError
                selected_metadata = fetch_title_details(
                    submitted_metadata['media_type'], submitted_metadata['tmdb_id'],
                )
            except (TypeError, ValueError, json.JSONDecodeError, TMDBServiceError):
                s_form.add_error(None, 'Selected TMDB metadata was invalid. Please select the title again.')
                return render(request, template_name, {'file': form, 'poster': s_form})

        ai_metadata = {}
        for field, limit in (
            ('short_description', 320),
            ('semantic_description', 2000),
            ('mood', 320),
        ):
            value = ' '.join(request.POST.get(f'ai_{field}', '').split())[:limit]
            if value:
                ai_metadata[field] = value
        for field in ('themes', 'keywords', 'story_elements', 'content_tags', 'recommendation_context'):
            values = [
                part.strip()[:100]
                for value in request.POST.getlist(f'ai_{field}')
                for part in value.split(',')
                if part.strip()
            ]
            ai_metadata[field] = values[:16]

        if selected_metadata:
            saved_metadata = {
                'tmdb': selected_metadata,
                'approved': {
                    'title': s_form.cleaned_data['Name'],
                    'type': s_form.cleaned_data['type'],
                    'genre': s_form.cleaned_data.get('genre') or '',
                    'overview': s_form.cleaned_data.get('detail') or '',
                },
                'ai': ai_metadata,
            }
        else:
            saved_metadata = {'ai': ai_metadata} if any(ai_metadata.values()) else {}

        with transaction.atomic():
            catalog_title = s_form.save(commit=False)
            catalog_title.metadata = saved_metadata
            for field_name, image_kind, path_key in (
                ('poster', 'poster', 'poster_path'), ('backdrop', 'backdrop', 'backdrop_path'),
            ):
                manual_image = s_form.cleaned_data.get(field_name)
                image_path = selected_metadata.get(path_key) if selected_metadata else None
                if manual_image:
                    # Explicitly selected uploads always take precedence.
                    if catalog_title.pk:
                        old_field = getattr(catalog_title, field_name)
                        if old_field and old_field.name != manual_image.name:
                            old_field.delete(save=False)
                    setattr(catalog_title, field_name, manual_image)
                elif image_path and not getattr(catalog_title, field_name):
                    downloaded = download_tmdb_image(image_path, image_kind)
                    if downloaded:
                        getattr(catalog_title, field_name).save(downloaded.name, downloaded, save=False)
            catalog_title.save()
            item = video.objects.create(**form.cleaned_data, series=catalog_title, user=request.user)
        _generate_episode_thumbnail_after_save(item)
        return redirect('/')


        
        # form.save()
        # s_form.save()
        # form = upload()
        # s_form = SeriesModel()
         
    context = {"file": form,"poster":s_form}
    return render(request,template_name,context)


@login_required
def tmdb_search(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden()
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    try:
        results = search_titles(
            request.GET.get('query', ''),
            request.GET.get('type', ''),
            request.GET.get('year') or None,
        )
    except TMDBServiceError as error:
        return JsonResponse({'error': str(error)}, status=400)
    return JsonResponse({'results': results})


@login_required
def tmdb_details(request, media_type, tmdb_id):
    if not request.user.is_superuser:
        return HttpResponseForbidden()
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    try:
        details = fetch_title_details(media_type, tmdb_id)
    except TMDBServiceError as error:
        return JsonResponse({'error': str(error)}, status=400)
    return JsonResponse(details)


@login_required
@require_POST
def enrich_tmdb_metadata(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden()
    try:
        payload = json.loads(request.body.decode('utf-8'))
        if not isinstance(payload, dict):
            raise ValueError
        facts = fetch_title_details(payload.get('type', ''), payload.get('tmdb_id'))
        enrichment = generate_enrichment(facts)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return JsonResponse({'error': 'Invalid enrichment request.'}, status=400)
    except (TMDBServiceError, MetadataEnrichmentError) as error:
        return JsonResponse({'error': str(error)}, status=400)
    return JsonResponse({'enrichment': enrichment})

def home(request):
    user = request.user
    if user.is_authenticated:
        continue_watching = list(
            Watch_History.objects.filter(
                user=user,
                hidden_from_continue=False,
                position_seconds__gt=0,
                duration_seconds__gt=0,
                video_name__isnull=False,
            )
            .exclude(
                Q(position_seconds__gte=F('duration_seconds') * 0.95)
                & Q(position_seconds__gte=F('duration_seconds') - 30)
            )
            .select_related('video_name', 'video_name__series')
            .order_by('-timestamp')[:20]
        )
        saved_titles = list(
            mylist.objects.filter(user=user, my_list__isnull=False)
            .select_related('my_list').order_by('-time_stamp')[:12]
        )
    else:
        continue_watching = []
        saved_titles = []

    featured_series = (
        Series_Name.objects.order_by('-count_views', '-time_stamp')
        .prefetch_related(Prefetch(
            'video_set',
            queryset=video.objects.only('id', 'slug', 'series_id').order_by('pk'),
        ))[:3]
    )
    featured_items = [
        {'series': item, 'video': next(iter(item.video_set.all()), None)}
        for item in featured_series
    ]
    movies = Series_Name.objects.filter(type='movie').order_by(
        '-count_views', '-time_stamp'
    )[:12]
    tv_series = Series_Name.objects.filter(type='series').order_by(
        '-count_views', '-time_stamp'
    )[:12]
    most_watched = Series_Name.objects.order_by('-count_views')[:10]

    context = {
        'featured_items': featured_items,
        'movies': movies,
        'tv_series': tv_series,
        'most_watched': most_watched,
        'continue_watching': continue_watching,
        'saved_titles': saved_titles,
    }
    return render(request, 'home.html', context)

def category(request,type):
    template_name = "category.html"
    cat = Series_Name.objects.filter(type=type)
    genre = Series_Name.objects.all()
    query = request.GET.get('q',None)
    all_genre = []
    for i in genre:
        all_genre.append(i.genre)

    def remove_duplicates_across_all(genres_list):
        genre_set = set()
        for genres in genres_list:
            genre_set.update([genre.strip().lower() for genre in genres.split(',') if genre.strip()])
        return sorted(genre_set)

    unique_genres = remove_duplicates_across_all(all_genre)

    v_list = Series_Name.objects.search(query=query)
    context = {"category":cat,'genre':unique_genres,'g_list':v_list,"type":type}
    return render(request,template_name,context)

@login_required
def detail(request,Name):
    obj = Series_Name.objects.filter(Name=Name)
    o2 = Series_Name.objects.get(Name__icontains=Name)
    
    o2.count_views += 1
    o2.save()
    response = ""
    try:
        u_list = mylist.objects.get(my_list=o2,user=request.user)
        response = "Added"
        if request.method == "POST":
            u_list.delete()
            return redirect('.')
        
    except:
        response="Add in Mylist"
        if request.method == "POST":
            lobj = mylist.objects.create(user=request.user,my_list=o2)
            return redirect('.')

    
    # id = None
    # x = os.system('ping facebook.com')
    # if x == 0:
    #     im = imdb.search_movie(Name)
    #     id = im[0].movieID
    #     movie_or_series = imdb.get_movie(id)
    #     # rating,votes = movie_or_series.data['rating'],movie_or_series['votes']
    #     # print(rating)
    #     # print(movie_or_series.data)
    # else:
    #     pass
    url = ''
    for i in obj:
        j = i.video_set.all()[0]
        url = j.slug
    
    # obj2 = video.objects.filter(slug=slug)
    # # url = ''
    # list = ''
    # v = {}
    # for i in obj2:
    #     url = i.get_url()
    #     list = i.get_list()
    #     v = {"Name":i.series.Name,"poster":i.series.poster.url,
    #           
    # "detail":i.series.detail,"time":i.series.time_stamp,"type":i.series.type}
    template_name = "detail.html"
    context = {"detail":obj,"url":url,"linkid":None,"response":response,"rating":"0","votes":"0"}
    context.update(_review_context(o2, request.user))
    return render(request,template_name,context)

@login_required
def play(request,slug):
    template_name = "play.html"
    vsource = get_object_or_404(video.objects.select_related('series'), slug=slug)
    source_content_type = mimetypes.guess_type(vsource.file.name)[0] if vsource.file else None
    video.objects.filter(pk=vsource.pk).update(
        view_count=Coalesce(F('view_count'), Value(0)) + 1
    )
    time = timezone.now()
    series = vsource
    watch,created = Watch_History.objects.get_or_create(user=request.user,video_name=series)
    if not created:
        watch.timestamp = time
        watch.hidden_from_continue = False
        watch.save(update_fields=['timestamp', 'hidden_from_continue'])
    genre = vsource.series.genre
    genre = genre.split(',')
    genre_filters = Q(genre__icontains=genre[0])
    if len(genre) > 1 and genre[1]:
        genre_filters |= Q(genre__icontains=genre[1])
    rec = Series_Name.objects.filter(genre_filters).distinct()
    episodes = []
    next_episode = None
    if vsource.series.type == 'series':
        episodes = list(
            video.objects.filter(series_id=vsource.series_id).order_by(
                F('season_number').asc(nulls_last=True),
                F('episode_number').asc(nulls_last=True),
                'pk',
            ).only('id', 'slug', 'title', 'season_number', 'episode_number', 'image')
        )
        for episode in episodes:
            episode.thumbnail_url = get_episode_thumbnail_url(episode)
        episode_progress = {
            item.video_name_id: item
            for item in Watch_History.objects.filter(
                user=request.user,
                video_name_id__in=[episode.pk for episode in episodes],
            ).only('video_name_id', 'position_seconds', 'duration_seconds')
        }
        for episode in episodes:
            progress = episode_progress.get(episode.pk)
            if progress and progress.duration_seconds > 0:
                total_seconds = int(progress.duration_seconds)
                minutes, seconds = divmod(total_seconds, 60)
                if minutes >= 60:
                    hours, minutes = divmod(minutes, 60)
                    episode.duration_label = f'{hours}:{minutes:02d}:{seconds:02d}'
                else:
                    episode.duration_label = f'{minutes}:{seconds:02d}'
                episode.progress_percent = progress.progress_percent
        current_index = next(
            (index for index, episode in enumerate(episodes) if episode.pk == vsource.pk),
            None,
        )
        if current_index is not None and current_index + 1 < len(episodes):
            next_episode = episodes[current_index + 1]
    movies = Series_Name.objects.order_by('-count_views')[:10]
    subtitles = list(vsource.subtitle_tracks.all())
    default_subtitle = next((track.pk for track in subtitles if track.is_default), None)
    hls_playlist_url = ''
    hls_quality_options = []
    master_name = vsource.hls_master_playlist.name
    hls_storage = PrivateSubtitleStorage()
    if master_name and vsource.hls_status in ('ready', 'processing') and hls_storage.exists(master_name):
        hls_playlist_url = reverse(
            'hls_asset',
            kwargs={'video_id': vsource.pk, 'asset_path': 'master.m3u8'},
        )
        for height, variant in sorted(vsource.hls_variants.items(), key=lambda pair: int(pair[0])):
            if not isinstance(variant, dict) or not variant.get('path'):
                continue
            hls_quality_options.append({
                'height': height,
                'url': reverse(
                    'hls_asset',
                    kwargs={'video_id': vsource.pk, 'asset_path': variant['path']},
                ),
            })
    context_name  = {"play":vsource,"list":episodes,"next_episode":next_episode,
                     "rec":rec,'movies': movies,"watch_progress":watch,
                     "subtitles":subtitles,"default_subtitle":default_subtitle,
                     "hls_playlist_url":hls_playlist_url,
                     "hls_quality_options":hls_quality_options,
                     "source_content_type":source_content_type}
    context_name.update(_review_context(vsource.series, request.user))
    return render(request,template_name,context_name)


def _file_byte_range(file_obj, start, length):
    remaining = length
    try:
        file_obj.seek(start)
        while remaining > 0:
            chunk = file_obj.read(min(64 * 1024, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk
    finally:
        file_obj.close()


@login_required
def video_stream(request,video_id):
    if request.method not in ('GET', 'HEAD'):
        return HttpResponseNotAllowed(['GET', 'HEAD'])

    item = get_object_or_404(video,pk=video_id)
    if not item.file:
        raise Http404
    try:
        source_path = Path(item.file.path)
    except (NotImplementedError, ValueError) as error:
        raise Http404 from error
    if not source_path.is_file():
        raise Http404

    file_size = source_path.stat().st_size
    start = 0
    end = file_size - 1
    status_code = 200
    range_header = request.headers.get('Range', '')
    if range_header:
        unit, separator, value = range_header.partition('=')
        if separator and unit.strip().lower() == 'bytes':
            try:
                if ',' in value:
                    raise ValueError
                range_start, range_end = value.strip().split('-', 1)
                if not range_start:
                    suffix_length = int(range_end)
                    if suffix_length <= 0:
                        raise ValueError
                    start = max(0, file_size - suffix_length)
                else:
                    start = int(range_start)
                    end = int(range_end) if range_end else file_size - 1
                if file_size <= 0 or start >= file_size or end < start:
                    raise ValueError
                end = min(end, file_size - 1)
                status_code = 206
            except (TypeError, ValueError):
                response = HttpResponse(status=416)
                response['Content-Range'] = f'bytes */{file_size}'
                response['Accept-Ranges'] = 'bytes'
                return response

    content_length = max(0, end - start + 1)
    content_type = mimetypes.guess_type(source_path.name)[0] or 'application/octet-stream'
    file_obj = source_path.open('rb')
    if request.method == 'HEAD':
        file_obj.close()
        response = HttpResponse(status=status_code, content_type=content_type)
    else:
        response = StreamingHttpResponse(
            _file_byte_range(file_obj, start, content_length),
            status=status_code,
            content_type=content_type,
        )

    response['Accept-Ranges'] = 'bytes'
    response['Content-Length'] = str(content_length)
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    if status_code == 206:
        response['Content-Range'] = f'bytes {start}-{end}/{file_size}'
    return response


@login_required
def subtitle_file(request,track_id):
    track = get_object_or_404(SubtitleTrack,pk=track_id)
    file_name = f'{slugify(track.label or track.language_code) or "subtitle"}.vtt'
    response = FileResponse(
        track.file.open('rb'),
        as_attachment=False,
        filename=file_name,
        content_type='text/vtt; charset=utf-8',
    )
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
def hls_asset(request,video_id,asset_path):
    item = get_object_or_404(video,pk=video_id)
    master_name = item.hls_master_playlist.name
    if not master_name:
        raise Http404

    storage = PrivateSubtitleStorage()
    generation_dir = PurePosixPath(master_name).parent
    if (len(generation_dir.parts) != 3
            or generation_dir.parts[:2] != ('hls', str(item.pk))
            or '..' in generation_dir.parts
            or not storage.exists(master_name)):
        raise Http404

    requested = PurePosixPath(asset_path)
    if requested.is_absolute() or '..' in requested.parts:
        raise Http404
    relative_name = posixpath.normpath(
        posixpath.join(generation_dir.as_posix(), requested.as_posix())
    )
    if relative_name.startswith('../') or relative_name == '..':
        raise Http404

    generation_path = Path(storage.path(generation_dir.as_posix())).resolve()
    asset_path_on_disk = Path(storage.path(relative_name)).resolve()
    if not asset_path_on_disk.is_relative_to(generation_path) or not asset_path_on_disk.is_file():
        raise Http404

    if asset_path_on_disk.suffix.lower() == '.m3u8':
        playlist = asset_path_on_disk.read_text(encoding='utf-8-sig')
        playlist_parent = PurePosixPath(asset_path).parent.as_posix()
        rewritten = []
        for line in playlist.splitlines():
            uri = line.strip()
            if not uri or uri.startswith('#'):
                rewritten.append(line)
                continue
            relative_uri = posixpath.normpath(posixpath.join(playlist_parent, uri))
            if relative_uri.startswith('../') or relative_uri == '..':
                raise Http404
            rewritten.append(reverse(
                'hls_asset',
                kwargs={'video_id': item.pk, 'asset_path': relative_uri},
            ))
        response = HttpResponse(
            '\n'.join(rewritten) + '\n',
            content_type='application/vnd.apple.mpegurl',
        )
        response['Cache-Control'] = 'private, no-store'
    else:
        extension = asset_path_on_disk.suffix.lower()
        content_type = {
            '.ts': 'video/mp2t',
            '.m4s': 'video/iso.segment',
            '.mp4': 'video/mp4',
        }.get(extension) or mimetypes.guess_type(asset_path_on_disk.name)[0] or 'application/octet-stream'
        response = FileResponse(asset_path_on_disk.open('rb'), content_type=content_type)
        response['Cache-Control'] = 'private, max-age=86400, immutable'

    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
def most_watched(request):
    movies = Series_Name.objects.order_by('-count_views')[:10] # Top 10 most watched    
    # for i in movies:
    #     videos = i.video_set.all()
    #     for j in videos:
    #         print(j.slug)

    return render(request, 'most_watched.html', {'movies': movies})

@login_required
def update_series_list(request,Name):
    template_name= "update.html"
    obj = get_object_or_404(Series_Name,Name=Name)
    form = SeriesModel(request.POST or None,request.FILES or None, instance=obj)
    u_form = upload(request.POST or None,request.FILES or None)
    if u_form.is_valid():
        C_obj = video.objects.create(**u_form.cleaned_data, series=obj, user=request.user)
        _generate_episode_thumbnail_after_save(C_obj)
    context = {"Name":form,"update":u_form}
    return render(request,template_name,context)


def list_obj(request,slug):
    temp = "list.html"
    series = get_object_or_404(Series_Name, Name__iexact=slug, type='series')
    episodes_query = video.objects.filter(series=series).order_by(
        F('season_number').asc(nulls_last=True),
        F('episode_number').asc(nulls_last=True),
        'pk',
    ).only('id', 'series_id', 'slug', 'title', 'content', 'season_number', 'episode_number', 'file', 'image')
    all_episodes = list(episodes_query)

    season_values = sorted(
        {episode.season_number for episode in all_episodes},
        key=lambda value: (value is None, value if value is not None else 0),
    )
    season_options = [{'value': 'all', 'label': 'All Episodes'}]
    for season_number in season_values:
        season_options.append({
            'value': 'specials' if season_number is None else str(season_number),
            'label': 'Specials' if season_number is None else f'Season {season_number}',
        })

    active_season = request.GET.get('season', 'all')
    valid_seasons = {option['value'] for option in season_options}
    if active_season not in valid_seasons:
        active_season = 'all'
    if active_season == 'specials':
        episodes = [episode for episode in all_episodes if episode.season_number is None]
    elif active_season != 'all':
        episodes = [episode for episode in all_episodes if str(episode.season_number) == active_season]
    else:
        episodes = all_episodes

    episode_by_id = {episode.pk: episode for episode in all_episodes}
    watch_entries = []
    if request.user.is_authenticated and episode_by_id:
        watch_entries = list(
            Watch_History.objects.filter(
                user=request.user,
                video_name_id__in=episode_by_id,
            ).only('video_name_id', 'position_seconds', 'duration_seconds', 'timestamp').order_by('-timestamp')
        )
    continue_episode = None
    for entry in watch_entries:
        episode = episode_by_id.get(entry.video_name_id)
        if not episode:
            continue
        episode.progress_percent = entry.progress_percent
        if entry.duration_seconds > 0:
            total_seconds = int(entry.duration_seconds)
            minutes, seconds = divmod(total_seconds, 60)
            if minutes >= 60:
                hours, minutes = divmod(minutes, 60)
                episode.duration_label = f'{hours}:{minutes:02d}:{seconds:02d}'
            else:
                episode.duration_label = f'{minutes}:{seconds:02d}'
        if (
            continue_episode is None
            and entry.position_seconds > 0
            and entry.duration_seconds > 0
            and entry.position_seconds < entry.duration_seconds * 0.95
        ):
            continue_episode = episode

    for episode in all_episodes:
        episode.thumbnail_url = get_episode_thumbnail_url(episode)

    rating_data = series.reviews.aggregate(average=Avg('rating'), count=Count('pk'))
    first_episode = all_episodes[0] if all_episodes else None
    poster = series.poster.url if series.poster else ''
    context = {
        'series': series,
        'list': episodes,
        'episode_count': len(all_episodes),
        'poster': poster,
        'season_options': season_options,
        'active_season': active_season,
        'continue_episode': continue_episode,
        'first_episode': first_episode,
        'rating_average': rating_data['average'] or 0,
        'rating_count': rating_data['count'],
    }
    return render(request,temp,context)

@login_required
def edit(request,slug):
    temp_name = "edit.html"
    obj = get_object_or_404(video,slug=slug)
    form = upload(request.POST or None,request.FILES or None,instance=obj)
    if form.is_valid():
        source_changed = 'file' in form.changed_data
        obj = form.save()
        if source_changed:
            _generate_episode_thumbnail_after_save(obj)
    context = {"edit":form}
    return render(request,temp_name,context)

@login_required
def delete(request,slug):
    temp_name = "delete.html"
    obj = get_object_or_404(video,slug=slug)
    his_obj = get_object_or_404(Watch_History,video_name=obj)
    poster = obj.series
    my_list_obj = get_object_or_404(mylist,my_list=poster)

    if request.method == "POST":
        obj.delete()
        his_obj.delete()
        poster.delete()
        my_list_obj.delete()
        return redirect('/')
    context = {"delete":obj}
    return render(request,temp_name,context)

def register(request):
    tempname = "Register.html"
    form = RegisterModel(request.POST or None)
    if form.is_valid():
        user = form.save(commit=False)
        # user.is_staff = form.cleaned_data.get('is_staff', True)
        user.save()
        form.save()
        return redirect('/login/')
    context = {"Register":form}

    return render(request,tempname,context)



def login_view(request):
    # username = User.objects.get(email=username_or_email)
    if request.method == 'POST':
        form = LoginForm(request.POST)
        if form.is_valid():
            print(form.cleaned_data)
            login(request, form.get_user())
            return redirect('/')  # Redirect to the desired page after login
    else:
        form = LoginForm()
    return render(request, 'login.html', {'form': form})


def user_logout(request):
    logout(request)
    return redirect('login')

class ChangePasswordView(PasswordChangeView):
    template_name = 'change_password.html'
    success_url = reverse_lazy('home')

@login_required
def delete_user(request):
    template_name = "delete_user.html"
    user = request.user
    userobj = User.objects.get(username=user)
    if request.method == 'POST':
        if userobj.is_superuser:
            return HttpResponse('<h1 style="color:red";>Superuser cannot be deleted</h1>')
        else:
            userobj.delete()
            home = '/'
            return HttpResponse(f'<h2 style="color: green";>Account deleted succesfull</h2><a href="{home}">home</a>')
    context = {"username":userobj}
    return render(request,template_name,context)    
    
@login_required    
def settings_view(request):
    template_name = "account_settings.html"
    user = request.user
    obj = User.objects.get(username=user)
    context = {"profile":obj}
    return render(request,template_name,context)

@login_required
def account_info_view(request):
    template_name = "account-info.html"
    user=request.user
    obj = User.objects.get(username=user)
    print(obj.date_joined)
    context = {"profile":obj}
    return render(request,template_name,context)


