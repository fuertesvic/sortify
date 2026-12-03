# Pop-up windows shown on top of the main window.
from PyQt6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QLabel,
                             QLineEdit, QVBoxLayout)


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
