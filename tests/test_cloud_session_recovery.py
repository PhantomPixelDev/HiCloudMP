"""Cloud playback resilience.

Ampache catalog stream URLs embed a session token. The catalog is saved to
disk, so the token is stale by the next launch (the server answers HTTP 200
with an XML ``invalid session token`` error, FFmpeg reports "Invalid data",
and the old code skipped through the whole queue). These tests pin the
recovery contract: rebuild the stream URL with a fresh token at play time,
never retry EndOfMedia, and stop the skip-storm after a second dead track.
"""

import time

from PySide6.QtMultimedia import QMediaPlayer

from hicloudmp.ui import player as player_mod


class _FakeAmpacheResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


def _ampache_config():
    return {
        "ampache_url": "https://srv/apps/music/ampache",
        "ampache_user": "Admin",
        "ampache_password": "pw-of-test",
    }


def _fake_handshake(monkeypatch, token="FRESHTOKEN"):
    """Patch requests.get so only the handshake succeeds; return its calls."""
    from hicloudmp.cloud import cloud_handlers as ch

    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append({"url": url, "params": dict(params or {})})
        if params and params.get("action") == "handshake":
            return _FakeAmpacheResponse(f"<root><auth>{token}</auth></root>")
        raise AssertionError(f"unexpected request: {url} {params}")

    monkeypatch.setattr(ch.requests, "get", fake_get)
    return calls


def test_ampache_catalog_stores_song_id(monkeypatch):
    """The id is what lets playback rebuild a URL after the token expires."""
    from hicloudmp.cloud import cloud_handlers as ch

    catalog = (
        '<root><auth>t0k</auth>'
        '<song id="42"><title>Song A</title><artist><name>Ar</name></artist>'
        '<album><name>Al</name></album>'
        '<url>https://srv/xml?action=stream&amp;auth=t0k&amp;id=42</url></song>'
        '</root>'
    )

    def fake_get(url, params=None, timeout=None):
        if params and params.get("action") == "handshake":
            return _FakeAmpacheResponse(catalog)
        if params and params.get("action") == "songs":
            return _FakeAmpacheResponse(
                catalog if not params.get("offset") else "<root/>")
        raise AssertionError(params)

    monkeypatch.setattr(ch.requests, "get", fake_get)
    h = ch.AmpacheHandler(_ampache_config())
    h.scan()
    assert h.get_links()[0]["id"] == "42"


def test_ampache_stream_url_reauthenticates_with_fresh_token(monkeypatch):
    """A saved URL with a dead token must be rebuilt, not reused."""
    from hicloudmp.cloud import cloud_handlers as ch

    calls = _fake_handshake(monkeypatch, "FRESHTOKEN")
    h = ch.AmpacheHandler(_ampache_config())

    url = h.stream_url({
        "id": "42",
        "url": "https://srv/xml?action=stream&auth=STALE&id=42",
    })

    assert "action=stream" in url and "id=42" in url
    assert "auth=FRESHTOKEN" in url
    assert "STALE" not in url
    assert len(calls) == 1
    assert calls[0]["params"]["action"] == "handshake"


def test_ampache_stream_url_reuses_a_fresh_token(monkeypatch):
    """One handshake serves many tracks; playback must not re-auth per song."""
    from hicloudmp.cloud import cloud_handlers as ch

    calls = _fake_handshake(monkeypatch)
    h = ch.AmpacheHandler(_ampache_config())
    h.token = "TOK"
    h._token_at = time.time()

    u1 = h.stream_url({"id": "1"})
    u2 = h.stream_url({"id": "2"})

    assert "id=1" in u1 and "id=2" in u2
    assert calls == [], "a fresh token must not re-handshake per track"


def test_ampache_stream_url_refreshes_a_stale_token(monkeypatch):
    """A token older than the TTL is refreshed even if playback has not
    failed yet, so the first track after a long idle still plays."""
    from hicloudmp.cloud import cloud_handlers as ch

    calls = _fake_handshake(monkeypatch, "NEWTOK")
    h = ch.AmpacheHandler(_ampache_config())
    h.token = "OLDTOK"
    h._token_at = time.time() - ch.AmpacheHandler.TOKEN_TTL - 1

    url = h.stream_url({"id": "9"})

    assert "auth=NEWTOK" in url
    assert len(calls) == 1


