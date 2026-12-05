"""Instant library: the scan index is cached on disk, rendered before the
background rescan finishes, then replaced by the fresh result.

The cache must never resurrect deleted files (the rescan prunes tags) and
must be ignored when the media-folder set changed.
"""

import json
import os

from hicloudmp.ui import player as player_mod
from hicloudmp.core.library_store import LibraryStore


def test_library_store_snapshot_roundtrip():
    store = LibraryStore()
    store.add_folder("/m", ["sub"])
    store.add_tree_files("/m", ["/m/a.mp3", "/m/b.mp3"])
    store.add_indexed(["/m/a.mp3", "/m/b.mp3", "/m/sub/c.mp3"])
    store.add_tags([("/m/a.mp3", "A", "Ar", "Al")])

    data = store.to_dict(["/m"])
    restored = LibraryStore.from_dict(data)

    assert restored.local_tree_data() == store.local_tree_data()
    assert restored.local_count() == 3
    assert restored.tags("/m/a.mp3") == ("A", "Ar", "Al")
    assert restored.search_local("a.mp3") == ["/m/a.mp3"]


def test_begin_rescan_keeps_display_rows_but_clears_the_index():
    """The cached tree stays on screen while the rescan runs; only the
    search index restarts so deleted files disappear."""
    store = LibraryStore()
    store.add_folder("/m", [])
    store.add_tree_files("/m", ["/m/a.mp3"])
    store.add_indexed(["/m/a.mp3"])
    store.add_tags([("/m/a.mp3", "A", "Ar", "Al")])

    store.begin_rescan()

    assert store.local_tree_data()["/m"]["files"] == ["/m/a.mp3"]
    assert store.local_count() == 0
    assert store.tags("/m/a.mp3") == ("A", "Ar", "Al")
    store.add_indexed(["/m/b.mp3"])
    assert store.local_count() == 1


def test_prune_tags_drops_files_missing_from_the_fresh_scan():
    store = LibraryStore()
    store.add_tags([("/m/a.mp3", "A", "", ""),
                    ("/m/deleted.mp3", "Gone", "", "")])
    store.add_indexed(["/m/a.mp3"])

    store.prune_tags()

    assert store.tags("/m/a.mp3") == ("A", "", "")
    assert store.tags("/m/deleted.mp3") == ("", "", "")


def test_load_library_cache_restores_the_tree(music_player, monkeypatch, tmp_path):
    mp = music_player
    cache = tmp_path / "library_cache.json"
    monkeypatch.setattr(player_mod, "LIBRARY_CACHE_FILE", str(cache))
    mp.media_folders = ["/m"]
    cache.write_text(json.dumps({
        "version": LibraryStore.VERSION,
        "media_folders": ["/m"],
        "folders": {"/m": {"subdirs": [], "files": ["/m/a.mp3"]}},
        "all": ["/m/a.mp3"],
        "tags": {"/m/a.mp3": ["A", "Ar", "Al"]},
    }), encoding="utf-8")

    mp._load_library_cache()

    assert mp.library_store.local_count() == 1
    assert mp.library_store.tags("/m/a.mp3") == ("A", "Ar", "Al")
    assert mp._library_cache_loaded is True


def test_library_cache_is_ignored_when_folders_changed(music_player,
                                                       monkeypatch, tmp_path):
    mp = music_player
    cache = tmp_path / "library_cache.json"
    monkeypatch.setattr(player_mod, "LIBRARY_CACHE_FILE", str(cache))
    mp.media_folders = ["/new"]
    cache.write_text(json.dumps({
        "version": LibraryStore.VERSION,
        "media_folders": ["/old"],
        "folders": {"/old": {"subdirs": [], "files": ["/old/a.mp3"]}},
        "all": ["/old/a.mp3"],
        "tags": {},
    }), encoding="utf-8")

    mp._load_library_cache()

    assert mp.library_store.local_count() == 0
    assert mp._library_cache_loaded is False


def test_save_library_cache_writes_an_atomic_snapshot(music_player,
                                                      monkeypatch, tmp_path):
    mp = music_player
    cache = tmp_path / "library_cache.json"
    monkeypatch.setattr(player_mod, "LIBRARY_CACHE_FILE", str(cache))
    mp.media_folders = ["/m"]
    mp.library_store.reset()
    mp.library_store.add_folder("/m", [])
    mp.library_store.add_tree_files("/m", ["/m/a.mp3"])
    mp.library_store.add_indexed(["/m/a.mp3"])

    mp._save_library_cache()

    data = json.loads(cache.read_text(encoding="utf-8"))
    assert data["media_folders"] == ["/m"]
    assert data["folders"]["/m"]["files"] == ["/m/a.mp3"]
    assert not os.path.exists(str(cache) + ".tmp")
