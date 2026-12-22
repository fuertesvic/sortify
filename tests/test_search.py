"""Matching tags (TagSearch) and listing folders (ScanJob), in workers.py.
Jobs are run with run() in the test's own thread: the same work, without waiting for a thread."""
import os
import sys

import pytest

from conftest import make_images
from metadata_manager import TEMP_SUFFIX
from workers import ScanJob, TagSearch


def scan(folders, **options):
    """Runs a ScanJob and returns it with .rows: every row it sent."""
    job = ScanJob(folders, **options)
    job.rows = []
    job.rows_ready.connect(job.rows.extend)
    job.run()
    return job


def names(job):
    return sorted(row["name"] for row in job.rows)


# --- TagSearch -------------------------------------------------------------------------
@pytest.mark.parametrize("search, image_tags, expected", [
    (TagSearch(["fire"]), ["fire", "water"], True),
    (TagSearch(["fire", "water"]), ["fire", "water"], True),
    (TagSearch(["fire", "water"]), ["fire"], False),                      # All of them by default
    (TagSearch(["fire", "grass"], match_any=True), ["fire"], True),       # Any of them
    (TagSearch(["rock", "grass"], match_any=True), ["fire"], False),
    (TagSearch(["FIRE"]), ["Fire"], True),                                # Case doesn't matter
    (TagSearch(["tag"]), ["tag1"], True),                                 # Start of a word is enough
    (TagSearch(["tag"]), ["my tag"], True),
    (TagSearch(["tag"]), ["stag"], False),                                # ...but not the middle of one
    (TagSearch(["tag"], exact=True), ["tag1"], False),                    # Exact: whole tag only
    (TagSearch(["tag1"], exact=True), ["Tag1"], True),
    (TagSearch(["c++"]), ["c++ code"], True),                             # Symbols are taken literally
    (TagSearch(["fire"]), [], False),
])
def test_tag_search(search, image_tags, expected):
    assert search.matches(image_tags) == expected


# --- ScanJob ---------------------------------------------------------------------------
def test_lists_only_images(folder):
    job = scan([folder])
    assert names(job) == ["1.png", "2.png", "3.png", "4.png", "photo.jpg"]  # Not notes.txt
    tags = {row["name"]: row["tags"] for row in job.rows}
    assert tags["2.png"] == ["fire", "water"]
    assert tags["photo.jpg"] == ["fire", "holiday"]
    assert job.done == job.total == 6


def test_search_keeps_only_matching_images(folder):
    assert names(scan([folder], search=TagSearch(["fire"]))) == ["1.png", "2.png", "photo.jpg"]
    assert names(scan([folder], search=TagSearch(["water", "grass"], match_any=True))) == ["2.png", "3.png"]


def test_several_folders(tmp_path):
    a = make_images(tmp_path / "a", {"1.png": ["fire"]})
    b = make_images(tmp_path / "b", {"2.png": ["fire"]})
    job = scan([a, b])
    assert [(row["root"], row["name"]) for row in job.rows] == [(a, "1.png"), (b, "2.png")]


def test_subfolders_only_when_asked(tmp_path):
    root = make_images(tmp_path / "root", {"1.png": ["fire"]})
    make_images(tmp_path / "root" / "sub" / "deeper", {"2.png": ["fire"]})
    assert names(scan([root])) == ["1.png"]
    job = scan([root], subfolders=True)
    assert names(job) == ["1.png", "2.png"]
    assert {row["root"] for row in job.rows} == {root}  # Every row remembers the folder the user chose


def test_hidden_folders_are_skipped(tmp_path):
    root = make_images(tmp_path / "root", {"1.png": []})
    make_images(tmp_path / "root" / ".hidden", {"2.png": []})
    if sys.platform == "win32":
        import ctypes
        hidden = make_images(tmp_path / "root" / "hidden by Windows", {"3.png": []})
        ctypes.windll.kernel32.SetFileAttributesW(hidden, 0x2)  # FILE_ATTRIBUTE_HIDDEN
    assert names(scan([root], subfolders=True)) == ["1.png"]


def test_a_folder_inside_another_chosen_one_is_scanned_once(tmp_path):
    root = make_images(tmp_path / "root", {"1.png": []})
    sub = make_images(tmp_path / "root" / "sub", {"2.png": []})
    assert names(scan([root, sub], subfolders=True)) == ["1.png", "2.png"]


def test_a_missing_folder_is_reported(tmp_path):
    job = scan([str(tmp_path / "gone")])
    assert job.rows == []
    assert list(job.errors) == [str(tmp_path / "gone")]


def test_leftovers_of_an_interrupted_save_are_removed(tmp_path):
    root = make_images(tmp_path, {"1.png": ["fire"]})
    leftover = os.path.join(root, ".1.png" + TEMP_SUFFIX)
    orphan = os.path.join(root, ".gone.png" + TEMP_SUFFIX)  # Its image is missing: may be the only copy
    for path in (leftover, orphan):
        with open(path, "wb") as f:
            f.write(b"half an image")
    job = scan([root])
    assert names(job) == ["1.png"]
    assert not os.path.exists(leftover)
    assert os.path.exists(orphan)


def test_cancelled_scan_stops(folder):
    job = ScanJob([folder])
    job.cancel()
    job.rows = []
    job.rows_ready.connect(job.rows.extend)
    job.run()
    assert job.rows == []