def test_ampache_stream_url_derives_song_id_from_legacy_saved_url(monkeypatch):
    """Catalogs saved before ids were stored must heal without a rescan."""
    from hicloudmp.cloud import cloud_handlers as ch

    _fake_handshake(monkeypatch, "NEWTOK")
    h = ch.AmpacheHandler(_ampache_config())

    url = h.stream_url({
        "url": "https://srv/xml?action=stream&auth=OLD&id=99",
    })

    assert "id=99" in url and "auth=NEWTOK" in url


def test_play_cloud_file_ampache_resolves_a_fresh_url(music_player, monkeypatch, qtbot):
    """The player must ask the provider for a fresh URL before handing it to
    the media backend (the saved one may be days old)."""
    mp = music_player
    mp.clouds = [{
        "type": "ampache", "name": "NC", "config": _ampache_config(),
        "files": [{
            "path": "Ar/Al/Track", "id": "42",
            "url": "https://srv/xml?action=stream&auth=STALE&id=42",
            "name": "Track", "artist": "Ar", "album": "Al",
        }],
    }]
    _fake_handshake(monkeypatch, "FRESHTOKEN")
    played = []
    monkeypatch.setattr(mp, "_play_stream",
                        lambda url, name, *a, **k: played.append(url))

    mp.play_cloud_file(0, 0)
    qtbot.waitUntil(lambda: bool(played), timeout=3000)

    assert "auth=FRESHTOKEN" in played[0]
    assert "STALE" not in played[0]


def test_second_consecutive_stream_failure_stops_the_skip_storm(
        music_player, monkeypatch):
    """A dead server must not auto-advance through 1,500 tracks. Two dead
    tracks in a row stop the queue with one clear message."""
    mp = music_player
    mp.playlist = ["http://dead.example/x.mp3", "http://dead.example/y.mp3"]
    mp.current_index = 0
    mp._stream_fail_streak = 1
    mp._reset_stream_retry()
    mp._stream_retry["attempts"] = player_mod.STREAM_MAX_RETRIES
    mp._stream_retry["url"] = mp.playlist[0]
    mp._stream_retry["name"] = "x.mp3"
    played = []
    monkeypatch.setattr(mp, "play",
                        lambda: played.append(mp.current_index), raising=False)

    mp._schedule_stream_retry(mp.playlist[0], "x.mp3")

    assert played == [], "a second dead track must not advance the queue"
    assert mp.current_index == 0
    assert "stopped" in mp.status_bar.currentMessage().lower()


def test_app_wide_invalid_media_does_not_skip_while_stream_retry_owns_it(
        music_player, monkeypatch):
    """Both the app-wide handler and the stream handler used to react to
    InvalidMedia: the app-wide one skipped while the stream one retried,
    producing overlapping tracks and a skip-storm."""
    mp = music_player
    mp.playlist = [{"type": "cloud", "cloud_idx": 0, "file_idx": 0},
                   "C:/next.mp3"]
    mp.current_index = 0
    mp._stream_status_handler = lambda status: None
    skipped = []
    monkeypatch.setattr(mp, "_skip_invalid_track", lambda: skipped.append(1))

    mp.on_media_status_changed(QMediaPlayer.MediaStatus.InvalidMedia)

    assert skipped == []


def test_stream_end_of_media_is_not_retried(music_player, monkeypatch):
    """EndOfMedia is the normal end of a track; retrying it fights the
    app-wide auto-advance and can start the track twice."""
    mp = music_player
    retries = []
    monkeypatch.setattr(mp, "_schedule_stream_retry",
                        lambda *a, **k: retries.append((a, k)))

    mp._on_stream_media_status(QMediaPlayer.MediaStatus.EndOfMedia)

    assert retries == []


def test_stream_success_clears_the_failure_streak(music_player):
    mp = music_player
    mp._stream_fail_streak = 2
    mp._stream_retry = {"attempts": 0, "url": None, "name": None}

    mp._on_stream_media_status(QMediaPlayer.MediaStatus.BufferedMedia)

    assert mp._stream_fail_streak == 0
