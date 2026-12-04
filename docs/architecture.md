# Architecture and path notes

The project root is the working directory for Django, Docker, and Jenkins. `manage.py` loads `config.settings`; settings add `apps/` and `ai/` to Python's import path so existing Django app labels (`upload_video`, `search`, `mylist`, and `watchhistory`) and the existing `rag` package imports remain stable.

The SQLite database and its backup remain under `src/` to avoid relocating local application data. The local environment file also remains at `src/.env`; it is loaded by Django settings and Compose reads it as an environment file. Do not commit that file.

Source static assets are in `static/`; Django collects deployment static output into `static_cdn/static/`. Uploaded files remain in `static_cdn/media/`. These directories have different lifecycles and should not be merged.

Cosmo's FAISS implementation stays in `ai/rag/`. The extractor writes `data/movies/movies.json`, the index builder reads that file and writes the FAISS index and metadata under `data/faiss/`, and search loads those same paths. The generated artifacts are local and ignored by Git.

The current repository contains a parent Git repository with `src` recorded as a gitlink, but no `.gitmodules` mapping and no `.git` metadata inside `src/`. The source tree is present in the working directory, but the gitlink does not provide a normal checkout of that source. Resolve the repository ownership/tracking model before committing the reorganized source tree.
