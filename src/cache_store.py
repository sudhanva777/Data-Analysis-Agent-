"""File-based cache for dataset profiling, validation, quality, and insights."""

import hashlib
import json
import os
import tempfile
from typing import Any, Optional

from src.workspace import member


def cache_dir():
    return member("logs", "cache")


def _prefix(path):
    name = os.path.normcase(os.path.basename(path))
    return hashlib.sha256(os.fsencode(name)).hexdigest()[:32] + "_"


def make_dataset_cache_key(path: str, *, stat=None) -> str:
    """Bind metadata to the file actually parsed, including atomic replacements."""
    stat = os.stat(path) if stat is None else stat
    metadata = f"{stat.st_ino}_{stat.st_mtime_ns}_{stat.st_size}".encode("ascii")
    return _prefix(path) + hashlib.sha256(metadata).hexdigest()[:32]


def _cache_path(key: str) -> str:
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in key)
    path = cache_dir() / f"{safe}.json"
    if path.is_symlink():
        raise ValueError("Invalid cache file")
    return path


def get_cached(key: str) -> Optional[dict[str, Any]]:
    """Return cached JSON payload or None if missing/invalid."""
    path = _cache_path(key)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (json.JSONDecodeError, OSError):
        return None


def set_cached(key: str, data: dict[str, Any]) -> None:
    """Persist JSON payload to cache."""
    temporary = None
    try:
        os.makedirs(cache_dir(), exist_ok=True)
        path = _cache_path(key)
        with tempfile.NamedTemporaryFile(dir=cache_dir(), mode="w", encoding="utf-8", delete=False) as handle:
            temporary = handle.name
            json.dump(data, handle, default=str, allow_nan=False)
        os.replace(temporary, path)
    except OSError:
        # Caching is optional, callers still have the computed result.
        pass
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def invalidate_dataset(path: str) -> None:
    """Remove cache entries for a dataset basename (best-effort)."""
    if not os.path.isdir(cache_dir()):
        return
    prefix = _prefix(path)
    for filename in os.listdir(cache_dir()):
        if filename.startswith(prefix):
            try:
                os.remove(os.path.join(cache_dir(), filename))
            except OSError:
                pass
