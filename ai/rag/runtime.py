
from functools import lru_cache
from pathlib import Path

from .search_movies import CosmicFlixSearch, INDEX_FILE, METADATA_FILE


def _artifact_signature(path):
    try:
        stat = Path(path).stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


@lru_cache(maxsize=1)
def _load_search_engine(index_signature, metadata_signature):
    return CosmicFlixSearch()


def get_search_engine():
    """
    Load the CosmicFlix FAISS search engine once
    and reuse it for subsequent requests.
    """
    print("Initializing cached Cosmo search engine...")

    engine = _load_search_engine(
        _artifact_signature(INDEX_FILE),
        _artifact_signature(METADATA_FILE),
    )

    print("Cosmo search engine cached successfully!")

    return engine


get_search_engine.cache_clear = _load_search_engine.cache_clear
