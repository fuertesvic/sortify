# Background jobs, so the window keeps responding while files are read or written.
# Each job is a QThread whose run() does only file work (no widgets, no model):
# results go back to the main thread through signals, which Qt queues automatically.
# A job stops between files when cancelled, never in the middle of a write.
# Each job opens its own connection to the tag cache (cache.py) for its thread.
import filecmp
import os
import re
import shutil
import sqlite3
import stat
import threading
import time
from typing import NamedTuple

from PyQt6.QtCore import QThread, pyqtSignal

from cache import TagCache, folder_key, open_cache
from metadata_manager import is_work_file, read_image, work_file_original

BATCH_SIZE = 200        # Send scanned rows to the window every 200 files...
BATCH_INTERVAL = 0.1    # ...or every 0.1 s, whichever comes first


def has_image_extension(name):
    """For when opening the file to see what it is isn't possible, or would be too slow."""
    return name.lower().endswith((".png", ".jpg", ".jpeg"))


def is_hidden(entry):
    """True if a folder (an os.scandir entry) is hidden: by its name, or by its Windows attributes."""
    attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)  # Only on Windows
    return entry.name.startswith(".") or bool(attributes & stat.FILE_ATTRIBUTE_HIDDEN)


def is_searchable_folder(entry):
    """True for the subfolders a search goes into: not the hidden ones, nor links to other
    folders (symbolic links, Windows junctions), which could lead round in circles."""
    try:
        is_link = entry.is_symlink() or (hasattr(entry, "is_junction") and entry.is_junction())  # Python 3.12+
        return not is_link and entry.is_dir() and not is_hidden(entry)
    except OSError:
        return False  # Vanished or can't be accessed


class TagSearch(NamedTuple):
    """What the user searched for: images with all of these tags, or with any of them.
    Unless exact, the start of any word of a tag is enough: "tag" finds tag1 and "my tag"."""
    tags: list
    match_any: bool = False
    exact: bool = False

    def matches(self, image_tags):
        """True if an image with image_tags is a result of this search, ignoring case."""
        image_tags = [tag.lower() for tag in image_tags]
        found = (any(self.same(wanted.lower(), tag) for tag in image_tags) for wanted in self.tags)
        return any(found) if self.match_any else all(found)

    def same(self, wanted, tag):
        if self.exact:
            return wanted == tag
        return re.search(r"(?<!\w)" + re.escape(wanted), tag) is not None  # No letter or digit just before


class Job(QThread):
    progress = pyqtSignal(int, int)     # done, total

    def __init__(self):
        super().__init__()
        self._cancelled = threading.Event()
        self.cache = None               # This thread's TagCache connection, opened in run()

    def cancel(self):
        self._cancelled.set()

    def is_cancelled(self):
        return self._cancelled.is_set()

    def run(self):
        self.cache = open_cache()
        try:
            self.work()
        finally:
            if self.cache:
                self.cache.close()

    def cached(self, method, *args, default=None):
        """Calls a TagCache method. If the database fails, stops using it for the rest of
        the job: the job carries on reading the files, as it would without a cache."""
        if self.cache is None:
            return default
        try:
            return method(self.cache, *args)
        except sqlite3.Error:
            self.cache.close()
            self.cache = None
            return default


