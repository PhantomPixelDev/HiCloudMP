"""Disk cache for cover art (PNG payloads).

Every track change used to re-download artwork (cloud) or re-decode it from
the file (local). The cache makes repeat views instant and lets artwork
survive an offline restart.

Keys:
- URL: scheme/host/path plus query params, minus volatile session
  credentials (Subsonic ``t``/``s``, Ampache ``auth``). A rescan changes
  those but not the artwork, so the entry still hits.
- Local file: absolute path + mtime + size, so re-tagged artwork invalidates.

The cache is best-effort: any I/O error simply falls through to extraction.
"""
import hashlib
import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from platformdirs import user_cache_dir

CACHE_DIR = os.path.join(user_cache_dir("HiCloudMP", "HiCloudMP"), "covers")

# Session/credential params that must not split the cache key. Identity
# params (album id, user) stay, so different albums/accounts stay distinct.
_VOLATILE_PARAMS = {"auth", "t", "s", "p", "token", "salt",
                    "password", "passphrase"}

_MAX_FILES = 800
_PRUNE_TO = 600


def _dir():
    return CACHE_DIR


def _normalized_url(url):
    """URL identity without volatile credentials, stable param order."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.port:
            host = f"{host}:{parts.port}"
        query = [(k, v) for k, v in parse_qsl(parts.query,
                                              keep_blank_values=True)
                 if k.lower() not in _VOLATILE_PARAMS]
        query.sort()
        return urlunsplit((parts.scheme.lower(), host, parts.path,
                           urlencode(query), ""))
    except Exception:
        return url or ""


def cache_key(source, is_url=False):
    """Stable hash for one artwork source; "" for an empty source."""
    source = source or ""
    if not source:
        return ""
    if is_url:
        ident = "url:" + _normalized_url(source)
    else:
        path = os.path.normcase(os.path.abspath(source))
        try:
            st = os.stat(source)
            ident = f"file:{path}:{st.st_mtime_ns}:{st.st_size}"
        except OSError:
            ident = "file:" + path
    return hashlib.sha256(ident.encode("utf-8", "replace")).hexdigest()


def cache_path(source, is_url=False):
    key = cache_key(source, is_url)
    return os.path.join(_dir(), key + ".png") if key else ""


def load(source, is_url=False):
    """Cached PNG bytes for a source, or b"" on a miss/error."""
    path = cache_path(source, is_url)
    if not path:
        return b""
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return b""


def save(source, is_url=False, data=b""):
    """Atomically store PNG bytes; False when there is nothing to store."""
    if not data:
        return False
    path = cache_path(source, is_url)
    if not path:
        return False
    tmp = path + ".tmp"
    try:
        os.makedirs(_dir(), exist_ok=True)
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        _prune()
        return True
    except OSError:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass
        return False


def _prune():
    """Keep the cache bounded: drop the oldest entries past the cap."""
    try:
        entries = []
        for name in os.listdir(_dir()):
            if name.endswith(".tmp"):
                continue
            path = os.path.join(_dir(), name)
            try:
                entries.append((os.path.getmtime(path), path))
            except OSError:
                pass
        if len(entries) <= _MAX_FILES:
            return
        entries.sort()
        for _mtime, path in entries[:len(entries) - _PRUNE_TO]:
            try:
                os.unlink(path)
            except OSError:
                pass
    except OSError:
        pass
