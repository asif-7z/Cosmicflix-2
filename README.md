# CosmicFlix

CosmicFlix is a Django OTT application for movies and series. It includes catalog browsing, authentication, search, watchlists, watch history, a REST API, and Cosmo's FAISS-backed catalog retrieval and LLM chat modules.

## Project layout

- `config/`: Django settings, URL routing, ASGI, and WSGI entry points.
- `apps/`: Django applications and their migrations/templates.
- `ai/rag/`: existing Cosmo, retrieval, embedding, extraction, and FAISS implementation.
- `data/movies/`: extracted movie and series documents.
- `data/faiss/`: generated FAISS index and metadata (local generated artifacts).
- `templates/`, `static/`: shared HTML and source CSS, JavaScript, and images.
- `static_cdn/media/`: persistent uploaded media; `static_cdn/static/` is collected static output.
- `static_cdn/private-media/`: persistent WebVTT subtitle tracks served only to authenticated users.
- `src/`: preserved local `.env`, SQLite databases, and database backup. These files are not included in images or version control.
- `deployment/`: Docker, Jenkins pipeline, and future Ansible deployment notes.
- `requirements/`: Django/runtime and AI dependency groups; `requirements.txt` installs both.

## Local setup

Use Python compatible with the pinned packages in `requirements/`. Install dependencies and set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, and `DJANGO_ALLOWED_HOSTS` in the existing `src/.env` file (or in the process environment). `.env.example` documents the expected variables and contains no credentials.

```powershell
python -m pip install -r requirements.txt
python manage.py check
python manage.py runserver
```

The current SQLite database remains at `src/db.sqlite3`. Uploaded content remains at `static_cdn/media/`. Back up these locations before changing their paths or deploying to a new host.

## Optional HLS renditions

FFmpeg and ffprobe are installed in the Docker image. For local use, install both binaries and make them available on `PATH` (or set `FFMPEG_BINARY` and `FFPROBE_BINARY`). Generate HLS for one video at a time from a separate management process:

```powershell
python manage.py transcode_hls <video-id>
```

Use `--force` to replace an existing HLS set. The command creates only renditions up to the source height (360p, 480p, 720p, and 1080p), stores playlists and segments under `static_cdn/private-media/hls/`, and leaves the uploaded MP4 in place as a fallback. The player uses native HLS where available and loads hls.js only when a browser needs it. No request triggers transcoding and the existing catalog is not batch processed.

The Docker Compose service keeps `static_cdn/private-media/` persistent. To process a video in Docker, run `docker compose run --rm web python manage.py transcode_hls <video-id>`.

## Cosmo data and FAISS index

Cosmo's existing FAISS implementation is in `ai/rag/`. It reads `data/faiss/faiss.index` and `data/faiss/metadata.json`; its source catalog file is `data/movies/movies.json`. To regenerate these artifacts from the Django catalog, run:

```powershell
python ai/rag/extract_data.py
python ai/rag/build_index.py
```

The generated index and extracted catalog are local data and are excluded from Git. They must be built or provisioned in each deployment environment before using catalog retrieval. The LLM module currently expects a CUDA-enabled runtime and downloads its model through Hugging Face when first loaded.

## TMDB-backed upload metadata

Set `TMDB_API_KEY` in the server environment (or the existing local `src/.env` file) to enable the admin-only metadata workflow. The key is used only by Django; it is not sent to browser JavaScript. On the Upload Content page, search by title and optional year, select the correct TMDB result, review its facts, and optionally request interpretive enrichment from the already-cached Gemma loader. Edit the metadata and submit the existing video/poster forms to approve and save it. TMDB facts and approved AI fields are stored in `Series_Name.metadata`; the database remains authoritative.

After approving new or changed titles, synchronize the current catalog export and full FAISS index with:

```powershell
python manage.py sync_cosmicflix_index
```

This uses the existing `all-MiniLM-L6-v2` embedding model and current FAISS document layout. The current index implementation rebuilds the full index rather than updating vectors incrementally. The running Cosmo runtime detects changed index/metadata files and reloads its cached search engine on its next request. Existing JSON keys remain available; the export includes approved metadata as an additional field and incorporates its semantic text in embeddings.

Run the interactive catalog chat with `python scripts/cosmo_chat.py`. The separate general chat CLI is available as `python scripts/general_chat_cli.py`.

## Docker

Docker Compose reads environment variables from `src/.env` and mounts the existing SQLite database and uploaded media paths. Start the service from the repository root:

```powershell
docker compose up --build
```

The image does not contain the local database, `.env`, or uploaded media. Provide the FAISS and movie artifacts in the deployment environment as described above.

## CI and deployment

Configure Jenkins to use `deployment/jenkins/Jenkinsfile` as the pipeline script path. Supply `DJANGO_SECRET_KEY` through Jenkins credentials for deployment jobs; the included CI pipeline uses a non-production placeholder only for Django checks and tests. Ansible is reserved for future deployment automation; no playbooks or inventory are present yet.

## Tests

Run the Django test suite with:

```powershell
python manage.py test
```
