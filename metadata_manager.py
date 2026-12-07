# Handles the metadata read/write actions.
# Tags are stored as a comma-separated string:
#   - PNG: in the "keywords" text chunk
#   - JPG: in the EXIF UserComment field (without re-encoding the image)
# The format is detected from the file contents, not its extension.
# Images are saved safely: the new version is written to a temporary file next to the original
# and then swapped in, so a crash, power cut or full disk never leaves a half-written image.
import ctypes
import io
import os
import shutil
import sys
import time

import piexif
import piexif.helper
from PIL import Image
from PIL.PngImagePlugin import PngInfo

PNG_KEY = "keywords"
SUPPORTED_FORMATS = {"PNG", "JPEG"}
TEMP_SUFFIX = ".sortify-tmp"    # New version being written: ".photo.png.sortify-tmp"
BACKUP_SUFFIX = ".sortify-bak"  # Original during the swap; deleted right after
SWAP_ATTEMPTS = 5               # Retries if the file is briefly locked (antivirus scan, open in a viewer)


def is_work_file(name):
    """True for Sortify's temporary/backup files, which the folder view must not show."""
    return name.endswith((TEMP_SUFFIX, BACKUP_SUFFIX))


def work_file_original(name):
    """The image a temporary/backup file belongs to: ".photo.png.sortify-tmp" -> "photo.png"."""
    for suffix in (TEMP_SUFFIX, BACKUP_SUFFIX):
        if name.startswith(".") and name.endswith(suffix):
            return name[1:-len(suffix)]
    return None


def read_image(path):
    """Opens the file once and returns (format, tags).
    format is "PNG" or "JPEG" (from the file contents), or None if it isn't one of those.
    Raises OSError if the file can't be read (e.g. locked by another program): its tags are then
    unknown, and taking them for "no tags" would make an edit erase them."""
    try:
        with Image.open(path) as img:  # Only reads the header + metadata, not the pixels
            if img.format == "PNG":
                # write_tags puts our chunk before the pixel data, so Pillow already has it
                # in img.info. (img.text would decode the whole image to look past the pixels.)
                return "PNG", parse_tags(img.info.get(PNG_KEY))
            if img.format == "JPEG":
                return "JPEG", _jpeg_tags(img.info.get("exif"))
    except OSError as e:
        if e.errno is not None:  # From the system. Pillow's own errors (not an image, damaged) have none
            raise
    return None, []


def _jpeg_tags(exif_bytes):
    """Reads our tags from the EXIF block Pillow already loaded (no second file read)."""
    if not exif_bytes:
        return []
    raw = piexif.load(exif_bytes).get("Exif", {}).get(piexif.ExifIFD.UserComment)
    if not raw:
        return []
    try:
        # Standard UserComment, prefixed with its charset (ASCII/UNICODE/JIS)
        return parse_tags(piexif.helper.UserComment.load(raw))
    except ValueError:
        return []  # Not written by this app's current format: treat as untagged


def image_format(path):
    """Returns "PNG" or "JPEG" based on the file contents, or None if it isn't one of those."""
    return read_image(path)[0]


def is_supported_image(path):
    """True if the file is an image format whose tags we can read/write."""
    return image_format(path) is not None


def parse_tags(text):
    """Turns a comma-separated string into a clean list of tags (no blanks, no duplicates)."""
    tags = []
    for tag in (text or "").split(","):
        tag = tag.strip()
        if tag and tag not in tags:
            tags.append(tag)
    return tags


def read_tags(path):
    """Returns the list of tags stored in the metadata of a PNG/JPG image ([] if none or unsupported)."""
    return read_image(path)[1]


def write_tags(path, tags, fmt=None):
    """Replaces the tags of a PNG/JPG image with the given list (an empty list clears them).
    Pass fmt if it is already known, to avoid reopening the file to detect it.
    If anything fails, the original file is left as it was."""
    fmt = fmt or image_format(path)
    value = ",".join(tags)
    with open(path, "rb") as f:
        data = f.read()  # Work from memory, so the original isn't held open while it is swapped

    if fmt == "PNG":
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            # Keep any other text metadata, replace ours
            metadata = PngInfo()
            for key, text in getattr(img, "text", {}).items():
                if key != PNG_KEY and isinstance(text, str):
                    metadata.add_text(key, text)
            if value:
                metadata.add_text(PNG_KEY, value)
            _save_safely(path, lambda f: img.save(f, "PNG", pnginfo=metadata))

    elif fmt == "JPEG":
        exif = piexif.load(data)
        exif.setdefault("Exif", {})
        if value:
            exif["Exif"][piexif.ExifIFD.UserComment] = piexif.helper.UserComment.dump(value, encoding="unicode")
        else:
            exif["Exif"].pop(piexif.ExifIFD.UserComment, None)
        new_data = io.BytesIO()
        piexif.insert(piexif.dump(exif), data, new_data)  # Only the EXIF block changes: no quality loss
        _save_safely(path, lambda f: f.write(new_data.getvalue()))

    else:
        raise ValueError(f"Format no suportat: {os.path.basename(path)}")


