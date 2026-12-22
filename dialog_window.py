# Pop-up windows shown on top of the main window.
import os
import sys

from PyQt6.QtCore import QCollator, QDir, QPointF, QRectF, Qt
from PyQt6.QtGui import QAction, QFont, QIcon, QKeySequence, QPainter, QPalette, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem, QPushButton, QRadioButton, QVBoxLayout)

from cache import folder_key
from tag_completer import TagLineEdit
from workers import UNTAGGED_FOLDER, is_hidden


def breakable(path):
    """Lets a label wrap a long path after each separator (with invisible spaces)."""
    return path.replace(os.sep, os.sep + chr(0x200B))


class DialogWindow(QDialog):
    """Asks the user to type something (a tag). exec() returns Accepted/Rejected,
    get_user_input() returns the text."""

    def __init__(self, title, text, parent=None, known_tags=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.user_input = ""

        self.line_edit = TagLineEdit(known_tags, self)  # Suggests the tags already in use
        self.line_edit.setPlaceholderText("Etiqueta")
        self.hint_label = QLabel(self)  # Near-duplicate warning, shown only when there is one
        self.hint_label.setStyleSheet("color: gray; font-size: 9pt;")
        self.hint_label.setWordWrap(True)
        self.hint_label.hide()
        self.line_edit.hint_changed.connect(self.show_hint)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(text, self))
        layout.addWidget(self.line_edit)
        layout.addWidget(self.hint_label)
        layout.addWidget(buttons)

    def show_hint(self, text):
        self.hint_label.setText(text)
        self.hint_label.setVisible(bool(text))

    def submit(self):
        self.user_input = self.line_edit.text().strip()
        self.accept()

    def get_user_input(self):
        return self.user_input


def exact_icon(palette, on):
    """The "exact tag" icon: an underlined "ab", on a highlighted background when it is on."""
    size, scale = 16, 4  # Drawn larger than shown, so it stays sharp on high-resolution screens
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if on:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(palette.color(QPalette.ColorRole.Highlight))
        painter.drawRoundedRect(QRectF(0, 0, size, size), 3, 3)
    painter.setPen(QPen(palette.color(QPalette.ColorRole.HighlightedText if on else QPalette.ColorRole.Text), 1))
    font = QFont("Segoe UI")
    font.setPixelSize(10)
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, 11), Qt.AlignmentFlag.AlignCenter, "ab")
    painter.drawPolyline([QPointF(2, 11), QPointF(2, 13.5), QPointF(14, 13.5), QPointF(14, 11)])
    painter.end()
    return QIcon(pixmap)


class SearchDialog(DialogWindow):
    """Asks for the tags to search for, whether the images must have all of them or any (match_any),
    and whether the tags must be exactly those (exact). Up/Down switch between all and any, and Alt+W
    turns exact on and off (the icon in the text box), without leaving the text box."""

    def __init__(self, parent=None, known_tags=None):
        super().__init__("Cerca", "Introdueixi una o més etiquetes, separades amb comes:", parent, known_tags)
        self.all_button = QRadioButton("Imatges que les tinguin totes", self)
        self.any_button = QRadioButton("Imatges que en tinguin alguna", self)
        self.all_button.setChecked(True)
        self.exact_action = QAction(self)
        self.exact_action.setCheckable(True)
        self.exact_action.setShortcut("Alt+W")  # Like "Match Whole Word" in VS Code
        self.exact_action.toggled.connect(self.show_exact)
        self.line_edit.addAction(self.exact_action, QLineEdit.ActionPosition.TrailingPosition)
        self.show_exact()
        hint_label = QLabel("↑↓ canviar l'opció · Alt+W etiqueta exacta · Enter cercar · Esc cancel·la", self)
        hint_label.setStyleSheet("color: gray; font-size: 9pt;")
        for position, widget in enumerate((self.all_button, self.any_button, hint_label), 3):
            self.layout().insertWidget(position, widget)  # Between the text box and the buttons
        for key, button in (("Up", self.all_button), ("Down", self.any_button)):
            QShortcut(QKeySequence(key), self.line_edit, button.click, context=Qt.ShortcutContext.WidgetShortcut)

    def show_exact(self):
        # The text box doesn't draw its icons differently when they are on, so change the icon itself
        on = self.exact_action.isChecked()
        self.exact_action.setIcon(exact_icon(self.palette(), on))
        self.exact_action.setToolTip("Etiqueta exacta (Alt+W): " + (
            "activat, tag1 troba només tag1" if on else "desactivat, tag troba tag1, tag2…"))

    def exact(self):
        return self.exact_action.isChecked()

    def match_any(self):
        return self.any_button.isChecked()


