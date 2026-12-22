"""The tag cache (cache.py): files that haven't changed aren't read again.
Uses the temporary database conftest.py sets up, never the real one."""
import os

import cache
from metadata_manager import add_tags
from test_search import names, scan
from workers import EditJob


def test_the_cache_is_a_temporary_one():
    assert cache.DB_PATH == os.environ["SORTIFY_CACHE_DB"]
    assert "sortify-tests-" in cache.DB_PATH


def test_second_scan_reads_nothing(folder):
    cache.prepare()
    assert scan([folder]).files_read == 6
    again = scan([folder])
    assert again.files_read == 0
    assert names(again) == ["1.png", "2.png", "3.png", "4.png", "photo.jpg"]
    assert {row["name"]: row["tags"] for row in again.rows}["2.png"] == ["fire", "water"]


def test_a_changed_file_is_read_again(folder):
    cache.prepare()
    scan([folder])
    add_tags(os.path.join(folder, "1.png"), ["new"])  # Changes size and modification time
    job = scan([folder])
    assert job.files_read == 1
    assert {row["name"]: row["tags"] for row in job.rows}["1.png"] == ["fire", "new"]


def test_refresh_reads_everything(folder):
    cache.prepare()
    scan([folder])
    assert scan([folder], refresh=True).files_read == 6


def test_a_deleted_file_disappears(folder):
    cache.prepare()
    scan([folder])
    os.remove(os.path.join(folder, "3.png"))
    assert "3.png" not in names(scan([folder]))


def test_edits_update_the_cache(folder):
    """After SortiFy changes a file itself, the next scan doesn't need to read it."""
    cache.prepare()
    scan([folder])
    path = os.path.join(folder, "4.png")
    edit = EditJob([path], lambda p: add_tags(p, ["edited"]))
    edit.run()
    assert edit.done == ["4.png"] and edit.failed == []
    job = scan([folder])
    assert job.files_read == 0
    assert {row["name"]: row["tags"] for row in job.rows}["4.png"] == ["edited"]


def test_a_damaged_cache_is_rebuilt(tmp_path):
    damaged = str(tmp_path / "damaged.db")
    with open(damaged, "wb") as f:
        f.write(b"this is not a database" * 100)
    try:
        assert cache.prepare(damaged)
        db = cache.open_cache(damaged)
        db.save(str(tmp_path), [("1.png", 10, 20, "PNG", ["Fire"])])
        assert db.folder_rows(str(tmp_path)) == {"1.png": (10, 20, "PNG", ["Fire"])}
        assert db.find("fire") == [(cache.folder_key(str(tmp_path)), "1.png")]  # Found ignoring case
        db.close()
    finally:
        cache.prepare()  # Back to the session's temporary cache
