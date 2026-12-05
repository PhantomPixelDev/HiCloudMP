"""The cloud tree used to create every account/folder/file row at startup
(1,500+ rows on a real catalog). Rows are now built when an account is
expanded, so startup renders the account names only.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTreeWidgetItem


def _cloud():
    return {
        "name": "Sub",
        "files": [
            {"path": "Music/Album/One.mp3", "name": "One",
             "artist": "Art", "album": "Al"},
            {"path": "Music/Album/Two.mp3", "name": "Two",
             "artist": "Art", "album": "Al"},
        ],
    }


def test_cloud_rows_are_built_only_when_expanded(music_player):
    mp = music_player
    mp.clouds = [_cloud()]
    mp.update_library_tree()

    tree = mp.library_tree
    cloud_root = tree.topLevelItem(2)
    account = cloud_root.child(0)

    assert account.text(0) == "Sub"
    assert account.childCount() == 0, "files must not be built eagerly"
    assert account.childIndicatorPolicy() == \
        QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator

    mp.library_mgr.on_library_item_expanded(account)

    assert account.childCount() == 1
    folder = account.child(0)
    assert folder.text(0) == "Music/Album"
    assert folder.childCount() == 2
    row = folder.child(0)
    assert (row.text(0), row.text(1), row.text(2)) == ("One", "Art", "Al")


def test_expanding_twice_does_not_duplicate_rows(music_player):
    mp = music_player
    mp.clouds = [_cloud()]
    mp.update_library_tree()
    account = mp.library_tree.topLevelItem(2).child(0)

    mp.library_mgr.on_library_item_expanded(account)
    first = account.childCount()
    mp.library_mgr.on_library_item_expanded(account)

    assert account.childCount() == first


def test_empty_account_has_no_expander(music_player):
    mp = music_player
    mp.clouds = [{"name": "Empty", "files": []}]
    mp.update_library_tree()

    account = mp.library_tree.topLevelItem(2).child(0)
    assert account.childCount() == 0
    assert account.childIndicatorPolicy() == \
        QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicatorWhenChildless


def test_search_results_are_not_lazy(music_player):
    """Search is a flat result list; it must show matches immediately."""
    mp = music_player
    mp.clouds = [_cloud()]
    mp.search_input.setText("One")
    mp.search_music()

    found = []

    def walk(item):
        data = item.data(0, Qt.UserRole)
        if data and data.get("type") == "cloud_file":
            found.append(item.text(0))
        for i in range(item.childCount()):
            walk(item.child(i))

    for i in range(mp.library_tree.topLevelItemCount()):
        walk(mp.library_tree.topLevelItem(i))

    assert "One.mp3 (Sub)" in found
