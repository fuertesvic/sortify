# Pop-up windows shown on top of the main window.
from PyQt6.QtCore import QDir
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QPushButton, QVBoxLayout)


class DialogWindow(QDialog):
    """Asks the user to type something (a tag). exec() returns Accepted/Rejected,
    get_user_input() returns the text."""

    def __init__(self, title, text, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.user_input = ""

        self.line_edit = QLineEdit(self)
        self.line_edit.setPlaceholderText("Etiqueta")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancel·lar")
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(text, self))
        layout.addWidget(self.line_edit)
        layout.addWidget(buttons)

    def submit(self):
        self.user_input = self.line_edit.text().strip()
        self.accept()

    def get_user_input(self):
        return self.user_input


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
        self.list.itemDoubleClicked.connect(self.choose)

        open_button = QPushButton("Obre [Enter]")
        open_button.setDefault(True)  # Enter presses it while the list has the focus
        open_button.clicked.connect(self.choose)
        other_button = QPushButton("Una altra carpeta… [O]")
        other_button.clicked.connect(self.accept)  # folder stays None
        remove_button = QPushButton("Treu de la llista [Supr]")
        remove_button.clicked.connect(self.remove_current)
        cancel_button = QPushButton("Cancel·la [Esc]")
        cancel_button.clicked.connect(self.reject)
        # No auto-repeat: holding the O that opened this dialog, or Supr, must count once
        for key, slot in (("O", self.accept), ("Delete", self.remove_current)):
            QShortcut(QKeySequence(key), self, slot).setAutoRepeat(False)

        buttons = QHBoxLayout()
        for button in (open_button, other_button, remove_button, cancel_button):
            buttons.addWidget(button)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Carpetes recents (↑↓ per moure's):", self))
        layout.addWidget(self.list)
        layout.addLayout(buttons)
        self.list.setFocus()

    def choose(self):
        row = self.list.currentRow()
        if row >= 0:  # The list can be empty if every folder was removed
            self.folder = self.folders[row]
            self.accept()

    def remove_current(self):
        """Takes the folder off the list. The folder itself isn't touched."""
        row = self.list.currentRow()
        if row >= 0:
            self.removed.append(self.folders.pop(row))
            self.list.takeItem(row)
        self.list.setFocus()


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
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancel·lar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_selected(self):
        return [cb.text() for cb in self.checkboxes if cb.isChecked()]
