"""Shared setup for every test. Tests never touch the user's real data:
- the tag cache and the error log are temporary files (set before the app's modules are imported),
- QSettings (recent folders, window position) is a temporary file, and the real registry key
  is compared before and after the whole run,
- images are copies in a temporary folder,
- the image viewer is never started, and dialogs are answered by the tests,
- Qt draws offscreen, so no window appears.
Run with:  python -m pytest"""
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_SCRATCH = tempfile.mkdtemp(prefix="sortify-tests-")
os.environ["SORTIFY_CACHE_DB"] = os.path.join(_SCRATCH, "cache.db")
os.environ["SORTIFY_LOG"] = os.path.join(_SCRATCH, "sortify.log")

import pytest  # noqa: E402
from PIL import Image  # noqa: E402
from PyQt6.QtCore import QSettings  # noqa: E402
from PyQt6.QtWidgets import QMessageBox  # noqa: E402

import external_viewer  # noqa: E402
import ui_main  # noqa: E402
from metadata_manager import replace_tags  # noqa: E402

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(PROJECT, "assets", "pokemon")
REGISTRY_KEY = r"Software\Sortify\Sortify"


# --- The user's real settings must not change -----------------------------------
def registry_snapshot():
    """Every value under SortiFy's registry key (None if there is no key, or not on Windows)."""
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY_KEY) as key:
            values, index = {}, 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, index)
                except OSError:
                    return values
                values[name] = value
                index += 1
    except FileNotFoundError:
        return None


@pytest.fixture(scope="session", autouse=True)
def real_settings_untouched():
    before = registry_snapshot()
    yield
    assert registry_snapshot() == before, "The tests changed SortiFy's real settings in the registry!"


@pytest.fixture(autouse=True)
def scratch_settings(tmp_path, monkeypatch):
    """Every QSettings("Sortify", "Sortify") in the app becomes this test's own file."""
    path = str(tmp_path / "settings.ini")
    monkeypatch.setattr(ui_main, "QSettings", lambda *args: QSettings(path, QSettings.Format.IniFormat))
    return path


# --- The image viewer is never started ---------------------------------------------
@pytest.fixture(autouse=True)
def opened(monkeypatch):
    """The images the app tried to open. Replaces the lowest level (starting the helper process,
    or opening the file directly), so external_viewer's own logic, like its cooldown, still runs."""
    calls = []

    class FakeProcess:
        def __init__(self, command, **kwargs):
            calls.append(command[-1])

        def poll(self):
            return 0  # Already finished

    monkeypatch.setattr(external_viewer.subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(external_viewer.QDesktopServices, "openUrl",
                        lambda url: calls.append(url.toLocalFile()) or True)
    monkeypatch.setattr(external_viewer, "_last_open", 0.0)
    monkeypatch.setattr(external_viewer, "_helper", None)
    return calls


# --- Message boxes are answered by the tests -----------------------------------------
class Messages(list):
    """The message boxes the app showed, as (kind, text). question() returns self.answer."""
    answer = QMessageBox.StandardButton.Yes


@pytest.fixture(autouse=True)
def messages(monkeypatch):
    shown = Messages()

    class FakeMessageBox:
        StandardButton = QMessageBox.StandardButton

        @staticmethod
        def information(parent, title, text, *args):
            shown.append(("information", text))

        @staticmethod
        def warning(parent, title, text, *args):
            shown.append(("warning", text))

        @staticmethod
        def question(parent, title, text, *args):
            shown.append(("question", text))
            return shown.answer

    monkeypatch.setattr(ui_main, "QMessageBox", FakeMessageBox)
    return shown


# --- Images --------------------------------------------------------------------------
def make_images(folder, tags_by_name):
    """Creates images in folder: copies of the sample PNGs, and a JPG for names ending in .jpg.
    tags_by_name: {"1.png": ["fire"], "photo.jpg": [], ...}. Returns the folder as a string."""
    os.makedirs(folder, exist_ok=True)
    for name, tags in tags_by_name.items():
        path = os.path.join(folder, name)
        if name.lower().endswith((".jpg", ".jpeg")):
            with Image.open(os.path.join(SAMPLES, "1.png")) as img:
                img.convert("RGB").save(path, "JPEG")
        else:
            shutil.copy(os.path.join(SAMPLES, "1.png"), path)
        replace_tags(path, tags)
    return str(folder)


@pytest.fixture
def folder(tmp_path):
    """A folder with four tagged images, an untagged one and a file that isn't an image."""
    path = make_images(tmp_path / "images", {
        "1.png": ["fire"], "2.png": ["fire", "water"], "3.png": ["grass"],
        "4.png": [], "photo.jpg": ["fire", "holiday"]})
    with open(os.path.join(path, "notes.txt"), "w") as f:
        f.write("not an image")
    return path


# --- The main window -----------------------------------------------------------------
@pytest.fixture
def window(qtbot):
    w = ui_main.MainWindow()
    qtbot.addWidget(w)  # Closed after the test (closeEvent waits for any running job)
    w.resize(1000, 600)
    w.show()
    qtbot.waitExposed(w)
    w.activateWindow()  # Keyboard shortcuts only work in the active window
    qtbot.waitUntil(w.isActiveWindow)
    return w


def wait_idle(qtbot, window):
    """Waits until the window's background job (scan or edit) has finished."""
    qtbot.waitUntil(lambda: window.job is None, timeout=15000)
