"""Cover art is re-fetched (network) or re-decoded (local file) every time a
track is shown. A disk cache makes repeat views instant and offline.

The cache key must ignore volatile session credentials (Subsonic t/s,
Ampache auth) so a rescan or restart still hits the same entry, while
different albums keep different entries. Local files key on path + mtime so
edited artwork invalidates.
"""
import os

from hicloudmp.core import cover_cache
from hicloudmp.core import metadata as metadata_mod
from hicloudmp.core.metadata import CoverArtWorker
from PIL import Image


class _Capture:
    def __init__(self):
        self.result = None

    def attach(self, worker):
        worker.finished.connect(self._on_finished)

    def _on_finished(self, data):
        self.result = data


def test_cache_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(cover_cache, "CACHE_DIR", str(tmp_path / "covers"))
    source = "https://srv/rest/getCoverArt.view?u=a&t=tok&s=salt&id=9"

    assert cover_cache.load(source, is_url=True) == b""
    assert cover_cache.save(source, is_url=True, data=b"\x89PNG cached") is True

    assert cover_cache.load(source, is_url=True) == b"\x89PNG cached"


def test_url_key_ignores_volatile_auth_params(tmp_path, monkeypatch):
    monkeypatch.setattr(cover_cache, "CACHE_DIR", str(tmp_path / "covers"))
    a = ("https://srv/rest/getCoverArt.view?u=a&t=tok1&s=salt1&id=9",
         "https://srv/rest/getCoverArt.view?u=a&t=tok2&s=salt2&id=9")
    k1 = cover_cache.cache_key(a[0], is_url=True)
    k2 = cover_cache.cache_key(a[1], is_url=True)
    assert k1 == k2, "a rescan changes the token/salt but not the artwork"

    other = "https://srv/rest/getCoverArt.view?u=a&t=tok1&s=salt1&id=10"
    assert cover_cache.cache_key(other, is_url=True) != k1


def test_local_key_changes_with_mtime(tmp_path, monkeypatch):
    monkeypatch.setattr(cover_cache, "CACHE_DIR", str(tmp_path / "covers"))
    f = tmp_path / "song.mp3"
    f.write_bytes(b"x")
    k1 = cover_cache.cache_key(str(f))
    os.utime(f, (1, 1))
    k2 = cover_cache.cache_key(str(f))
    assert k1 != k2, "re-tagged artwork must not reuse the old cache entry"


def test_worker_uses_cache_and_skips_extraction(monkeypatch, tmp_path):
    monkeypatch.setattr(cover_cache, "CACHE_DIR", str(tmp_path / "covers"))
    cover_cache.save("C:/music/song.mp3", is_url=False,
                     data=b"\x89PNG from-cache")
    called = []

    def fake_extract(source, is_url=False, **_kw):
        called.append(source)
        return Image.new("RGB", (4, 4))

    monkeypatch.setattr(metadata_mod.CoverExtractor, "extract_cover", fake_extract)

    worker = CoverArtWorker("C:/music/song.mp3", is_url=False)
    cap = _Capture()
    cap.attach(worker)
    worker.run()

    assert called == [], "cache hit must not touch the extractor"
    assert cap.result == b"\x89PNG from-cache"


def test_worker_writes_cache_after_extraction(monkeypatch, tmp_path):
    monkeypatch.setattr(cover_cache, "CACHE_DIR", str(tmp_path / "covers"))
    img = Image.new("RGB", (5, 5), (1, 2, 3))

    monkeypatch.setattr(metadata_mod.CoverExtractor, "extract_cover",
                        lambda source, is_url=False, **_kw: img)

    source = "https://srv/rest/getCoverArt.view?id=77"
    worker = CoverArtWorker(source, is_url=True)
    cap = _Capture()
    cap.attach(worker)
    worker.run()

    assert cap.result and cap.result.startswith(b"\x89PNG")
    assert cover_cache.load(source, is_url=True) == cap.result


def test_cache_prunes_old_entries(tmp_path, monkeypatch):
    monkeypatch.setattr(cover_cache, "CACHE_DIR", str(tmp_path / "covers"))
    monkeypatch.setattr(cover_cache, "_MAX_FILES", 4)
    monkeypatch.setattr(cover_cache, "_PRUNE_TO", 2)
    for i in range(4):
        cover_cache.save(f"https://srv/art?id={i}", is_url=True,
                         data=b"\x89PNG" + bytes([i]))
    assert len(os.listdir(cover_cache.CACHE_DIR)) <= 4

    cover_cache.save("https://srv/art?id=new", is_url=True, data=b"\x89PNG new")
    assert len(os.listdir(cover_cache.CACHE_DIR)) <= 4
