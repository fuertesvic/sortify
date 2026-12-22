# Logic regarding the GUI and user interactions
import json
import os
import sqlite3
from functools import partial

from PyQt6.QtCore import QDir, QSettings, QSize, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QDesktopServices, QGuiApplication, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QAbstractItemDelegate, QAbstractItemView, QApplication,
                             QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
                             QMessageBox, QProgressBar, QPushButton, QSizePolicy, QTableView,
                             QToolBar, QToolButton, QVBoxLayout, QWidget)

from dialog_window import (DialogWindow, FolderBrowser, FolderDialog, SearchDialog, SearchFoldersDialog,
                           TagFoldersDialog, TagSelectionDialog, breakable)
from image_tree_model import FOLDER_COLUMN, TAGS_COLUMN, ImageTreeModel
import cache
import error_log
import external_viewer
from metadata_manager import add_tags, parse_tags, remove_tags, replace_tags
from tag_chips import TagChipDelegate
from version import VERSION
from workers import EditJob, FolderJob, ScanJob, TagSearch

ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
RESIZE_PRECISION = 500  # Rows measured when fitting the columns to their contents
COLUMN_MARGIN = 12      # Pixels added to each fitted column (see fit_columns)
MAX_RECENT_FOLDERS = 10
TAG_FOLDERS_NAME = "Per etiquetes"  # Where "Crea carpetes" puts the folders by default, inside the current folder
SELECTION_SHARE = 0.45  # How much of the accent colour the selected rows show (see soft_selection_style)
READING_TEXT = "Llegint imatges..."


KEY_NAMES = {"Backspace": "⌫", "Delete": "Supr"}  # As printed on Spanish/Catalan keyboards

# Hint bar under the folder view's buttons, for the keys that have no button
HINT_BROWSING = ("↑↓ moure · Shift+↑↓ seleccionar · Enter / doble clic: obrir · "
                 "T amb una imatge o doble clic a Etiquetes: editar etiquetes")
HINT_EDITING = "Enter desa · Esc cancel·la · separi les etiquetes amb comes"


def show_key(button, key):
    """Adds the key that presses the button to its label: "Refresca [F5]"."""
    button.setText(f"{button.text()} [{KEY_NAMES.get(key, key)}]")


def add_shortcuts(button, *keys):
    """Gives a button keyboard shortcuts, shown in its label. They press the button,
    so they do nothing while it is disabled (animateClick ignores disabled buttons)."""
    for key in keys:
        QShortcut(QKeySequence(key), button, button.animateClick)
        show_key(button, key)


def soft_selection_style(palette, share=SELECTION_SHARE):
    """A calmer selection than Windows 11's bright accent: the accent mixed with the table's background.
    As a style sheet, because the Windows 11 style ignores the palette's selection colour.
    outline: 0 drops the frame style sheets add around the current cell."""
    accent, base = palette.highlight().color(), palette.base().color()
    soft = QColor(*(round(a * share + b * (1 - share)) for a, b in zip(accent.getRgb()[:3], base.getRgb()[:3])))
    text = "white" if soft.lightness() < 128 else "black"
    return (f"QTableView {{ outline: 0; }} "
            f"QTableView::item:selected {{ background-color: {soft.name()}; color: {text}; }}")


def menu_button(icon, title, description, key):
    """A big main-menu button: icon, bold title and a grey description, with its key on the right.
    Still a plain QPushButton, so clicking, focus and the shortcut work as with any other button."""
    button = QPushButton()
    button.setFixedSize(580, 84)
    button.setAccessibleName(title)
    layout = QHBoxLayout(button)
    layout.setContentsMargins(18, 10, 18, 10)
    layout.setSpacing(14)

    icon_label = QLabel()
    icon_label.setPixmap(QIcon.fromTheme(icon).pixmap(32, 32))
    title_label = QLabel(title)
    font = title_label.font()
    font.setPointSize(12)
    font.setBold(True)
    title_label.setFont(font)
    description_label = QLabel(description)
    description_label.setWordWrap(True)
    description_label.setStyleSheet("color: gray;")
    key_label = QLabel(f"[{KEY_NAMES.get(key, key)}]")
    key_label.setStyleSheet("color: gray;")

    texts = QVBoxLayout()
    texts.setSpacing(2)
    texts.addStretch()  # Title and description together in the middle, however many lines
    texts.addWidget(title_label)
    texts.addWidget(description_label)
    texts.addStretch()
    layout.addWidget(icon_label)
    layout.addLayout(texts, 1)
    layout.addWidget(key_label)
    for label in (icon_label, title_label, description_label, key_label):
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # Clicks reach the button
    QShortcut(QKeySequence(key), button, button.animateClick)
    return button


