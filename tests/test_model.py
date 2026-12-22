"""What the image list shows (image_tree_model.py)."""
import os
import re

from PyQt6.QtCore import Qt

from image_tree_model import (DATE_COLUMN, FOLDER_COLUMN, SIZE_COLUMN, TAGS_COLUMN, ImageTreeModel,
                              date_text, folder_names, size_text)
from workers import TagSearch

DISPLAY, TOOLTIP, EDIT = Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole, Qt.ItemDataRole.EditRole


def row(name, tags, folder="C:/Photos", root="C:/Photos", size=46587, mtime=1764778680.0):
    return {"root": root, "folder": folder, "name": name, "size": size, "mtime": mtime, "tags": tags}


def model_with(*rows, search=None, folders=("C:/Photos",)):
    model = ImageTreeModel()
    model.reset(list(folders), search)
    model.append_rows(list(rows))
    return model


def text(model, r, column, role=DISPLAY):
    return model.data(model.index(r, column), role)


def test_sizes_like_windows_explorer():
    assert size_text(46587) == "45,5 kB"
    assert size_text(500) == "500 bytes"
    assert size_text(5 * 1024 * 1024) == "5,0 MB"


def test_dates():
    assert re.fullmatch(r"\d\d/\d\d/\d{4} \d\d:\d\d", date_text(1764778680.0))
    assert re.fullmatch(r"\w+, \d+ de \w+ de \d{4}, \d\d:\d\d:\d\d", date_text(1764778680.0, full=True))


def test_folder_names_are_short_unless_two_are_alike():
    assert folder_names(["C:/a/Photos", "C:/b/Holidays"]) == {"C:/a/Photos": "Photos", "C:/b/Holidays": "Holidays"}
    names = folder_names(["C:/a/Photos", "C:/b/photos"])
    assert names["C:/a/Photos"] == os.path.normpath("C:/a/Photos")  # Same name: full paths instead


def test_columns():
    model = model_with(row("1.png", ["fire", "water"]))
    assert [text(model, 0, c) for c in range(5)] == ["1.png", "Photos", "45,5 kB", date_text(1764778680.0),
                                                     "fire, water"]
    assert text(model, 0, SIZE_COLUMN, TOOLTIP) == "46.587 bytes"
    assert text(model, 0, DATE_COLUMN, TOOLTIP) == date_text(1764778680.0, full=True)
    assert text(model, 0, TAGS_COLUMN, TOOLTIP) == "fire, water"  # All of them, even when chips don't fit
    assert text(model, 0, TAGS_COLUMN, EDIT) == "fire, water"     # What the inline editor starts with


def test_only_tags_are_editable():
    model = model_with(row("1.png", []))
    editable = [bool(model.flags(model.index(0, c)) & Qt.ItemFlag.ItemIsEditable) for c in range(5)]
    assert editable == [False, False, False, False, True]


def test_editing_asks_the_window_instead_of_changing_the_row():
    model = model_with(row("1.png", ["fire"]))
    edits = []
    model.tags_edited.connect(lambda r, t: edits.append((r, t)))
    assert model.setData(model.index(0, TAGS_COLUMN), "water") is False
    assert edits == [(0, "water")]
    assert model.tags(0) == ["fire"]  # Updated only once the file is saved


def test_subfolder_rows_show_where_they_are():
    model = model_with(row("2.png", [], folder=os.path.join("C:/Photos", "2024", "summer")))
    assert text(model, 0, FOLDER_COLUMN) == os.path.join("Photos", "2024", "summer")


def test_rows_are_found_by_path():
    model = model_with(row("1.png", []), row("2.png", []))
    assert model.row_of(model.path(1)) == 1
    assert model.row_of("C:/elsewhere/1.png") is None


def test_set_tags_updates_the_row():
    model = model_with(row("1.png", ["fire"]))
    model.set_tags(0, ["water"], 900, 1764778680.0)
    assert text(model, 0, TAGS_COLUMN) == "water"
    assert text(model, 0, SIZE_COLUMN) == "900 bytes"


def test_search_results_that_no_longer_match_are_dropped():
    model = model_with(row("1.png", ["fire"]), row("2.png", ["fire"]), row("3.png", ["fire"]),
                       search=TagSearch(["fire"]))
    model.set_tags(1, ["water"], 1, 0.0)
    model.drop_non_matching()
    assert [model.images[r]["name"] for r in range(model.rowCount())] == ["1.png", "3.png"]
    assert model.row_of(model.path(1)) == 1  # Row numbers follow the removal


def test_without_search_nothing_is_dropped():
    model = model_with(row("1.png", []))
    model.drop_non_matching()
    assert model.rowCount() == 1
