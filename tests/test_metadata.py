"""Reading and writing tags inside PNG and JPG files (metadata_manager.py)."""
import os
import sys

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from conftest import make_images
from metadata_manager import (TEMP_SUFFIX, add_tags, parse_tags, read_image, read_tags, remove_tags,
                              replace_tags, work_file_original, write_tags)


@pytest.fixture(params=["image.png", "image.jpg"])
def image(request, tmp_path):
    """The same tests run on a PNG and on a JPG."""
    make_images(tmp_path, {request.param: []})
    return str(tmp_path / request.param)


def test_parse_tags_cleans_the_text():
    assert parse_tags(" a, b ,, a,  ") == ["a", "b"]
    assert parse_tags("") == []
    assert parse_tags(None) == []


def test_new_image_has_no_tags(image):
    assert read_tags(image) == []


def test_format_comes_from_the_contents(image, tmp_path):
    expected = "PNG" if image.endswith(".png") else "JPEG"
    assert read_image(image)[0] == expected
    disguised = str(tmp_path / "disguised.txt")  # Wrong extension: still recognised
    os.rename(image, disguised)
    assert read_image(disguised)[0] == expected


def test_add_tags_skips_the_ones_already_there(image):
    assert add_tags(image, ["fire", "water"]) == ["fire", "water"]
    assert add_tags(image, ["water", "grass"]) == ["fire", "water", "grass"]
    assert read_tags(image) == ["fire", "water", "grass"]


def test_replace_tags(image):
    add_tags(image, ["fire", "water"])
    replace_tags(image, ["grass"])
    assert read_tags(image) == ["grass"]


def test_remove_some_tags(image):
    add_tags(image, ["fire", "water", "grass"])
    assert remove_tags(image, ["water"]) == ["fire", "grass"]
    assert read_tags(image) == ["fire", "grass"]


def test_remove_all_tags(image):
    add_tags(image, ["fire", "water"])
    assert remove_tags(image) == []
    assert read_tags(image) == []


def test_unicode_and_spaces_survive(image):
    replace_tags(image, ["vacances d'estiu", "ñandú", "日本"])
    assert read_tags(image) == ["vacances d'estiu", "ñandú", "日本"]


def test_no_change_leaves_the_file_untouched(image):
    add_tags(image, ["fire"])
    before = os.stat(image).st_mtime_ns
    add_tags(image, ["fire"])
    remove_tags(image, ["water"])
    replace_tags(image, ["fire"])
    assert os.stat(image).st_mtime_ns == before


def test_saving_leaves_no_temporary_files(image):
    add_tags(image, ["fire"])
    assert sorted(os.listdir(os.path.dirname(image))) == [os.path.basename(image)]


def test_the_picture_itself_is_not_changed(image):
    with Image.open(image) as img:
        pixels = img.tobytes()
    add_tags(image, ["fire"])
    with Image.open(image) as img:
        assert img.tobytes() == pixels  # JPG: only the EXIF block changes, no re-encoding


def test_other_png_text_is_kept(tmp_path):
    path = str(tmp_path / "a.png")
    info = PngInfo()
    info.add_text("Author", "Victor")
    Image.new("RGB", (4, 4)).save(path, pnginfo=info)
    add_tags(path, ["fire"])
    with Image.open(path) as img:
        assert img.text["Author"] == "Victor"
    assert read_tags(path) == ["fire"]


def test_a_file_that_is_not_an_image(tmp_path):
    path = tmp_path / "notes.png"
    path.write_text("not really a picture")
    assert read_image(str(path)) == (None, [])
    with pytest.raises(ValueError):
        write_tags(str(path), ["fire"])


def test_work_file_names():
    assert work_file_original(".photo.png" + TEMP_SUFFIX) == "photo.png"
    assert work_file_original("photo.png") is None


@pytest.mark.skipif(sys.platform != "win32", reason="Locking a file for reading is Windows-only")
def test_a_locked_image_raises_instead_of_looking_untagged(tmp_path):
    """Taking a locked image for an untagged one would make an edit erase its tags."""
    import ctypes
    from ctypes import wintypes
    path = make_images(tmp_path, {"1.png": ["fire"]}) + os.sep + "1.png"
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    GENERIC_READ, OPEN_EXISTING, NO_SHARING = 0x80000000, 3, 0
    handle = kernel32.CreateFileW(path, GENERIC_READ, NO_SHARING, None, OPEN_EXISTING, 0, None)
    assert handle != wintypes.HANDLE(-1).value
    try:
        with pytest.raises(OSError):
            read_image(path)
        with pytest.raises(OSError):
            add_tags(path, ["water"])
    finally:
        kernel32.CloseHandle(handle)
    assert read_tags(path) == ["fire"]
