# Opens an image in the system's default viewer.
# On Windows it also hands the viewer the other images in the folder, so viewers
# like Photos can step through them with their arrows. Photos only uses that list
# when the process that opened the image is no longer running, so SortiFy doesn't
# open it itself: it starts a short-lived helper that opens the image and exits.
# From source the helper is this file; in the packaged app (SortiFy.exe) it is the exe
# itself with HELPER_FLAG, which main.py hands to run_helper.
# Elsewhere, or if the helper can't be started, the file is opened on its own.
import asyncio
import logging
import os
import subprocess
import sys
import time

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices

try:
    from winrt.windows.storage import StorageFile, StorageFolder
    from winrt.windows.storage.search import CommonFileQuery, QueryOptions
    from winrt.windows.system import Launcher, LauncherOptions
except ImportError:  # Not Windows, or the winrt packages aren't installed
    Launcher = None

NEIGHBOR_TYPES = [".png", ".jpg", ".jpeg"]  # Files the viewer's arrows step through
OPEN_COOLDOWN = 2.0  # Seconds after an open during which further opens are ignored
HELPER_FLAG = "--open-image"  # SortiFy.exe --open-image <image path>: run as the helper

_last_open = 0.0     # time.monotonic() of the last open
_helper = None       # The last helper process started


def open_image(path):
    """Opens path in the default viewer. Returns False if it couldn't be opened.
    On Windows the helper's own result isn't awaited, so SortiFy never freezes meanwhile.
    Requests arriving too soon after the previous one are ignored (and count as opened):
    every open starts a new viewer window, and many at once can crash the OS."""
    global _last_open, _helper
    still_opening = _helper is not None and _helper.poll() is None
    if still_opening or time.monotonic() - _last_open < OPEN_COOLDOWN:
        return True
    _last_open = time.monotonic()
    if Launcher is not None:
        try:
            _helper = subprocess.Popen(helper_command(os.path.abspath(path)),
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            return True
        except OSError:  # The helper couldn't be started: open the file alone instead
            logging.getLogger("sortify").exception("Couldn't start the image viewer helper")  # Never silent
    return QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def helper_command(path):
    if getattr(sys, "frozen", False):  # Packaged by PyInstaller: there is no python nor .py file
        return [sys.executable, HELPER_FLAG, path]
    return [sys.executable, os.path.abspath(__file__), path]


def run_helper(path):
    """The helper's whole job: open path with its neighbours, then exit."""
    asyncio.run(_launch_with_neighbors(path))


async def _launch_with_neighbors(path):
    folder = await StorageFolder.get_folder_from_path_async(os.path.dirname(path))
    file = await StorageFile.get_file_from_path_async(path)
    options = LauncherOptions()
    options.neighboring_files_query = folder.create_file_query_with_options(
        QueryOptions(CommonFileQuery.ORDER_BY_NAME, NEIGHBOR_TYPES))
    return await Launcher.launch_file_async(file, options)


if __name__ == "__main__":  # The helper: python external_viewer.py <image path>
    run_helper(sys.argv[1])
