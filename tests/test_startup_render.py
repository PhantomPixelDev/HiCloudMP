"""Startup loads several data files back-to-back (media folders, clouds,
playlists, library cache). Each used to rebuild the whole library tree; now
the renders are coalesced into one after all data is in.
"""


def test_library_render_is_coalesced_while_suspended(music_player, monkeypatch):
    mp = music_player
    calls = []
    monkeypatch.setattr(mp.library_mgr, "update_library_tree",
                        lambda: calls.append(1))
    mp._library_render_suspended = True
    mp._library_render_dirty = False

    mp.update_library_tree()
    mp.update_library_tree()
    mp.update_library_tree()

    assert calls == [], "suspended renders must not touch the tree"
    assert mp._library_render_dirty is True

    mp._flush_library_render()

    assert calls == [1], "all deferred requests collapse into one render"
    assert mp._library_render_dirty is False


def test_flush_without_pending_render_is_a_noop(music_player, monkeypatch):
    mp = music_player
    calls = []
    monkeypatch.setattr(mp.library_mgr, "update_library_tree",
                        lambda: calls.append(1))
    mp._library_render_suspended = False
    mp._library_render_dirty = False

    mp._flush_library_render()

    assert calls == []


def test_construction_leaves_rendering_enabled(music_player):
    mp = music_player
    assert mp._library_render_suspended is False
    assert mp._library_render_dirty is False
