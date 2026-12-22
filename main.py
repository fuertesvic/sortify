import sys

import error_log
import external_viewer

if __name__ == '__main__':

    # Packaged app only: SortiFy.exe starts itself as the image viewer helper (see external_viewer)
    if len(sys.argv) == 3 and sys.argv[1] == external_viewer.HELPER_FLAG:
        error_log.setup(announce=False)  # It runs on every image opened: only log if it fails
        external_viewer.run_helper(sys.argv[2])
        sys.exit()

    # First thing, so any error from here on is written to the log (SortiFy.exe has no console)
    error_log.setup()

    from PyQt6.QtCore import QLibraryInfo, QTranslator
    from PyQt6.QtWidgets import QApplication
    from ui_main import MainWindow

    # Create app - Needed to set widgets on top
    app = QApplication([])

    # Qt's own buttons and menus in Catalan ("D'acord", "Cancel·la", "Sí"...).
    # If the translation file is missing they stay in English
    translator = QTranslator(app)
    if translator.load("qtbase_ca", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)

    # Main Window
    window = MainWindow()
    window.show()

    # Start and handle the event loop
    sys.exit(app.exec())