class MainWindow(QMainWindow):  # Main window inherits from QMainWindow from Qt
    # Emitted by error_log after an unexpected error, from whichever thread it happened in:
    # Qt delivers it to the window's own thread, where the message can be shown
    unexpected_error = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.unexpected_error.connect(self.show_unexpected_error)
        error_log.on_error = self.unexpected_error.emit
        self.image_tree = ImageTreeModel()
        self.image_tree.tags_edited.connect(self.on_tags_edited)
        self.hint_label = None  # The folder view's hint bar (None on the main menu)
        QApplication.instance().focusChanged.connect(self.update_hint)
        self.view = None
        self.job = None         # The background job the window is showing, if any
        self.running = []       # Every job whose thread may still be running (incl. cancelled ones)
        cache.prepare()  # Create/repair the tag cache before any background job uses it
        self.set_window_settings()
        self.init_UI()

    def show_unexpected_error(self):
        """Tells the user something went wrong (error_log has written the details) and where the log is,
        instead of PyQt6's default: closing the whole app without a word."""
        text = ("S'ha produït un error inesperat. SortiFy pot continuar, però és possible "
                "que l'última acció no s'hagi completat.")
        if error_log.path:
            text += ("\n\nSi us plau, envieu aquest fitxer a qui us ha passat l'aplicació:\n"
                     + breakable(QDir.toNativeSeparators(error_log.path)))  # Wraps at folder separators
        box = QMessageBox(QMessageBox.Icon.Warning, "SortiFy", text, parent=self)
        folder_button = box.addButton("Obre la carpeta", QMessageBox.ButtonRole.ActionRole) if error_log.path else None
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        if folder_button is not None and box.clickedButton() is folder_button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(error_log.path)))

    def set_window_settings(self):
        """Sets the main window geometry, title and icon"""
        self.setWindowTitle("SortiFy")
        self.setWindowIcon(QIcon(os.path.join(ASSETS_DIR, "icon_for_window.jpg")))

        # Where and how big it was when last closed (Qt moves it back onto a screen if that one is gone)
        geometry = QSettings("Sortify", "Sortify").value("window_geometry")
        if geometry is not None and self.restoreGeometry(geometry):
            return
        # First time: center the window on the screen under the mouse (fits it to that screen's usable area)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        self.resize(min(1100, int(area.width() * 0.9)), min(700, int(area.height() * 0.9)))
        frame = self.frameGeometry()
        frame.moveCenter(area.center())
        self.move(frame.topLeft())

    def closeEvent(self, event):
        """Stops any background job before closing. Waits for the file being written,
        so an image is never left half-saved. Remembers where the window was and how big."""
        QSettings("Sortify", "Sortify").setValue("window_geometry", self.saveGeometry())
        self.cancel_job()
        for job in self.running:
            job.cancel()
        for job in self.running:
            job.wait()
        super().closeEvent(event)

    # --- Main menu -----------------------------------------------------------
    def init_UI(self):
        """Shows the main menu screen with user options as buttons in a vertical layout (vbox)"""
        self.cancel_job()  # Leaving the folder view stops its scan

        central_widget = QWidget()
        vbox = QVBoxLayout(central_widget)

        title_label = QLabel("SortiFy")
        font = title_label.font()
        font.setPointSize(26)
        font.setBold(True)
        title_label.setFont(font)
        subtitle_label = QLabel("Organitzi les seves imatges amb etiquetes")
        subtitle_label.setStyleSheet("color: gray; font-size: 11pt;")

        browse_btn = menu_button(QIcon.ThemeIcon.FolderOpen, "Obre una carpeta",
                                 "Vegi les imatges, i afegeixi o esborri etiquetes", "O")
        search_btn = menu_button(QIcon.ThemeIcon.EditFind, "Cerca per etiquetes",
                                 "Trobi les imatges que tenen una o més etiquetes, en una o diverses carpetes",
                                 "Ctrl+F")
        exit_btn = QPushButton("Surt")

        # Everything grouped in the middle, a little above the centre
        vbox.addStretch(2)
        vbox.addWidget(title_label, alignment=Qt.AlignmentFlag.AlignHCenter)
        vbox.addWidget(subtitle_label, alignment=Qt.AlignmentFlag.AlignHCenter)
        vbox.addSpacing(32)
        vbox.addWidget(browse_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        vbox.addSpacing(12)
        vbox.addWidget(search_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        vbox.addStretch(3)
        bottom_row = QHBoxLayout()
        version_label = QLabel(f"Versió {VERSION}")
        version_label.setStyleSheet("color: gray; font-size: 9pt;")
        bottom_row.addWidget(version_label)
        bottom_row.addStretch()
        bottom_row.addWidget(exit_btn)
        vbox.addLayout(bottom_row)

        browse_btn.clicked.connect(self.browse_folder)
        search_btn.clicked.connect(self.search_images_with_tag)
        exit_btn.clicked.connect(self.close)
        add_shortcuts(exit_btn, "Ctrl+Q")

        self.view = None
        self.hint_label = None
        self.setCentralWidget(central_widget)  # Qt deletes the previous screen

    def browse_folder(self):
        """Asks for a folder and shows all of its images."""
        folder = self.ask_folder()
        if folder:
            self.open_folders([folder])

    def search_images_with_tag(self):
        """Asks for one or more tags and one or more folders, then shows only the images that have
        all of them, or any of them if the user says so."""
        dialog = SearchDialog(self, self.known_tags())
        if dialog.exec() != SearchDialog.DialogCode.Accepted:
            return
        tags = parse_tags(dialog.get_user_input())
        if not tags:
            return
        folders, subfolders = self.ask_folders()
        if folders:
            self.open_folders(folders, search=TagSearch(tags, dialog.match_any(), dialog.exact()), subfolders=subfolders)

    def refresh_folder(self):
        """Rereads every file of the folders on screen, for changes the cache can't notice
        (another program changing tags but keeping the file's size and modification time)."""
        self.open_folders(self.image_tree.folders, self.image_tree.search, refresh=True,
                          subfolders=self.image_tree.subfolders)

    def ask_folder(self):
        """Asks for a folder: first from the recent ones, if any, then from all of them.
        Returns "" if the user cancels."""
        recent = self.existing_recent_folders()
        folder = None
        if recent:
            dialog = FolderDialog(recent, self)
            accepted = dialog.exec() == FolderDialog.DialogCode.Accepted
            self.forget_folders(dialog.removed)
            if not accepted:
                return ""
            folder = dialog.folder
        if not folder:
            folder = self.pick_folder(recent[0] if recent else None)
        if folder:
            self.remember_folders([folder])
        return folder

    def ask_folders(self):
        """Asks for the folders to search: any of the recent ones and others the user adds.
        Returns them and whether to include their subfolders ([], False if the user cancels)."""
        recent = self.existing_recent_folders()
        dialog = SearchFoldersDialog(recent, self.pick_folder, self)
        if not recent:  # Nothing to choose from yet: start by adding one
            folder = self.pick_folder()
            if not folder:
                return [], False
            dialog.add_folder(folder)
        accepted = dialog.exec() == SearchFoldersDialog.DialogCode.Accepted
        self.forget_folders(dialog.removed)
        if not accepted:
            return [], False
        self.remember_folders(dialog.chosen)
        return dialog.chosen, dialog.include_subfolders()

    def pick_folder(self, start=None):
        """Asks for any folder, opening next to start. The system's window is only used if the
        user asks for it. Returns "" if the user cancels."""
        browser = FolderBrowser(start, QApplication.activeModalWidget() or self)
        if browser.exec() != FolderBrowser.DialogCode.Accepted:
            return ""
        return browser.folder or QFileDialog.getExistingDirectory(
            QApplication.activeModalWidget() or self, "Seleccioni una carpeta", browser.current)

    def remember_folders(self, folders):
        """Puts these folders at the top of the recent ones."""
        keys = {cache.folder_key(f) for f in folders}
        self.save_recent_folders(folders + [f for f in self.recent_folders() if cache.folder_key(f) not in keys])

    def forget_folders(self, folders):
        if folders:
            self.save_recent_folders([f for f in self.recent_folders() if f not in folders])

    def existing_recent_folders(self):
        """Missing folders are hidden, not forgotten: they may be on an unplugged drive."""
        return [folder for folder in self.recent_folders() if os.path.isdir(folder)]

    def recent_folders(self):
        """The last folders used, most recent first (kept between sessions)."""
        try:
            return json.loads(QSettings("Sortify", "Sortify").value("recent_folders", "[]"))
        except (TypeError, ValueError):
            return []  # Damaged setting: start again

    def save_recent_folders(self, folders):
        # As JSON text, because QSettings doesn't give back lists of 0 or 1 items as lists
        QSettings("Sortify", "Sortify").setValue("recent_folders", json.dumps(folders[:MAX_RECENT_FOLDERS]))

    def saved_sort(self):
        """The column and direction the list was last sorted by (by name to start with).
        By name instead if that was the folder and this list has no folder column."""
        settings = QSettings("Sortify", "Sortify")
        try:
            column = int(settings.value("sort_column", 0))
            order = Qt.SortOrder(int(settings.value("sort_order", Qt.SortOrder.AscendingOrder.value)))
        except (TypeError, ValueError):
            return 0, Qt.SortOrder.AscendingOrder  # Damaged setting: start again
        if not 0 <= column < self.image_tree.columnCount() or self.view.isColumnHidden(column):
            column = 0
        return column, order

    def save_sort(self, column, order):
        settings = QSettings("Sortify", "Sortify")
        settings.setValue("sort_column", column)
        settings.setValue("sort_order", order.value)

    def ask_tag(self, title, text):
        dialog = DialogWindow(title, text, self, self.known_tags())
        if dialog.exec() == DialogWindow.DialogCode.Accepted:
            return dialog.get_user_input()
        return ""

    def open_folders(self, folders, search=None, refresh=False, subfolders=False):
        """Shows the (empty) folder view straight away and fills it from a background scan.
        refresh=True rereads every file instead of trusting the cache."""
        self.cancel_job()
        self.image_tree.reset(folders, search, subfolders)
        self.unreadable = self.unreadable_folders = 0  # What the scan couldn't read, for the header
        self.scan_end = None  # How the scan ended: None while reading, then "done" or "cancelled"
        self.show_tree_view()
        job = ScanJob(folders, search, refresh, subfolders)
        job.rows_ready.connect(partial(self.on_rows_ready, job))
        text = "Buscant subcarpetes..." if subfolders else READING_TEXT
        self.start_job(job, "scan", text, partial(self.finish_scan, job))

    # --- Background jobs -----------------------------------------------------
    # Every handler below receives its job and ignores it if it is no longer the current one:
    # signals a cancelled job sent just before stopping can still arrive afterwards.
    def start_job(self, job, kind, text, on_finished):
        """Runs job in the background, showing its progress. kind is "scan" or "edit"."""
        self.job = job
        self.running.append(job)
        job.progress.connect(partial(self.on_job_progress, job))
        job.finished.connect(partial(self.on_job_finished, job, on_finished))
        self.progress_label.setText(text)
        self.progress_bar.setRange(0, 0)  # "Busy" animation until the first progress report
        self.set_busy(kind)
        job.start()

    def cancel_job(self):
        """Leaving the view: stops the current job after the file it is on and drops its results.
        Its thread ends by itself (closeEvent waits for it if the window is closed)."""
        if self.job:
            self.job.cancel()
            self.job = None

    def on_escape(self):
        """Esc in the folder view: closes the inline tag editor without saving, if it is open;
        else cancels a running tag edit (leaving isn't allowed meanwhile);
        otherwise goes back to the main menu, which also stops a running scan."""
        if self.view.state() == QAbstractItemView.State.EditingState:
            editor = QApplication.focusWidget()
            self.view.closeEditor(editor, QAbstractItemDelegate.EndEditHint.RevertModelCache)
            self.view.setFocus()
        elif isinstance(self.job, (EditJob, FolderJob)):
            self.cancel_from_button()
        else:
            self.init_UI()

    def cancel_from_button(self):
        """Cancel button: stops the job after the file it is on, but keeps the view,
        which then shows what was done (finish_scan / finish_edit check is_cancelled)."""
        if self.job:
            self.job.cancel()
            self.progress_label.setText("Cancel·lant...")
            self.cancel_button.setEnabled(False)

    def on_job_progress(self, job, done, total):
        if job is self.job:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(done)
            if isinstance(job, ScanJob) and not job.is_cancelled():
                self.progress_label.setText(READING_TEXT)  # It has finished looking for subfolders

    def on_job_finished(self, job, on_finished):
        job.wait()  # The thread is ending: returns at once
        self.running.remove(job)
        if job is not self.job:
            return  # Dropped by cancel_job
        self.job = None
        self.set_busy(None)
        on_finished()

    def set_busy(self, kind):
        """Shows/hides the progress row and enables the buttons allowed meanwhile.
        During a scan: anything but editing. During an edit: only Cancel."""
        self.progress_row.setVisible(kind is not None)
        self.cancel_button.setEnabled(True)
        for button in self.edit_buttons:
            button.setEnabled(kind is None)
        for button in self.nav_buttons:
            button.setEnabled(kind != "edit")
        # Inline tag editing follows the edit buttons: only when no job is running
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked if kind is None
                                  else QAbstractItemView.EditTrigger.NoEditTriggers)

    def finish_scan(self, job):
        self.unreadable, self.unreadable_folders = job.unreadable, job.unreadable_folders
        self.update_header(cancelled=job.is_cancelled())
        self.scan_end = "cancelled" if job.is_cancelled() else "done"
        self.update_empty_message()
        self.fit_columns()
        if job.errors:
            QMessageBox.warning(self, "Error", "No s'ha pogut obrir:\n\n" + "\n".join(
                f"{QDir.toNativeSeparators(folder)}: {error.strerror}" for folder, error in job.errors.items()))
            if len(job.errors) == len(job.folders):
                self.init_UI()  # Nothing to show

    def on_rows_ready(self, job, batch):
        if job is not self.job:
            return
        first_batch = self.image_tree.rowCount() == 0
        self.image_tree.append_rows(batch)
        self.update_header()
        self.update_status()
        if first_batch:
            self.fit_columns()  # So the columns look right while the rest loads
            if not self.view.selectionModel().hasSelection():
                self.view.selectRow(0)  # So the arrow keys start from the first image

    # --- Folder / search results view ---------------------------------------
    def show_tree_view(self):
        """Shows the table of images with the actions that can be done on them."""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        self.header_label = QLabel()
        self.header_label.setWordWrap(True)  # Several folders can make it long
        layout.addWidget(self.header_label)
        self.update_header()

        self.view = QTableView()
        self.view.setModel(self.image_tree)
        self.view.setColumnHidden(FOLDER_COLUMN, len(self.image_tree.folders) == 1 and not self.image_tree.subfolders)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)  # Multiple selection
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)  # Select whole rows
        self.view.setAlternatingRowColors(True)  # Easier to follow a row across a long table
        self.view.setStyleSheet(soft_selection_style(self.view.palette()))
        self.editor_hint = ""  # The inline editor's near-duplicate warning, shown in the hint bar
        # Tags as coloured chips; its inline editor suggests the tags in use
        self.view.setItemDelegateForColumn(TAGS_COLUMN, TagChipDelegate(self.view, self.known_tags, self.show_editor_hint))
        header = self.view.horizontalHeader()
        # Columns are fitted on demand (fit_columns), not on every change: ResizeToContents
        # would measure every row each time a batch of rows arrives
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setResizeContentsPrecision(RESIZE_PRECISION)
        header.setStretchLastSection(True)
        column, order = self.saved_sort()
        header.setSortIndicator(column, order)
        self.view.setSortingEnabled(True)  # Clicking a header sorts by it (ImageTreeModel.sort), again reverses
        header.sortIndicatorChanged.connect(self.save_sort)
        header.sortIndicatorChanged.connect(lambda: self.view.scrollTo(self.view.currentIndex()))  # Don't lose your place
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked)  # Only on the tags column (see flags)
        self.view.doubleClicked.connect(self.open_image)
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):  # Main and numpad Enter
            shortcut = QShortcut(QKeySequence(key), self.view, self.open_current_image,
                                 context=Qt.ShortcutContext.WidgetShortcut)
            shortcut.setAutoRepeat(False)  # Holding Enter down opens one image, not dozens
        layout.addWidget(self.view)

        # Shown in the middle of the table when there is nothing in it (see update_empty_message).
        # In a layout on the viewport, so it stays centred when the window is resized
        self.empty_label = QLabel()
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setStyleSheet("color: gray; font-size: 11pt;")
        self.empty_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # Clicks reach the table
        QVBoxLayout(self.view.viewport()).addWidget(self.empty_label)

        self.status_label = QLabel()
        layout.addWidget(self.status_label)
        # The selection model belongs to this view, so the connection goes away with the screen
        self.view.selectionModel().selectionChanged.connect(self.update_status)
        self.update_status()

        # Progress of the background job (hidden when there is none)
        self.progress_row = QWidget()
        progress_layout = QHBoxLayout(self.progress_row)
        progress_layout.setContentsMargins(0, 0, 0, 0)
        self.progress_label = QLabel()
        self.progress_bar = QProgressBar()
        self.cancel_button = QPushButton("Cancel·la")
        self.cancel_button.clicked.connect(self.cancel_from_button)
        self.cancel_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Keep the arrow keys on the table
        show_key(self.cancel_button, "Esc")  # See on_escape
        progress_layout.addWidget(self.progress_label)
        progress_layout.addWidget(self.progress_bar, stretch=1)
        progress_layout.addWidget(self.cancel_button)
        self.progress_row.hide()
        layout.addWidget(self.progress_row)

        # Toolbar between the folder line and the table. Part of this screen, so it goes away with it.
        # Buttons that don't fit a narrow window move into the » menu at its end
        toolbar = QToolBar()
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.setIconSize(QSize(18, 18))  # The toolbar sets the size of its buttons' icons
        layout.insertWidget(layout.indexOf(self.view), toolbar)

        def make_button(icon, text, tooltip, slot, *keys):
            button = QToolButton()
            button.setIcon(QIcon.fromTheme(icon))
            button.setText(text)
            button.setToolTip(tooltip)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.clicked.connect(slot)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Clicking it leaves the arrow keys on the table
            for key in keys:
                # On the screen, not the button: Qt ignores the shortcuts of hidden widgets,
                # and a button moved into the » menu is hidden
                QShortcut(QKeySequence(key), widget, button.animateClick)
                show_key(button, key)
            toolbar.addWidget(button)
            return button

        self.edit_buttons = [
            make_button(QIcon.ThemeIcon.ListAdd, "Afegeix", "Afegeix una o més etiquetes a les imatges seleccionades",
                        self.add_tag_to_selected),
            make_button(QIcon.ThemeIcon.ListRemove, "Esborra'n alguna", "Esborra una o més etiquetes d'una sola imatge",
                        self.remove_some_tags_of_selected, "Backspace"),
            make_button(QIcon.ThemeIcon.EditDelete, "Esborra-les totes",
                        "Esborra totes les etiquetes de les imatges seleccionades",
                        self.remove_tags_of_selected, "Delete"),
            make_button(QIcon.ThemeIcon.FolderNew, "Crea carpetes",
                        "Copia les imatges seleccionades a una carpeta per a cada etiqueta",
                        self.create_tag_folders, "C"),
        ]
        show_key(self.edit_buttons[0], "T")  # See on_tag_key
        toolbar.addSeparator()
        self.nav_buttons = [
            make_button(QIcon.ThemeIcon.EditSelectAll, "Selecciona-ho tot", "Selecciona totes les imatges de la llista",
                        self.view.selectAll),
            make_button(QIcon.ThemeIcon.ViewRefresh, "Refresca",
                        "Torna a llegir les imatges, per si un altre programa n'ha canviat les etiquetes",
                        self.refresh_folder, "F5"),
        ]
        spacer = QWidget()  # Pushes the way back to the menu to the right
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        toolbar.addWidget(spacer)
        self.nav_buttons.append(make_button(QIcon.ThemeIcon.GoHome, "Menú principal", "Torna al menú principal",
                                            self.init_UI))
        show_key(self.nav_buttons[0], "Ctrl+A")  # Built into the table
        show_key(self.nav_buttons[-1], "Esc")  # See on_escape

        self.hint_label = QLabel(HINT_BROWSING)
        self.hint_label.setStyleSheet("color: gray; font-size: 9pt;")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)
        QShortcut(QKeySequence("Esc"), widget, self.on_escape)  # Dies with this screen
        QShortcut(QKeySequence("T"), widget, self.on_tag_key)

        self.setCentralWidget(widget)
        self.view.setFocus()  # Arrow keys move through the images straight away

    def update_status(self):
        """Under the table: how many images there are, and how many are selected."""
        count = self.image_tree.rowCount()
        text = "1 imatge" if count == 1 else f"{count} imatges"
        selected = len(self.view.selectionModel().selectedRows())
        if selected:
            text += " · 1 seleccionada" if selected == 1 else f" · {selected} seleccionades"
        self.status_label.setText(text)
        self.update_empty_message()

    def update_empty_message(self):
        """When the table is empty after reading, says why instead of just showing nothing."""
        if self.image_tree.rowCount() or self.scan_end is None:
            self.empty_label.hide()
            return
        if self.scan_end == "cancelled":
            text = "S'ha cancel·lat la lectura abans de trobar cap imatge."
        elif self.image_tree.search:
            tags = "aquesta etiqueta" if len(self.image_tree.search.tags) == 1 else "aquestes etiquetes"
            text = f"Cap imatge no té {tags}."
        else:
            where = "aquesta carpeta" if len(self.image_tree.folders) == 1 else "aquestes carpetes"
            text = f"No hi ha cap imatge PNG o JPG en {where}"
            text += " ni a les subcarpetes." if self.image_tree.subfolders else "."
        self.empty_label.setText(text + "\nPremi Esc per tornar al menú principal.")
        self.empty_label.show()

    def update_hint(self, old, new):
        """Keeps the hint bar in step with what the keys do: the inline tag editor
        has its own keys while it has the focus."""
        if self.hint_label is None:
            return
        editing = isinstance(new, QLineEdit) and self.view.isAncestorOf(new)
        self.hint_label.setText(HINT_EDITING + (" · " + self.editor_hint if self.editor_hint else "")
                                if editing else HINT_BROWSING)

    def show_editor_hint(self, text):
        self.editor_hint = text
        if self.hint_label is not None and self.view.state() == QAbstractItemView.State.EditingState:
            self.hint_label.setText(HINT_EDITING + (" · " + text if text else ""))

    def known_tags(self):
        """Every tag in use, for suggestions: {lowercase tag: (spelling, images)}. From the tag cache,
        which knows every folder scanned; from the list on screen if the cache can't be read."""
        known = {}
        db = cache.open_cache()
        if db is not None:
            try:
                known = db.all_tags()
            except sqlite3.Error:
                pass
            finally:
                db.close()
        on_screen = {}
        for item in self.image_tree.images:
            for tag in item["tags"]:
                spelling, count = on_screen.get(tag.lower(), (tag, 0))
                on_screen[tag.lower()] = (spelling, count + 1)
        for key, value in on_screen.items():
            known.setdefault(key, value)  # The cache's count covers every folder: keep it when it has one
        return known

    def update_header(self, cancelled=False):
        folders = [breakable(QDir.toNativeSeparators(folder)) for folder in self.image_tree.folders]
        text = f"Carpeta: {folders[0]}" if len(folders) == 1 else f"Carpetes ({len(folders)}): {' · '.join(folders)}"
        if self.image_tree.subfolders:
            text += " (amb subcarpetes)"
        if self.image_tree.search:
            tags, match_any, exact = self.image_tree.search
            if len(tags) == 1:
                label = "l'etiqueta" + (" exacta" if exact else "")
            else:
                label = ("alguna de les etiquetes" if match_any else "totes les etiquetes") + (" exactes" if exact else "")
            text += (f"\nResultats de la cerca per a {label}: {', '.join(tags)}"
                     f" ({self.image_tree.rowCount()} imatges)")
        if self.unreadable:
            count = "1 imatge no s'ha" if self.unreadable == 1 else f"{self.unreadable} imatges no s'han"
            text += f"\n{count} pogut llegir (en ús per un altre programa?). Premi F5 per tornar-ho a provar."
        if self.unreadable_folders:
            count = "1 subcarpeta no s'ha" if self.unreadable_folders == 1 else f"{self.unreadable_folders} subcarpetes no s'han"
            text += f"\n{count} pogut obrir."
        if cancelled:
            text += "\nLectura cancel·lada: la llista és incompleta."
        self.header_label.setText(text)

    def fit_columns(self):
        """Fits the columns to their contents (measuring up to RESIZE_PRECISION rows), except the
        tags: as the last column they fill the rest of the window, and fitting them would undo that."""
        for column in range(TAGS_COLUMN):
            self.view.resizeColumnToContents(column)
            # Windows 11's style draws cells with more padding than it measures: without this
            # margin, a column that just fits its text gets cut off ("79,4..." for "79,4 kB")
            self.view.setColumnWidth(column, self.view.columnWidth(column) + COLUMN_MARGIN)

    def selected_rows(self):
        return sorted({index.row() for index in self.view.selectionModel().selectedRows()})

    def require_selection(self):
        rows = self.selected_rows()
        if not rows:
            QMessageBox.information(self, "SortiFy", "Seleccioni almenys una imatge.")
        return rows

    def open_image(self, index):
        """Opens the double-clicked image in the system's default image viewer.
        One image at a time only: opening many at once can crash the OS.
        Double-clicking the tags column edits the tags instead (see flags in the model)."""
        if index.column() == TAGS_COLUMN:
            return
        row = index.row()
        if not external_viewer.open_image(self.image_tree.path(row)):
            QMessageBox.warning(self, "Error", f"No s'ha pogut obrir:\n\n{self.image_tree.images[row]['name']}")

    def open_current_image(self):
        """Enter: opens the image of the current row (the one with the focus outline),
        whichever column the focus is on."""
        index = self.view.currentIndex()
        if index.isValid():
            self.open_image(index.siblingAtColumn(0))

    def on_tag_key(self):
        """T: with one image selected, edits its tags inline; with several, opens the
        add-tag dialog for all of them. Like the edit buttons, only when no job is running."""
        if not self.edit_buttons[0].isEnabled():
            return
        rows = self.require_selection()
        if len(rows) == 1:
            index = self.image_tree.index(rows[0], TAGS_COLUMN)
            self.view.setCurrentIndex(index)  # Keeps the row selected
            self.view.edit(index)
        elif rows:
            self.add_tag_to_selected()

    def on_tags_edited(self, row, text):
        """The inline editor was closed with text: saves it as the image's whole tag list."""
        tags = parse_tags(text)
        if self.job or tags == self.image_tree.tags(row):
            return  # Unchanged (or, in theory, a job started meanwhile): nothing to write
        self.apply_to_rows([row], partial(replace_tags, new_tags=tags))

    def apply_to_rows(self, rows, change, on_success=None):
        """Runs change(path) on every row in the background. Each row is updated as soon as
        its file is written; at the end, failures are reported and on_success(names) is called."""
        job = EditJob([self.image_tree.path(row) for row in rows], change)
        job.item_done.connect(partial(self.on_item_done, job))
        self.start_job(job, "edit", "Modificant imatges...", partial(self.finish_edit, job, on_success))

    def on_item_done(self, job, path, tags, size, mtime):
        if job is not self.job:
            return
        row = self.image_tree.row_of(path)
        if row is not None:
            self.image_tree.set_tags(row, tags, size, mtime)

    def finish_edit(self, job, on_success):
        self.image_tree.drop_non_matching()  # In search mode, hide images that no longer match
        self.update_header()
        self.update_status()
        if job.is_cancelled():
            QMessageBox.information(
                self, "SortiFy",
                f"Operació cancel·lada: s'han modificat {len(job.done)} de {len(job.paths)} imatge(s).")
        if job.failed:
            QMessageBox.warning(self, "Error", "No s'han pogut modificar:\n\n" + "\n".join(job.failed))
        if on_success and job.done and not job.is_cancelled():
            on_success(job.done)

    def add_tag_to_selected(self):
        """Asks the user to input a tag (or several, comma-separated) and adds it to the selected images"""
        rows = self.require_selection()
        if not rows:
            return
        tags = parse_tags(self.ask_tag("Etiqueta", "Introdueixi l'etiqueta\n(separi-les amb comes per afegir-ne diverses):"))
        if not tags:
            return

        def report(done):
            QMessageBox.information(
                self, "SortiFy",
                f"S'ha afegit l'etiqueta '{', '.join(tags)}' a {len(done)} fitxer(s):\n\n{', '.join(done)}")

        self.apply_to_rows(rows, partial(add_tags, new_tags=tags), report)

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
            self.apply_to_rows([row], partial(remove_tags, tags_to_remove=to_remove))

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

    # --- Folders by tag --------------------------------------------------------------
    def create_tag_folders(self):
        """Copies the selected images into one folder per tag (see FolderJob), after asking
        which tags and where. The originals aren't changed."""
        rows = self.require_selection()
        if not rows:
            return
        images = [(self.image_tree.path(row), self.image_tree.tags(row)) for row in rows]
        tags = {}  # Lowercase -> first spelling: "Fire" and "fire" share a folder
        for _, image_tags in images:
            for tag in image_tags:
                tags.setdefault(tag.lower(), tag)
        if not tags:
            QMessageBox.information(self, "SortiFy", "Les imatges seleccionades no tenen etiquetes.")
            return
        destination = os.path.join(self.image_tree.folders[0], TAG_FOLDERS_NAME)
        dialog = TagFoldersDialog(list(tags.values()), any(not t for _, t in images), destination,
                                  self.pick_folder, self)
        if dialog.exec() != TagFoldersDialog.DialogCode.Accepted:
            return
        job = FolderJob(images, dialog.chosen_tags(), os.path.abspath(dialog.destination), dialog.include_untagged())
        self.start_job(job, "edit", "Copiant imatges...", partial(self.finish_tag_folders, job))

    def finish_tag_folders(self, job):
        folders = "1 carpeta" if len(job.folders) == 1 else f"{len(job.folders)} carpetes"
        copies = "1 còpia" if job.copied == 1 else f"{job.copied} còpies"
        if job.is_cancelled():
            text = f"Còpia cancel·lada: s'han fet {copies} de {len(job.copies)}."
        else:
            text = f"S'han fet {copies} en {folders}."
        if job.already_there:
            text += f"\n{job.already_there} ja hi eren (d'una còpia anterior) i no s'han tornat a copiar."
        if job.failed:
            text += "\n\nNo s'han pogut copiar:\n" + "\n".join(job.failed)
        text += "\n\nCarpeta: " + breakable(QDir.toNativeSeparators(job.destination))
        box = QMessageBox(QMessageBox.Icon.Warning if job.failed else QMessageBox.Icon.Information,
                          "SortiFy", text, parent=self)
        open_button = box.addButton("Obre la carpeta", QMessageBox.ButtonRole.ActionRole) if job.folders else None
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        if open_button is not None and box.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(job.destination))
