import sys
from PyQt6.QtCore import QLibraryInfo, QTranslator
from PyQt6.QtWidgets import QApplication
from ui_main import MainWindow

if __name__ == '__main__':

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

   
    


