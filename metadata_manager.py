# Handles the metadata read/write actions.
# Tags are stored as a comma-separated string:
#   - PNG: in the "keywords" text chunk
#   - JPG: in the EXIF UserComment field (written in place, without re-encoding the image)
# The format is detected from the file contents, not its extension.
import os

import piexif
import piexif.helper
from PIL import Image, UnidentifiedImageError
from PIL.PngImagePlugin import PngInfo

PNG_KEY = "keywords"
SUPPORTED_FORMATS = {"PNG", "JPEG"}


def read_image(path):
    """Opens the file once and returns (format, tags).
    format is "PNG" or "JPEG" (from the file contents), or None if it isn't one of those."""
    try:
        with Image.open(path) as img:  # Only reads the header + metadata, not the pixels
            if img.format == "PNG":
                # write_tags puts our chunk before the pixel data, so Pillow already has it
                # in img.info. (img.text would decode the whole image to look past the pixels.)
                return "PNG", parse_tags(img.info.get(PNG_KEY))
            if img.format == "JPEG":
                return "JPEG", _jpeg_tags(img.info.get("exif"))
    except (UnidentifiedImageError, OSError):
        pass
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
    Pass fmt if it is already known, to avoid reopening the file to detect it."""
    fmt = fmt or image_format(path)
    value = ",".join(tags)

    if fmt == "PNG":
        with Image.open(path) as img:
            img.load()  # Read pixels now, since we overwrite the same file
            # Keep any other text metadata, replace ours
            metadata = PngInfo()
            for key, text in getattr(img, "text", {}).items():
                if key != PNG_KEY and isinstance(text, str):
                    metadata.add_text(key, text)
            if value:
                metadata.add_text(PNG_KEY, value)
            img.save(path, "PNG", pnginfo=metadata)

    elif fmt == "JPEG":
        exif = piexif.load(path)
        exif.setdefault("Exif", {})
        if value:
            exif["Exif"][piexif.ExifIFD.UserComment] = piexif.helper.UserComment.dump(value, encoding="unicode")
        else:
            exif["Exif"].pop(piexif.ExifIFD.UserComment, None)
        piexif.insert(piexif.dump(exif), path)  # Writes EXIF in place, no quality loss

    else:
        raise ValueError(f"Format no suportat: {os.path.basename(path)}")


def add_tags(path, new_tags):
    """Adds tags to an image, skipping ones it already has. Returns the resulting tag list."""
    fmt, old_tags = read_image(path)
    tags = old_tags + [tag for tag in new_tags if tag not in old_tags]
    if tags != old_tags:  # Nothing new: leave the file untouched
        write_tags(path, tags, fmt)
    return tags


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
