"""The queue is a real table now: click a column header to sort, click again
to reverse. The combo box stays as the explicit "Original" control, and the
header indicator shows what the current order is.
"""
from PySide6.QtCore import Qt


def _seed(mp, rows):
    """rows: (title, artist, album) in load order, backed by a fake cloud
    catalog so queue_cells resolves real metadata cells."""
    mp.clouds = [{"name": "Cloud", "files": [
        {"path": f"f/{i}.mp3", "name": t, "artist": a, "album": al}
        for i, (t, a, al) in enumerate(rows)]}]
    mp.playlist = [{"type": "cloud", "cloud_idx": 0, "file_idx": i}
                   for i in range(len(rows))]
    w = mp.playlist_widget
    w.clear()
    for i in range(len(rows)):
        w.addQueueRow(*mp.meta.queue_cells(mp.playlist[i]))


def _titles(mp):
    return [mp.playlist_widget.item(i).text(0)
            for i in range(mp.playlist_widget.count())]


def test_header_click_sorts_by_artist_then_reverses(music_player):
    mp = music_player
    _seed(mp, [("Bravo", "Zed", "X"), ("Alpha", "Amy", "Y"),
               ("Charlie", "Moe", "Z")])
    header = mp.playlist_widget.header()

    mp._on_queue_header_clicked(1)          # Artist ascending
    assert _titles(mp) == ["Alpha", "Charlie", "Bravo"]
    assert header.sortIndicatorSection() == 1
    assert header.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder

    mp._on_queue_header_clicked(1)          # same column -> descending
    assert _titles(mp) == ["Bravo", "Charlie", "Alpha"]
    assert header.sortIndicatorOrder() == Qt.SortOrder.DescendingOrder


def test_header_click_syncs_the_sort_combo(music_player):
    mp = music_player
    _seed(mp, [("B", "Y", "Two"), ("A", "X", "One")])

    mp._on_queue_header_clicked(2)          # Album
    assert mp.playlist_sort_combo.currentText() == "Album"
    mp._on_queue_header_clicked(0)          # Title
    assert mp.playlist_sort_combo.currentText() == "Title"


def test_choosing_a_combo_mode_resets_direction(music_player):
    mp = music_player
    _seed(mp, [("B", "Y", "Two"), ("A", "X", "One")])

    mp._on_queue_header_clicked(0)
    mp._on_queue_header_clicked(0)          # descending
    assert mp._queue_sort_desc is True

    combo = mp.playlist_sort_combo
    combo.setCurrentIndex(combo.findText("Artist"))
    assert mp._queue_sort_desc is False, "a fresh mode starts ascending"
    assert _titles(mp) == ["A", "B"]


def test_original_mode_hides_the_sort_indicator(music_player):
    mp = music_player
    _seed(mp, [("B", "", ""), ("A", "", "")])
    mp._on_queue_header_clicked(0)
    assert mp.playlist_widget.header().isSortIndicatorShown() is True

    combo = mp.playlist_sort_combo
    combo.setCurrentIndex(combo.findText("Original"))
    assert mp.playlist_widget.header().isSortIndicatorShown() is False


def test_clicking_album_header_keeps_artist_as_tiebreaker(music_player):
    mp = music_player
    _seed(mp, [("B", "Zed", "Same"), ("A", "Amy", "Same"),
               ("C", "Moe", "Other")])

    mp._on_queue_header_clicked(2)          # Album asc, artist tiebreak

    assert _titles(mp) == ["C", "A", "B"]


def test_queue_rows_have_tooltips_and_alternating_colors(music_player):
    mp = music_player
    _seed(mp, [("Spend It", "Skillibeng", "Mr. Villain")])

    row = mp.playlist_widget.item(0)
    assert row.toolTip(0) == "Spend It"
    assert row.toolTip(1) == "Skillibeng"
    assert row.toolTip(2) == "Mr. Villain"
    assert mp.playlist_widget.alternatingRowColors() is True


def test_startup_paths_use_metadata_cells(music_player, tmp_path):
    mp = music_player
    song = tmp_path / "song.mp3"
    song.write_bytes(b"")
    mp.library_store.add_tags([(str(song), "Song", "Artist", "Album")])

    mp._apply_startup_paths([str(song)])

    row = mp.playlist_widget.item(0)
    assert (row.text(0), row.text(1), row.text(2)) == \
        ("Song", "Artist", "Album")