class ScanJob(Job):
    """Lists one or more folders and gets the tags of every supported image: from the cache if the
    file's size and modification time haven't changed, otherwise by reading the file (and saving what
    was read). If search (a TagSearch) is given, keeps only the images that match it.
    refresh=True ignores the cache and reads every file. Rows are sent in batches through rows_ready.
    subfolders=True includes every level of subfolders, but then only opens files with an image
    extension: opening everything to see what it is would take too long."""
    rows_ready = pyqtSignal(list)       # [{"root" (the folder the user chose), "folder", "name", "size", "mtime", "tags"}, ...]

    def __init__(self, folders, search=None, refresh=False, subfolders=False):
        super().__init__()
        self.folders = folders
        self.search = search
        self.refresh = refresh
        self.subfolders = subfolders
        self.errors = {}                # folder -> error, for the chosen folders that can't be read
        self.unreadable_folders = 0     # Subfolders that can't be read
        self.unreadable = 0             # Images that couldn't be read (e.g. locked by another program)
        self.files_read = 0             # How many files had to be opened (the rest came from the cache)
        self.leftovers_removed = 0      # Temporary/backup files of interrupted saves deleted
        self.done = self.total = 0      # Files, counting every folder
        self.batch = []                 # Rows not sent yet
        self.last_emit = time.monotonic()

    def work(self):
        listed = []                     # List every folder first, to know the total for the progress bar
        seen = set()                    # So a folder inside another chosen one isn't scanned twice
        for root in self.folders:
            pending = [root]
            while pending:
                if self.is_cancelled():
                    return
                folder = pending.pop()
                if folder_key(folder) in seen:
                    continue
                seen.add(folder_key(folder))
                try:
                    # scandir gives size/mtime with the listing (free on Windows), no extra call per file
                    with os.scandir(folder) as scan:
                        entries = sorted(scan, key=lambda e: e.name)
                    all_files = [e for e in entries if e.is_file()]
                except OSError as e:
                    if folder == root:
                        self.errors[root] = e
                    else:
                        self.unreadable_folders += 1
                    continue
                self.remove_leftovers(all_files)
                files = [e for e in all_files if not is_work_file(e.name)]
                if self.subfolders:
                    files = [e for e in files if has_image_extension(e.name)]
                    pending += reversed([e.path for e in entries if is_searchable_folder(e)])
                listed.append((root, folder, files))
                self.total += len(files)
        for root, folder, files in listed:
            if self.is_cancelled():
                break
            self.scan_folder(root, folder, files)
        self.send_rows()

    def send_rows(self):
        if self.batch:
            self.rows_ready.emit(self.batch)
            self.batch = []

    def scan_folder(self, root, folder, files):
        known = self.cached(TagCache.folder_rows, folder, default={})
        to_save = []
        for entry in files:
            if self.is_cancelled():
                break
            saved = known.pop(entry.name, None)
            try:
                info = entry.stat()
                if saved and not self.refresh and saved[:2] == (info.st_size, info.st_mtime_ns):
                    fmt, tags = saved[2], saved[3]
                else:
                    self.files_read += 1
                    try:
                        fmt, tags = read_image(entry.path)
                    except OSError:
                        raise  # Can't be read now: don't save anything, so the next scan tries again
                    except Exception:
                        fmt, tags = None, []  # Corrupt image: remember to skip it until the file changes
                    to_save.append((entry.name, info.st_size, info.st_mtime_ns, fmt, tags))
            except FileNotFoundError:
                fmt = None  # Deleted since the folder was listed
            except OSError:
                fmt = None
                self.unreadable += has_image_extension(entry.name)
            if fmt and not (self.search and not self.search.matches(tags)):
                self.batch.append({"root": root, "folder": folder, "name": entry.name,
                                   "size": info.st_size, "mtime": info.st_mtime, "tags": tags})
            self.done += 1
            now = time.monotonic()
            if (len(self.batch) >= BATCH_SIZE or len(to_save) >= BATCH_SIZE
                    or now - self.last_emit >= BATCH_INTERVAL or self.done == self.total):
                self.send_rows()
                if to_save:
                    self.cached(TagCache.save, folder, to_save)
                    to_save = []
                self.progress.emit(self.done, self.total)
                self.last_emit = now
        if to_save:
            self.cached(TagCache.save, folder, to_save)
        # What is left is no longer in the folder, except for the files a subfolder search skips
        gone = [name for name in known if not self.subfolders or has_image_extension(name)]
        if not self.is_cancelled() and gone:
            self.cached(TagCache.remove, folder, gone)

    def remove_leftovers(self, all_files):
        """Deletes temporary/backup files left by a save that was interrupted (crash, power cut),
        but only when their image is still there: then it is complete, and the leftover is
        never the only copy."""
        names = {e.name for e in all_files}
        for entry in all_files:
            original = work_file_original(entry.name)
            if original and original in names:
                try:
                    os.remove(entry.path)
                    self.leftovers_removed += 1
                except OSError:
                    pass  # In use or already gone: try again on the next scan


