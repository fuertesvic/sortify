# This class is used to implement a Model/View Architecture.
# It keeps a data structure holding each image's file info and tags, so the view
# doesn't have to open every image every time it repaints.
import os
import time

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt

from metadata_manager import read_image

COLUMNS = ("Fitxer", "Mida (bytes)", "Darrera modificació", "Etiquetes")


class ImageTreeModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.images = []        # [{"name", "size", "mtime", "tags": [..]}]
        self.folder = None
        self.search = None      # Tag the current folder is filtered by, if any

    # --- Required Qt methods -------------------------------------------------
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.images)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        item = self.images[index.row()]
        column = index.column()
        if column == 0:
            return item["name"]
        if column == 1:
            return item["size"]
        if column == 2:
            return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(item["mtime"]))
        if column == 3:
            return ", ".join(item["tags"])
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return COLUMNS[section]
        return None

    # --- Loading -------------------------------------------------------------
    def load_folder(self, folder, search=None):
        """Reads every supported image in the folder (replacing the previous contents).
        If search is given, keeps only the images that have that tag."""
        self.beginResetModel()
        self.folder = folder
        self.search = search
        self.images = []
        # scandir gives size/mtime with the listing (free on Windows), no extra call per file
        with os.scandir(folder) as entries:
            files = sorted((e for e in entries if e.is_file()), key=lambda e: e.name)
        for entry in files:
            try:
                fmt, tags = read_image(entry.path)  # The only time the file is opened
            except Exception:
                continue  # Corrupt/unreadable image: skip it rather than crash
            if fmt is None:
                continue
            if search and not self._has_tag(tags, search):
                continue
            stat = entry.stat()
            self.images.append({"name": entry.name, "size": stat.st_size, "mtime": stat.st_mtime, "tags": tags})
        self.endResetModel()

    # --- Helpers -------------------------------------------------------------
    def path(self, row):
        return os.path.join(self.folder, self.images[row]["name"])

    def tags(self, row):
        return self.images[row]["tags"]

    def set_tags(self, row, tags):
        """Updates a row after its tags were changed on disk."""
        item = self.images[row]
        item["tags"] = tags
        stat = os.stat(self.path(row))
        item["size"], item["mtime"] = stat.st_size, stat.st_mtime
        self.dataChanged.emit(self.index(row, 0), self.index(row, len(COLUMNS) - 1))

    def drop_non_matching(self):
        """In search mode, removes the rows that no longer have the searched tag."""
        if not self.search:
            return
        for row in reversed(range(len(self.images))):
            if not self._has_tag(self.images[row]["tags"], self.search):
                self.beginRemoveRows(QModelIndex(), row, row)
                del self.images[row]
                self.endRemoveRows()

    @staticmethod
    def _has_tag(tags, tag):
        tag = tag.strip().lower()
        return any(t.lower() == tag for t in tags)