# --- Safe saving -------------------------------------------------------------
def _save_safely(path, write):
    """Calls write(file) on a temporary file next to path, forces it to disk, then swaps it
    in for path. At every moment one complete version of the image exists, old or new."""
    folder, name = os.path.split(os.path.abspath(path))
    temp = os.path.join(folder, "." + name + TEMP_SUFFIX)
    try:
        with open(temp, "wb") as f:
            write(f)
            f.flush()
            os.fsync(f.fileno())  # Otherwise a power cut could keep the swap but lose the data
        _swap(temp, path)
    except BaseException:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise


if sys.platform == "win32":
    from ctypes import wintypes

    _ReplaceFileW = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
    _ReplaceFileW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                              wintypes.DWORD, wintypes.LPVOID, wintypes.LPVOID]
    _ReplaceFileW.restype = wintypes.BOOL

    # Failures where both files keep their names (nothing to undo): worth retrying
    _RETRYABLE = {
        5,      # ERROR_ACCESS_DENIED
        32,     # ERROR_SHARING_VIOLATION: open in another program, or being scanned
        1175,   # ERROR_UNABLE_TO_REMOVE_REPLACED
        1176,   # ERROR_UNABLE_TO_MOVE_REPLACEMENT (with a backup name given)
    }
    _ORIGINAL_MOVED_TO_BACKUP = 1177  # ERROR_UNABLE_TO_MOVE_REPLACEMENT_2

    def _swap(temp, path):
        """Swaps with ReplaceFileW, which keeps the original's creation date, attributes,
        permissions and hidden data streams (e.g. the "downloaded from the internet" mark)."""
        folder, name = os.path.split(os.path.abspath(path))
        backup = os.path.join(folder, "." + name + BACKUP_SUFFIX)
        for attempt in range(1, SWAP_ATTEMPTS + 1):
            if _ReplaceFileW(path, temp, backup, 0, None, None):
                try:
                    os.remove(backup)
                except OSError:
                    pass  # Harmless: hidden from the folder view, replaced on the next save
                return
            error = ctypes.get_last_error()
            if error == _ORIGINAL_MOVED_TO_BACKUP:
                os.replace(backup, path)  # Put the original back under its name, then give up
                break
            if error not in _RETRYABLE or attempt == SWAP_ATTEMPTS:
                break
            time.sleep(0.1 * attempt)  # 0.1 + 0.2 + 0.3 + 0.4 s at most
        raise OSError(error, f"No s'ha pogut desar (fitxer bloquejat o en ús?): {ctypes.FormatError(error).strip()}")
else:
    def _swap(temp, path):
        shutil.copymode(path, temp)  # Keep permissions (not times: the new mtime is how the cache sees the change)
        os.replace(temp, path)


def add_tags(path, new_tags):
    """Adds tags to an image, skipping ones it already has. Returns the resulting tag list."""
    fmt, old_tags = read_image(path)
    tags = old_tags + [tag for tag in new_tags if tag not in old_tags]
    if tags != old_tags:  # Nothing new: leave the file untouched
        write_tags(path, tags, fmt)
    return tags


def replace_tags(path, new_tags):
    """Replaces all the tags of an image with new_tags. Returns the resulting tag list."""
    fmt, old_tags = read_image(path)
    if new_tags != old_tags:  # Same list: leave the file untouched
        write_tags(path, new_tags, fmt)
    return new_tags


def remove_tags(path, tags_to_remove=None):
    """Removes the given tags from an image, or all of them if none are given. Returns the resulting tag list."""
    fmt, old_tags = read_image(path)
    if tags_to_remove is None:
        tags = []
    else:
        tags = [tag for tag in old_tags if tag not in tags_to_remove]
    if tags != old_tags:  # Nothing to remove: leave the file untouched
        write_tags(path, tags, fmt)
    return tags
