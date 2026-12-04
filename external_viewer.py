# Opens an image in the system's default viewer.
# On Windows it also hands the viewer the other images in the folder, so viewers
# like Photos can step through them with their arrows. Photos only uses that list
# when the process that opened the image is no longer running, so SortiFy doesn't
# open it itself: it runs this file as a short-lived helper that opens the image
# and exits. Elsewhere, or if the helper can't be started, the file is opened on its own.
import asyncio
import os
import subprocess
import sys
import traceback

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices

try:
    from winrt.windows.storage import StorageFile, StorageFolder
    from winrt.windows.storage.search import CommonFileQuery, QueryOptions
    from winrt.windows.system import Launcher, LauncherOptions
except ImportError:  # Not Windows, or the winrt packages aren't installed
    Launcher = None

NEIGHBOR_TYPES = [".png", ".jpg", ".jpeg"]  # Files the viewer's arrows step through


def open_image(path):
    """Opens path in the default viewer. Returns False if it couldn't be opened.
    On Windows the helper's own result isn't awaited, so SortiFy never freezes meanwhile."""
    if Launcher is not None:
        try:
            subprocess.Popen([sys.executable, os.path.abspath(__file__), os.path.abspath(path)],
                             creationflags=subprocess.CREATE_NO_WINDOW)
            return True
        except OSError:  # The helper couldn't be started: open the file alone instead
            traceback.print_exc()  # A failed launch should never be silent
    return QDesktopServices.openUrl(QUrl.fromLocalFile(path))


async def _launch_with_neighbors(path):
    folder = await StorageFolder.get_folder_from_path_async(os.path.dirname(path))
    file = await StorageFile.get_file_from_path_async(path)
    options = LauncherOptions()
    options.neighboring_files_query = folder.create_file_query_with_options(
        QueryOptions(CommonFileQuery.ORDER_BY_NAME, NEIGHBOR_TYPES))
    return await Launcher.launch_file_async(file, options)


if __name__ == "__main__":  # The helper: python external_viewer.py <image path>
    asyncio.run(_launch_with_neighbors(sys.argv[1]))
