# This class is used to implement a Model/View Architecture.
# It keeps a data structure holding each image's file info and tags, so the view
# doesn't have to open every image every time it repaints.
# The files are read by a background ScanJob (workers.py), which feeds rows in via append_rows.
# Only the main thread may call these methods.
import os
import time

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt

from workers import has_tag

COLUMNS = ("Fitxer", "Mida (bytes)", "Darrera modificació", "Etiquetes")


class ImageTreeModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.images = []        # [{"name", "size", "mtime", "tags": [..]}]
        self.folder = None
        self.search = None      # Tag the current folder is filtered by, if any
        self._rows = {}         # name -> row, to find a row from a background job's result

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
    def reset(self, folder, search=None):
        """Empties the table for a new folder (or search); a ScanJob then fills it."""
        self.beginResetModel()
        self.folder = folder
        self.search = search
        self.images = []
        self._rows = {}
        self.endResetModel()

    def append_rows(self, batch):
        """Adds a batch of rows read by a ScanJob at the end of the table."""
        if not batch:
            return
        first = len(self.images)
        self.beginInsertRows(QModelIndex(), first, first + len(batch) - 1)
        for offset, item in enumerate(batch):
            self._rows[item["name"]] = first + offset
        self.images.extend(batch)
        self.endInsertRows()

    # --- Helpers -------------------------------------------------------------
    def path(self, row):
        return os.path.join(self.folder, self.images[row]["name"])

    def tags(self, row):
        return self.images[row]["tags"]

    def row_of(self, path):
        """The row showing this file, or None if it isn't in the table (anymore)."""
        return self._rows.get(os.path.basename(path))

    def set_tags(self, row, tags, size, mtime):
        """Updates a row after its tags were changed on disk."""
        item = self.images[row]
        item["tags"], item["size"], item["mtime"] = tags, size, mtime
        self.dataChanged.emit(self.index(row, 0), self.index(row, len(COLUMNS) - 1))

    def drop_non_matching(self):
        """In search mode, removes the rows that no longer have the searched tag."""
        if not self.search:
            return
        for row in reversed(range(len(self.images))):
            if not has_tag(self.images[row]["tags"], self.search):
                self.beginRemoveRows(QModelIndex(), row, row)
                del self.images[row]
                self.endRemoveRows()
        self._rows = {item["name"]: row for row, item in enumerate(self.images)}
