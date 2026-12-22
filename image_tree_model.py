# This class is used to implement a Model/View Architecture.
# It keeps a data structure holding each image's file info and tags, so the view
# doesn't have to open every image every time it repaints.
# The files are read by a background ScanJob (workers.py), which feeds rows in via append_rows.
# Only the main thread may call these methods.
import os
import re
import unicodedata

from PyQt6.QtCore import QAbstractItemModel, QAbstractTableModel, QDateTime, QDir, QLocale, QModelIndex, Qt, pyqtSignal

COLUMNS = ("Fitxer", "Carpeta", "Mida", "Darrera modificació", "Etiquetes")
FOLDER_COLUMN = 1   # The window hides it when all the images are in one folder
SIZE_COLUMN = 2
DATE_COLUMN = 3
TAGS_COLUMN = 4
CATALAN = QLocale(QLocale.Language.Catalan, QLocale.Country.Spain)  # Decimal comma, Catalan month names


def size_text(size):
    """46587 -> "45,5 kB" (1 kB = 1024 bytes, as in Windows Explorer)."""
    return CATALAN.formattedDataSize(size, 1, QLocale.DataSizeFormat.DataSizeTraditionalFormat)


def date_text(mtime, full=False):
    """03/12/2026 17:18, or "dijous, 3 de desembre de 2026, 17:18:00" with full."""
    pattern = "dddd, d MMMM 'de' yyyy, HH:mm:ss" if full else "dd/MM/yyyy HH:mm"
    return CATALAN.toString(QDateTime.fromMSecsSinceEpoch(round(mtime * 1000)), pattern)


