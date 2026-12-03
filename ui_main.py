# Logic regarding the GUI and user interactions
import os

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QCursor, QFont, QGuiApplication, QIcon
from PyQt6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout,
                             QHeaderView, QLabel, QMainWindow, QMessageBox,
                             QPushButton, QTableView, QVBoxLayout, QWidget)

from dialog_window import DialogWindow, TagSelectionDialog
from image_tree_model import ImageTreeModel
from metadata_manager import add_tags, parse_tags, remove_tags

ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")


class MainWindow(QMainWindow):  # Main window inherits from QMainWindow from Qt
    def __init__(self):
        super().__init__()
        self.image_tree = ImageTreeModel()
        self.view = None
        self.set_window_settings()
        self.init_UI()

    def set_window_settings(self):
        """Sets the main window geometry, title and icon"""
        self.setWindowTitle("SortiFy")
        self.setWindowIcon(QIcon(os.path.join(ASSETS_DIR, "icon_for_window.jpg")))

        # Center the window on the screen under the mouse (fits it to that screen's usable area)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.resize(min(1100, int(area.width() * 0.9)), min(700, int(area.height() * 0.9)))
        frame = self.frameGeometry()
        frame.moveCenter(area.center())
        self.move(frame.topLeft())

    # --- Main menu -----------------------------------------------------------
    def init_UI(self):
        """Shows the main menu screen with user options as buttons in a vertical layout (vbox)"""
        central_widget = QWidget()
        vbox = QVBoxLayout(central_widget)

        title_label = QLabel("Benvingut/da a SortiFy!\nQuina acció vol realitzar?")
        title_label.setFont(QFont("Verdana", 15))
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        browse_btn = QPushButton("Navegar una carpeta: consultar / afegir / eliminar etiquetes")
        search_btn = QPushButton("Fer una cerca d'imatges que continguin una etiqueta concreta")
        exit_btn = QPushButton("Surt del programa")

        vbox.addWidget(title_label, alignment=Qt.AlignmentFlag.AlignHCenter)
        vbox.addStretch()
        vbox.addWidget(browse_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        vbox.addStretch()
        vbox.addWidget(search_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        vbox.addStretch()
        vbox.addWidget(exit_btn, alignment=Qt.AlignmentFlag.AlignRight)

        browse_btn.clicked.connect(self.browse_folder)
        search_btn.clicked.connect(self.search_images_with_tag)
        exit_btn.clicked.connect(self.close)

        self.view = None
        self.setCentralWidget(central_widget)  # Qt deletes the previous screen

    def browse_folder(self):
        """Asks for a folder and shows all of its images."""
        folder = self.ask_folder()
        if folder:
            self.open_folder(folder)

    def search_images_with_tag(self):
        """Asks for a tag and a folder, then shows only the images that have that tag."""
        tag = self.ask_tag("Cerca", "Introdueixi l'etiqueta a cercar:")
        if not tag:
            return
        folder = self.ask_folder()
        if folder:
            self.open_folder(folder, search=tag)

    def ask_folder(self):
        return QFileDialog.getExistingDirectory(self, "Seleccioni una carpeta")

    def ask_tag(self, title, text):
        dialog = DialogWindow(title, text, self)
        if dialog.exec() == DialogWindow.DialogCode.Accepted:
            return dialog.get_user_input()
        return ""

    def open_folder(self, folder, search=None):
        try:
            self.image_tree.load_folder(folder, search)
        except OSError as e:
            QMessageBox.warning(self, "Error", f"No s'ha pogut obrir la carpeta:\n{e}")
            return
        self.show_tree_view()

    # --- Folder / search results view ---------------------------------------
    def show_tree_view(self):
        """Shows the table of images with the actions that can be done on them."""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        header_text = f"Carpeta: {self.image_tree.folder}"
        if self.image_tree.search:
            header_text += (f"\nResultats de la cerca per a l'etiqueta: {self.image_tree.search}"
                            f" ({self.image_tree.rowCount()} imatges)")
        layout.addWidget(QLabel(header_text))

        self.view = QTableView()
        self.view.setModel(self.image_tree)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)  # Multiple selection
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)  # Select whole rows
        self.view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.view.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.view)

        buttons = [
            ("Afegeix etiqueta", self.add_tag_to_selected),
            ("Selecciona tots", self.view.selectAll),
            ("Esborra una o més etiquetes d'una sola imatge", self.remove_some_tags_of_selected),
            ("Esborra totes les etiquetes d'imatges seleccionades", self.remove_tags_of_selected),
            ("Torna al Menú principal", self.init_UI),
        ]
        button_row = QHBoxLayout()
        for text, slot in buttons:
            button = QPushButton(text)
            button.clicked.connect(slot)
            button_row.addWidget(button)
        layout.addLayout(button_row)

        self.setCentralWidget(widget)

    def selected_rows(self):
        return sorted({index.row() for index in self.view.selectionModel().selectedRows()})

    def require_selection(self):
        rows = self.selected_rows()
        if not rows:
            QMessageBox.information(self, "SortiFy", "Seleccioni almenys una imatge.")
        return rows

    def apply_to_rows(self, rows, change):
        """Runs change(path) on every row, updates the model with the returned tags,
        and reports any file that failed. Returns the names that succeeded."""
        done, failed = [], []
        for row in rows:
            name = self.image_tree.images[row]["name"]
            try:
                self.image_tree.set_tags(row, change(self.image_tree.path(row)))
                done.append(name)
            except Exception as e:
                failed.append(f"{name}: {e}")
        self.image_tree.drop_non_matching()  # In search mode, hide images that lost the tag
        if failed:
            QMessageBox.warning(self, "Error", "No s'han pogut modificar:\n\n" + "\n".join(failed))
        return done

    def add_tag_to_selected(self):
        """Asks the user to input a tag (or several, comma-separated) and adds it to the selected images"""
        rows = self.require_selection()
        if not rows:
            return
        tags = parse_tags(self.ask_tag("Etiqueta", "Introdueixi l'etiqueta\n(separi-les amb comes per afegir-ne diverses):"))
        if not tags:
            return
        done = self.apply_to_rows(rows, lambda path: add_tags(path, tags))
        if done:
            QMessageBox.information(
                self, "SortiFy",
                f"S'ha afegit l'etiqueta '{', '.join(tags)}' a {len(done)} fitxer(s):\n\n{', '.join(done)}")

    def remove_some_tags_of_selected(self):
        """Lets the user pick which tags to remove from a single selected image."""
        rows = self.require_selection()
        if not rows:
            return
        if len(rows) > 1:
            QMessageBox.warning(self, "Error", "Ha de seleccionar una única imatge!")
            return
        row = rows[0]
        tags = self.image_tree.tags(row)
        if not tags:
            QMessageBox.information(self, "SortiFy", "Aquesta imatge no té etiquetes.")
            return
        dialog = TagSelectionDialog("Esborrar etiquetes", "Seleccioni les etiquetes a eliminar", tags, self)
        if dialog.exec() != TagSelectionDialog.DialogCode.Accepted:
            return
        to_remove = dialog.get_selected()
        if to_remove:
            self.apply_to_rows([row], lambda path: remove_tags(path, to_remove))

    def remove_tags_of_selected(self):
        """Removes every tag from the selected images, after asking for confirmation."""
        rows = self.require_selection()
        if not rows:
            return
        answer = QMessageBox.question(
            self, "Confirmació",
            f"Està segur que vol esborrar totes les etiquetes de {len(rows)} imatge(s)?")
        if answer == QMessageBox.StandardButton.Yes:
            self.apply_to_rows(rows, remove_tags)
