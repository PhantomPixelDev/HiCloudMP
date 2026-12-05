"""In-memory library model.

The library tree renders from this store; the store is filled by
LibraryScanWorker (background thread). Nothing here touches the
filesystem on the UI thread, and search reads the index, never the disk.

The store can be snapshotted to disk so the next launch renders the
library immediately while the background rescan refreshes it.
"""


class LibraryStore:
    """Local library data: tree-shaped (per media folder) + a flat search
    index of every music file found recursively."""

    VERSION = 1

    def __init__(self):
        self.reset()

    def reset(self):
        self._folders = {}   # folder path -> {"subdirs": [names], "files": [paths]}
        self._all = []       # every music file path found recursively
        self._all_set = set()
        self._tags = {}      # path -> (title, artist, album) from the scan

    def begin_rescan(self):
        """Start a fresh scan while keeping the cached rows on screen.

        The tree data stays until each folder is re-registered by the
        worker; the search index restarts so deleted files cannot survive
        the refresh. Tags are pruned when the scan finishes.
        """
        self._all = []
        self._all_set = set()

    # -------------------------------------------------- snapshot
    def to_dict(self, media_folders=None):
        """JSON-safe snapshot for the startup cache."""
        return {
            "version": self.VERSION,
            "media_folders": list(media_folders or []),
            "folders": {f: {"subdirs": list(v["subdirs"]),
                            "files": list(v["files"])}
                        for f, v in self._folders.items()},
            "all": list(self._all),
            "tags": {p: list(t) for p, t in self._tags.items()},
        }

    @classmethod
    def from_dict(cls, data):
        """Restore a snapshot; malformed fields degrade to an empty store."""
        store = cls()
        if not isinstance(data, dict) or data.get("version") != cls.VERSION:
            return store
        folders = data.get("folders")
        if isinstance(folders, dict):
            for folder, entry in folders.items():
                if not isinstance(folder, str) or not isinstance(entry, dict):
                    continue
                subdirs = [s for s in (entry.get("subdirs") or [])
                           if isinstance(s, str)]
                files = [f for f in (entry.get("files") or [])
                         if isinstance(f, str)]
                store._folders[folder] = {"subdirs": subdirs, "files": files}
        for path in data.get("all") or []:
            if isinstance(path, str):
                store.add_indexed([path])
        tags = data.get("tags")
        if isinstance(tags, dict):
            for path, values in tags.items():
                if isinstance(path, str) and isinstance(values, (list, tuple)) \
                        and len(values) == 3:
                    store._tags[path] = tuple(str(v or "") for v in values)
        return store

    # -------------------------------------------------- worker callbacks
    def add_folder(self, folder, subdirs):
        """(Re)register a media folder; a rescan replaces its entry."""
        self._folders[folder] = {"subdirs": list(subdirs or []), "files": []}

    def add_tree_files(self, folder, chunk):
        entry = self._folders.get(folder)
        if entry is not None and chunk:
            entry["files"].extend(chunk)

    def add_indexed(self, paths):
        if not paths:
            return
        for path in paths:
            if path not in self._all_set:
                self._all_set.add(path)
                self._all.append(path)

    def add_tags(self, pairs):
        """Cache (path, title, artist, album) produced by the scan worker.

        Everything UI-side (tree labels, queue cells, playlist sort) reads
        tags from this cache so no code path ever parses a file on the UI
        thread. A missing file simply has no entry."""
        for path, title, artist, album in pairs or []:
            self._tags[path] = (str(title or ""), str(artist or ""),
                                str(album or ""))

    def prune_tags(self):
        """Drop cached tags for files the fresh scan no longer sees."""
        stale = [p for p in self._tags if p not in self._all_set]
        for path in stale:
            self._tags.pop(path, None)
        return len(stale)

    # ------------------------------------------------------------- reads
    def tags(self, path):
        """(title, artist, album) cache entry for a path, neutral if absent."""
        return self._tags.get(path, ("", "", ""))

    def local_tree_data(self):
        return {f: {"subdirs": list(v["subdirs"]), "files": list(v["files"])}
                for f, v in self._folders.items()}

    def local_count(self):
        return len(self._all)

    def search_local(self, term):
        """Case-insensitive basename substring match over the index."""
        term = (term or "").strip().lower()
        if not term:
            return []
        import os
        return [p for p in self._all if term in os.path.basename(p).lower()]