class EditJob(Job):
    """Runs change(path) on every path; change returns the image's new tag list."""
    item_done = pyqtSignal(str, list, object, float)    # path, tags, size, mtime (object: sizes can pass 2 GB)

    def __init__(self, paths, change):
        super().__init__()
        self.paths = paths
        self.change = change
        self.done = []      # Names that were modified
        self.failed = []    # "name: error" for the ones that couldn't be

    def work(self):
        total = len(self.paths)
        for count, path in enumerate(self.paths, 1):
            if self.is_cancelled():
                break
            name = os.path.basename(path)
            try:
                tags = self.change(path)
                stat = os.stat(path)
            except Exception as e:
                self.failed.append(f"{name}: {e}")
            else:
                self.done.append(name)
                # If this fails, the cache still has the old size/mtime, so the next scan rereads the file
                self.cached(TagCache.update_tags, path, tags, stat.st_size, stat.st_mtime_ns)
                self.item_done.emit(path, tags, stat.st_size, stat.st_mtime)
            self.progress.emit(count, total)


# --- Folders by tag ------------------------------------------------------------------------
UNTAGGED_FOLDER = "Sense etiqueta"
INVALID_NAME_CHARACTERS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}


def folder_name(tag):
    """A folder name Windows accepts for a tag: "a/b" -> "a_b", "CON" -> "_CON", "etc." -> "etc"."""
    name = INVALID_NAME_CHARACTERS.sub("_", tag).strip().rstrip(". ")
    if name.split(".")[0].strip().upper() in RESERVED_NAMES:
        name = "_" + name
    return name or "_"


def copy_target(folder, name, source):
    """Where to copy source as folder/name without overwriting anything: (path, already_there).
    A file with the same name and the same contents means it was copied before: (its path, True).
    A different one gets a free name instead: "1 (2).png", "1 (3).png"..."""
    stem, extension = os.path.splitext(name)
    target, number = os.path.join(folder, name), 2
    while os.path.exists(target):
        if os.path.isfile(target) and filecmp.cmp(target, source, shallow=False):
            return target, True
        target, number = os.path.join(folder, f"{stem} ({number}){extension}"), number + 1
    return target, False


class FolderJob(Job):
    """Copies images into one folder per tag, inside destination: an image with two of the chosen
    tags goes into both folders. The originals aren't changed. Tags that differ only in case share
    a folder (Windows doesn't tell "Fire" and "fire" apart). With untagged=True, images without
    tags go into UNTAGGED_FOLDER. images: [(path, tags)]. Never overwrites a file."""

    def __init__(self, images, tags, destination, untagged=False):
        super().__init__()
        self.destination = destination
        folders = {}  # Lowercase tag -> folder name, from the first spelling chosen
        for tag in tags:
            folders.setdefault(tag.lower(), folder_name(tag))
        self.copies = []  # (source, folder name): what to do, in order
        for path, image_tags in images:
            if image_tags:
                names = []
                for tag in image_tags:
                    name = folders.get(tag.lower())
                    if name and name.lower() not in (n.lower() for n in names):
                        names.append(name)
            else:
                names = [UNTAGGED_FOLDER] if untagged else []
            self.copies += [(path, name) for name in names]
        self.copied = 0         # Files written
        self.already_there = 0  # Identical files found in place (copied before)
        self.folders = set()    # Folder names that received an image
        self.failed = []        # "name: error"

    def work(self):
        total = len(self.copies)
        for count, (source, name) in enumerate(self.copies, 1):
            if self.is_cancelled():
                break
            folder = os.path.join(self.destination, name)
            try:
                os.makedirs(folder, exist_ok=True)
                target, already_there = copy_target(folder, os.path.basename(source), source)
                if already_there:
                    self.already_there += 1
                else:
                    shutil.copy2(source, target)  # Keeps the file's dates
                    self.copied += 1
                self.folders.add(name)
            except OSError as e:
                self.failed.append(f"{os.path.basename(source)} → {name}: {e.strerror or e}")
            self.progress.emit(count, total)