class FolderDialog(QDialog):
    """Lets the user pick one of the recent folders with the keyboard. If exec() returns Accepted,
    folder is the chosen one, or None if the user wants another folder that isn't in the list.
    removed holds the folders taken off the list, whether or not the dialog was accepted."""

    def __init__(self, folders, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Seleccioni una carpeta")
        self.resize(600, 320)
        self.folders = list(folders)    # In the same order as the rows of the list
        self.folder = None
        self.removed = []

        self.list = QListWidget(self)
        self.list.addItems([QDir.toNativeSeparators(folder) for folder in self.folders])
        self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(self.double_clicked)

        self.label = QLabel("Carpetes recents (↑↓ per moure's):", self)
        self.open_button = QPushButton("Obre [Enter]")
        self.open_button.setDefault(True)  # Enter presses it while the list has the focus
        self.open_button.clicked.connect(self.choose)
        self.other_button = QPushButton("Una altra carpeta… [O]")
        self.other_button.clicked.connect(self.other_folder)
        remove_button = QPushButton("Treu de la llista [Supr]")
        remove_button.clicked.connect(self.remove_current)
        cancel_button = QPushButton("Cancel·la [Esc]")
        cancel_button.clicked.connect(self.reject)
        # No auto-repeat: holding the O that opened this dialog, or Supr, must count once
        for key, slot in (("O", self.other_folder), ("Delete", self.remove_current)):
            QShortcut(QKeySequence(key), self, slot).setAutoRepeat(False)

        self.buttons = QHBoxLayout()
        for button in (self.open_button, self.other_button, remove_button, cancel_button):
            self.buttons.addWidget(button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.label)
        layout.addWidget(self.list)
        layout.addLayout(self.buttons)
        self.list.setFocus()

    def choose(self):
        row = self.list.currentRow()
        if row >= 0:  # The list can be empty if every folder was removed
            self.folder = self.folders[row]
            self.accept()

    def double_clicked(self):
        self.choose()

    def other_folder(self):
        self.accept()  # folder stays None

    def remove_current(self):
        """Takes the folder off the list. The folder itself isn't touched."""
        row = self.list.currentRow()
        if row >= 0:
            self.removed.append(self.folders.pop(row))
            self.list.takeItem(row)
        self.list.setFocus()


class SearchFoldersDialog(FolderDialog):
    """Like FolderDialog, but lets the user mark several folders. If exec() returns Accepted, chosen
    holds the marked ones, or the highlighted one if none is marked. "Another folder" adds it to the
    list, marked: pick_folder(start) must ask for it and return "" if the user cancels.
    include_subfolders() tells whether to search their subfolders too."""

    def __init__(self, folders, pick_folder, parent=None):
        super().__init__(folders, parent)
        self.setWindowTitle("Seleccioni les carpetes on cercar")
        self.resize(820, 320)
        self.pick_folder = pick_folder
        self.chosen = []
        self.label.setText("Carpetes on cercar (↑↓ per moure's):")
        self.other_button.setText("Afegeix una carpeta… [O]")
        mark_button = QPushButton("Marca / desmarca [Espai]")  # The list handles the key itself
        mark_button.clicked.connect(self.toggle_current)
        self.buttons.insertWidget(1, mark_button)
        self.subfolders_box = QCheckBox("Inclou les subcarpetes [S]", self)
        self.layout().insertWidget(2, self.subfolders_box)  # Between the list and the buttons
        QShortcut(QKeySequence("S"), self, self.subfolders_box.toggle).setAutoRepeat(False)
        for row in range(self.list.count()):
            self.list.item(row).setCheckState(Qt.CheckState.Unchecked)
        self.list.itemChanged.connect(self.update_open_button)
        self.update_open_button()

    def include_subfolders(self):
        return self.subfolders_box.isChecked()

    def marked(self):
        return [folder for row, folder in enumerate(self.folders)
                if self.list.item(row).checkState() == Qt.CheckState.Checked]

    def update_open_button(self):
        """Says where Enter will search."""
        count = len(self.marked())
        where = {0: "la carpeta ressaltada", 1: "la carpeta marcada"}.get(count, f"{count} carpetes")
        self.open_button.setText(f"Cerca a {where} [Enter]")

    def toggle_current(self):
        item = self.list.currentItem()
        if item:
            checked = item.checkState() == Qt.CheckState.Checked
            item.setCheckState(Qt.CheckState.Unchecked if checked else Qt.CheckState.Checked)
        self.list.setFocus()

    def double_clicked(self):
        pass  # Two quick clicks on a checkbox mustn't start the search

    def add_folder(self, folder):
        """Marks folder, adding it at the top if it isn't in the list yet."""
        keys = [folder_key(f) for f in self.folders]
        if folder_key(folder) in keys:
            row = keys.index(folder_key(folder))
        else:
            row = 0
            self.folders.insert(0, folder)
            self.list.insertItem(0, QDir.toNativeSeparators(folder))
        self.list.item(row).setCheckState(Qt.CheckState.Checked)
        self.list.setCurrentRow(row)

    def other_folder(self):
        row = self.list.currentRow()
        folder = self.pick_folder(self.folders[row] if row >= 0 else None)
        if folder:
            self.add_folder(folder)
        self.list.setFocus()

    def remove_current(self):
        super().remove_current()
        self.update_open_button()

    def choose(self):
        row = self.list.currentRow()
        self.chosen = self.marked() or ([self.folders[row]] if row >= 0 else [])
        if self.chosen:
            self.accept()


def subfolders(folder):
    """Paths of the visible folders inside folder, by name (2 before 10). OSError if it can't be read."""
    names = []
    with os.scandir(folder) as entries:
        for entry in entries:
            try:
                if entry.is_dir() and not is_hidden(entry):
                    names.append(entry.name)
            except OSError:
                pass  # Vanished or can't be accessed: leave it out
    collator = QCollator()
    collator.setNumericMode(True)
    return [os.path.join(folder, name) for name in sorted(names, key=collator.sortKey)]


class FolderBrowser(QDialog):
    """Lets the user find any folder with the keyboard. Enter always means "choose this one" and
    the right arrow "go into it" (in the Windows folder window, Enter can mean either).
    If exec() returns Accepted, folder is the chosen one, or None to use the system's window instead.
    It opens next to start, with start highlighted, or in the user's folder if start is None."""

    def __init__(self, start=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Seleccioni una carpeta")
        self.resize(700, 460)
        self.folder = None
        self.current = ""   # The folder whose subfolders are listed ("": the list of drives)
        self.paths = []     # In the same order as the rows of the list

        self.path_label = QLabel(self)
        self.list = QListWidget(self)
        self.target_label = QLabel(self)
        for label in (self.path_label, self.target_label):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
        hint_label = QLabel("↑↓ moure · → entrar-hi · ← pujar un nivell · Enter triar · "
                            "escrigui un nom per saltar-hi", self)
        hint_label.setStyleSheet("color: gray; font-size: 9pt;")

        self.list.currentRowChanged.connect(self.show_target)
        self.list.itemDoubleClicked.connect(self.go_in)
        # Only while the list has the focus: on the buttons, the arrows move between them
        for key, slot in (("Right", self.go_in), ("Left", self.go_up)):
            QShortcut(QKeySequence(key), self.list, slot, context=Qt.ShortcutContext.WidgetShortcut)
        # Not just O: typing a name that contains one ("Photos") has to reach the list
        QShortcut(QKeySequence("Ctrl+O"), self, self.accept).setAutoRepeat(False)

        buttons = QHBoxLayout()
        for text, slot in (("Tria [Enter]", self.choose), ("Entra-hi [→]", self.go_in), ("Puja [←]", self.go_up),
                           ("Finestra del sistema… [Ctrl+O]", self.accept), ("Cancel·la [Esc]", self.reject)):
            button = QPushButton(text)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # Clicking it leaves the keys on the list
            button.clicked.connect(slot)
            buttons.addWidget(button)
        buttons.itemAt(0).widget().setDefault(True)  # Enter presses it while the list has the focus

        layout = QVBoxLayout(self)
        for widget in (self.path_label, self.list, self.target_label, hint_label):
            layout.addWidget(widget)
        layout.addLayout(buttons)
        self.list.setFocus()

        # If the first one can't be read, fall back to the next
        if not (start and self.show_parent_of(os.path.abspath(start))):
            self.show_folder(os.path.expanduser("~")) or self.show_folder("")

    def show_folder(self, folder, highlight=None):
        """Lists the subfolders of folder ("": the drives), highlighting one of them.
        If it can't be read, says so, stays where it was and returns False."""
        try:
            paths = subfolders(folder) if folder else [os.path.abspath(d.absoluteFilePath()) for d in QDir.drives()]
        except OSError as e:
            self.target_label.setText(f"No s'ha pogut obrir {breakable(folder)}: {e.strerror}")
            return False
        if highlight and highlight not in paths:
            paths.insert(0, highlight)  # A hidden folder the user was in: keep it reachable
        self.current, self.paths = folder, paths
        self.path_label.setText(breakable(folder) if folder else "Unitats")
        self.list.clear()
        self.list.addItems([os.path.basename(path) or path for path in paths])  # Drives have no base name
        self.list.setCurrentRow(paths.index(highlight) if highlight else 0)
        self.show_target()
        return True

    def show_parent_of(self, folder):
        parent = os.path.dirname(folder)
        if parent != folder:
            return self.show_folder(parent, highlight=folder)
        if sys.platform == "win32":
            return self.show_folder("", highlight=folder)  # Above a drive: all the drives
        return self.show_folder(folder)  # Nothing above /

    def highlighted(self):
        row = self.list.currentRow()
        return self.paths[row] if 0 <= row < len(self.paths) else None

    def target(self):
        """What Enter chooses: the highlighted folder, or the current one if it has no subfolders."""
        return self.highlighted() or self.current

    def show_target(self):
        note = "" if self.paths else " (no té subcarpetes)"
        self.target_label.setText(f"Enter triarà: {breakable(self.target())}{note}")

    def go_in(self):
        if self.highlighted():
            self.show_folder(self.highlighted())

    def go_up(self):
        if self.current:
            self.show_parent_of(self.current)

    def choose(self):
        if self.target():
            self.folder = QDir.fromNativeSeparators(self.target())  # Like the system's window returns it
            self.accept()


class TagSelectionDialog(QDialog):
    """Shows one checkbox per tag; get_selected() returns the ticked ones."""

    def __init__(self, title, text, tags, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(text, self))
        self.checkboxes = [QCheckBox(tag, self) for tag in tags]
        for checkbox in self.checkboxes:
            layout.addWidget(checkbox)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_selected(self):
        return [cb.text() for cb in self.checkboxes if cb.isChecked()]


class TagFoldersDialog(QDialog):
    """Asks which tags get a folder (all ticked to start with), whether untagged images get one,
    and where the folders go. pick_folder(start) asks for another destination ("" if cancelled)."""

    def __init__(self, tags, has_untagged, destination, pick_folder, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Crea carpetes per etiqueta")
        self.resize(520, 460)
        self.destination = destination
        self.pick_folder = pick_folder
        self.has_untagged = has_untagged

        intro = QLabel("Crea una carpeta per a cada etiqueta i hi copia les imatges seleccionades que la tenen. "
                       "Una imatge amb diverses etiquetes es copia a cada carpeta. "
                       "Les imatges originals no es modifiquen.", self)
        intro.setWordWrap(True)
        self.list = QListWidget(self)  # Space ticks or unticks the highlighted tag
        collator = QCollator()
        collator.setNumericMode(True)  # tag2 before tag10
        collator.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        for tag in sorted(tags, key=collator.sortKey):
            item = QListWidgetItem(tag, self.list)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
        self.list.setCurrentRow(0)
        self.list.itemChanged.connect(self.update_copy_button)
        self.untagged = QCheckBox(f"Copia també les imatges sense etiquetes a «{UNTAGGED_FOLDER}»", self)
        self.untagged.setVisible(has_untagged)
        self.untagged.toggled.connect(self.update_copy_button)

        self.destination_label = QLabel(self)
        self.destination_label.setWordWrap(True)
        self.destination_label.setTextFormat(Qt.TextFormat.PlainText)
        change_button = QPushButton("Canvia…", self)
        change_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        change_button.clicked.connect(self.change_destination)
        destination_row = QHBoxLayout()
        destination_row.addWidget(self.destination_label, stretch=1)
        destination_row.addWidget(change_button)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.copy_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.copy_button.setText("Copia")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(QLabel("Etiquetes (Espai marca o desmarca):", self))
        layout.addWidget(self.list)
        layout.addWidget(self.untagged)
        layout.addLayout(destination_row)
        layout.addWidget(buttons)
        self.show_destination()
        self.update_copy_button()
        self.list.setFocus()

    def chosen_tags(self):
        return [self.list.item(row).text() for row in range(self.list.count())
                if self.list.item(row).checkState() == Qt.CheckState.Checked]

    def include_untagged(self):
        return self.has_untagged and self.untagged.isChecked()  # Not isVisible(): false once the dialog closes

    def show_destination(self):
        self.destination_label.setText("Carpeta de destinació: " + breakable(QDir.toNativeSeparators(self.destination)))

    def change_destination(self):
        folder = self.pick_folder(self.destination)
        if folder:
            self.destination = folder
            self.show_destination()

    def update_copy_button(self):
        """Copy only when there is something to copy."""
        self.copy_button.setEnabled(bool(self.chosen_tags()) or self.include_untagged())