def natural_key(text):
    """For sorting like Windows Explorer: numbers by their value ("2" before "10"), capitals and
    small letters together, and accented letters next to plain ones ("é" with "e", not after "z")."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    parts = re.split(r"(\d+)", plain)  # Text, number, text, number...: always in the same places
    return tuple(int(part) if index % 2 else part for index, part in enumerate(parts)), text


def folder_names(folders):
    """Short text to show for each folder: its name, or its full path if another one has the same name."""
    names = {folder: os.path.basename(os.path.normpath(folder)) for folder in folders}
    used = [name.lower() for name in names.values()]
    return {folder: name if name and used.count(name.lower()) == 1 else QDir.toNativeSeparators(folder)
            for folder, name in names.items()}  # Drives (C:/) have no name


class ImageTreeModel(QAbstractTableModel):
    # A tags cell was edited in the table: row, typed text. The model doesn't change itself:
    # the window writes the tags to the file and the row is updated once they are saved.
    tags_edited = pyqtSignal(int, str)

    def __init__(self):
        super().__init__()
        self.images = []        # [{"root", "folder", "name", "size", "mtime", "tags": [..]}]
        self.folders = []       # One, or several when searching
        self.subfolders = False # Whether their subfolders are included
        self._folder_names = {}
        self.search = None      # The TagSearch the folders are filtered by, if any
        self._rows = {}         # path -> row, to find a row from a background job's result
        self.sort_column = 0    # The list is kept in this order (sort() changes it); by name to start with
        self.sort_order = Qt.SortOrder.AscendingOrder

    # --- Required Qt methods -------------------------------------------------
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.images)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        item = self.images[index.row()]
        if role == Qt.ItemDataRole.EditRole and index.column() == TAGS_COLUMN:
            return ", ".join(item["tags"])  # What the inline editor starts with
        if role == Qt.ItemDataRole.ToolTipRole:
            if index.column() == FOLDER_COLUMN:
                return QDir.toNativeSeparators(item["folder"])
            if index.column() == SIZE_COLUMN:
                return f"{CATALAN.toString(item['size'])} bytes"  # The exact size: 46.587 bytes
            if index.column() == DATE_COLUMN:
                return date_text(item["mtime"], full=True)
            if index.column() == TAGS_COLUMN and item["tags"]:
                return ", ".join(item["tags"])  # All of them, also those the column has no room for
            return None
        if role == Qt.ItemDataRole.TextAlignmentRole and index.column() == SIZE_COLUMN:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter  # Like Windows Explorer
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        column = index.column()
        if column == 0:
            return item["name"]
        if column == FOLDER_COLUMN:
            return self.folder_text(item)
        if column == SIZE_COLUMN:
            return size_text(item["size"])
        if column == DATE_COLUMN:
            return date_text(item["mtime"])
        if column == TAGS_COLUMN:
            return ", ".join(item["tags"])
        return None

    def flags(self, index):
        flags = super().flags(index)
        if index.isValid() and index.column() == TAGS_COLUMN:
            flags |= Qt.ItemFlag.ItemIsEditable  # Only the tags can be edited inline
        return flags

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        """The inline editor was closed with a new text: hands it to the window (tags_edited)."""
        if role != Qt.ItemDataRole.EditRole or not index.isValid() or index.column() != TAGS_COLUMN:
            return False
        self.tags_edited.emit(index.row(), value)
        return False  # Nothing changed yet: the row is updated once the file is saved

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return COLUMNS[section]
        return None

    # --- Loading -------------------------------------------------------------
    def reset(self, folders, search=None, subfolders=False):
        """Empties the table for other folders (or another search); a ScanJob then fills it."""
        self.beginResetModel()
        self.folders = folders
        self.subfolders = subfolders
        self._folder_names = folder_names(folders)
        self.search = search
        self.images = []
        self._rows = {}
        self.endResetModel()

    def append_rows(self, batch):
        """Adds a batch of rows read by a ScanJob, then puts them in their place in the order."""
        if not batch:
            return
        first = len(self.images)
        self.beginInsertRows(QModelIndex(), first, first + len(batch) - 1)
        self.images.extend(batch)
        for row in range(first, len(self.images)):
            self._rows[self.path(row)] = row
        self.endInsertRows()
        self.sort(self.sort_column, self.sort_order)

    # --- Sorting -------------------------------------------------------------
    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        """Puts the rows in the order of column (the view calls it when a header is clicked).
        Selection and current row follow their images. Edits don't re-sort: a row doesn't move away
        while it is being worked on, until the next click or the next rows arriving."""
        self.sort_column, self.sort_order = column, order
        if len(self.images) < 2:
            return
        hint = QAbstractItemModel.LayoutChangeHint.VerticalSortHint
        self.layoutAboutToBeChanged.emit([], hint)
        old = self.images
        order_of_rows = sorted(range(len(old)), key=lambda row: self.sort_key(old[row], column),
                               reverse=order == Qt.SortOrder.DescendingOrder)
        new_row = {old_row: row for row, old_row in enumerate(order_of_rows)}
        self.images = [old[row] for row in order_of_rows]
        self._rows = {self.path(row): row for row in range(len(self.images))}
        moved = self.persistentIndexList()  # The selection, the current row...
        self.changePersistentIndexList(moved, [self.index(new_row[index.row()], index.column()) for index in moved])
        self.layoutChanged.emit([], hint)

    def sort_key(self, item, column):
        name = natural_key(item["name"])
        if column == FOLDER_COLUMN:
            return natural_key(self.folder_text(item)), name
        if column == SIZE_COLUMN:
            return item["size"], name
        if column == DATE_COLUMN:
            return item["mtime"], name
        if column == TAGS_COLUMN:
            return not item["tags"], natural_key(", ".join(item["tags"])), name  # Untagged after the rest
        return name, natural_key(self.folder_text(item))  # Same name in two folders: by folder

    # --- Helpers -------------------------------------------------------------
    def folder_text(self, item):
        """Where an image is, starting from the folder the user chose: Holidays, Holidays/2024..."""
        name = self._folder_names[item["root"]]
        if item["folder"] == item["root"]:
            return name
        return os.path.join(name, os.path.relpath(item["folder"], item["root"]))

    def path(self, row):
        return os.path.join(self.images[row]["folder"], self.images[row]["name"])

    def tags(self, row):
        return self.images[row]["tags"]

    def row_of(self, path):
        """The row showing this file (a path given by path()), or None if it isn't in the table (anymore)."""
        return self._rows.get(path)

    def set_tags(self, row, tags, size, mtime):
        """Updates a row after its tags were changed on disk."""
        item = self.images[row]
        item["tags"], item["size"], item["mtime"] = tags, size, mtime
        self.dataChanged.emit(self.index(row, 0), self.index(row, len(COLUMNS) - 1))

    def drop_non_matching(self):
        """In search mode, removes the rows that no longer match the search."""
        if not self.search:
            return
        for row in reversed(range(len(self.images))):
            if not self.search.matches(self.images[row]["tags"]):
                self.beginRemoveRows(QModelIndex(), row, row)
                del self.images[row]
                self.endRemoveRows()
        self._rows = {self.path(row): row for row in range(len(self.images))}
