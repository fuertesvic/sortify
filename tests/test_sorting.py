"""Sorting the list by column (ImageTreeModel.sort, and clicking the headers in the window)."""
import os

import pytest
from PyQt6.QtCore import QItemSelectionModel, QPoint, Qt
from PyQt6.QtTest import QTest

from conftest import make_images, wait_idle
from image_tree_model import (DATE_COLUMN, FOLDER_COLUMN, SIZE_COLUMN, TAGS_COLUMN, ImageTreeModel,
                              natural_key)

ASC, DESC = Qt.SortOrder.AscendingOrder, Qt.SortOrder.DescendingOrder


def row(name, tags=(), size=100, mtime=0.0, folder="C:/Photos", root="C:/Photos"):
    return {"root": root, "folder": folder, "name": name, "size": size, "mtime": mtime, "tags": list(tags)}


def names(model):
    return [item["name"] for item in model.images]


def model_with(*rows, folders=("C:/Photos",)):
    model = ImageTreeModel()
    model.reset(list(folders))
    model.append_rows(list(rows))
    return model


def test_names_in_number_order_like_explorer():
    names_ = ["10.png", "2.png", "B.png", "a.png", "é.png", "f.png", "1.png", "img10.png", "img2.png"]
    assert sorted(names_, key=natural_key) == ["1.png", "2.png", "10.png", "a.png", "B.png", "é.png", "f.png",
                                               "img2.png", "img10.png"]


def test_sorted_by_name_from_the_start():
    model = model_with(row("10.png"), row("2.png"), row("1.png"))
    assert names(model) == ["1.png", "2.png", "10.png"]


def test_reverse_order():
    model = model_with(row("10.png"), row("2.png"), row("1.png"))
    model.sort(0, DESC)
    assert names(model) == ["10.png", "2.png", "1.png"]


@pytest.mark.parametrize("column, expected", [
    (SIZE_COLUMN, ["c.png", "a.png", "b.png"]),
    (DATE_COLUMN, ["b.png", "c.png", "a.png"]),
    (TAGS_COLUMN, ["c.png", "a.png", "b.png"]),   # tag2 before tag10, untagged last
])
def test_each_column(column, expected):
    model = model_with(row("a.png", ["tag10"], size=200, mtime=30.0),
                       row("b.png", [], size=300, mtime=10.0),
                       row("c.png", ["tag2"], size=100, mtime=20.0))
    model.sort(column, ASC)
    assert names(model) == expected


def test_ties_are_sorted_by_name():
    model = model_with(row("b.png", size=1), row("a.png", size=1), row("10.png", size=1), row("9.png", size=1))
    model.sort(SIZE_COLUMN, ASC)
    assert names(model) == ["9.png", "10.png", "a.png", "b.png"]


def test_by_folder(tmp_path):
    model = ImageTreeModel()
    model.reset(["C:/Photos"], subfolders=True)
    model.append_rows([row("1.png", folder="C:/Photos/b"), row("2.png", folder="C:/Photos/a"),
                       row("3.png", folder="C:/Photos")])
    model.sort(FOLDER_COLUMN, ASC)
    assert names(model) == ["3.png", "2.png", "1.png"]


def test_rows_arriving_later_go_into_their_place():
    model = model_with(row("1.png"), row("10.png"))
    model.append_rows([row("2.png"), row("0.png")])
    assert names(model) == ["0.png", "1.png", "2.png", "10.png"]
    assert model.row_of(model.path(2)) == 2 and model.images[2]["name"] == "2.png"


def test_the_chosen_order_is_kept_for_new_rows():
    model = model_with(row("1.png"), row("2.png"))
    model.sort(0, DESC)
    model.append_rows([row("3.png")])
    assert names(model) == ["3.png", "2.png", "1.png"]


def test_finding_rows_by_path_after_sorting():
    model = model_with(row("1.png"), row("2.png"), row("3.png"))
    model.sort(0, DESC)
    assert [model.row_of(os.path.join("C:/Photos", n)) for n in ("1.png", "2.png", "3.png")] == [2, 1, 0]


def test_the_selection_follows_its_images():
    model = model_with(row("1.png"), row("2.png"), row("3.png"))
    selection = QItemSelectionModel(model)
    selection.select(model.index(0, 0), QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
    selection.setCurrentIndex(model.index(1, 0), QItemSelectionModel.SelectionFlag.NoUpdate)
    model.sort(0, DESC)
    assert [model.images[i.row()]["name"] for i in selection.selectedRows()] == ["1.png"]
    assert model.images[selection.currentIndex().row()]["name"] == "2.png"


def test_editing_tags_does_not_move_the_row():
    model = model_with(row("a.png", ["x"]), row("b.png", ["y"]))
    model.sort(TAGS_COLUMN, ASC)
    model.set_tags(0, ["z"], 100, 0.0)
    assert names(model) == ["a.png", "b.png"]


# --- In the window ---------------------------------------------------------------------
def click_header(window, column):
    header = window.view.horizontalHeader()
    x = header.sectionViewportPosition(column) + header.sectionSize(column) // 2
    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(x, header.height() // 2))


def test_clicking_a_header_sorts_and_is_remembered(qtbot, window, tmp_path):
    folder = make_images(tmp_path / "f", {"10.png": [], "2.png": ["b"], "1.png": ["a"]})
    window.open_folders([folder])
    wait_idle(qtbot, window)
    assert names(window.image_tree) == ["1.png", "2.png", "10.png"]
    click_header(window, TAGS_COLUMN)
    assert names(window.image_tree) == ["1.png", "2.png", "10.png"]  # a, b, untagged
    click_header(window, TAGS_COLUMN)
    assert names(window.image_tree) == ["10.png", "2.png", "1.png"]
    window.open_folders([folder])  # A new list starts in the same order
    wait_idle(qtbot, window)
    assert names(window.image_tree) == ["10.png", "2.png", "1.png"]
    assert window.saved_sort() == (TAGS_COLUMN, DESC)


def test_a_damaged_sort_setting_falls_back_to_name(qtbot, window, tmp_path):
    from ui_main import QSettings
    QSettings("Sortify", "Sortify").setValue("sort_column", "nonsense")
    window.open_folders([make_images(tmp_path / "f", {"2.png": [], "1.png": []})])
    wait_idle(qtbot, window)
    assert names(window.image_tree) == ["1.png", "2.png"]


def test_the_current_row_stays_in_view_after_sorting(qtbot, window, tmp_path):
    folder = make_images(tmp_path / "f", {f"{n}.png": [] for n in range(40)})
    window.resize(800, 300)
    window.open_folders([folder])
    wait_idle(qtbot, window)
    window.view.setCurrentIndex(window.image_tree.index(0, 0))  # 0.png, at the top
    click_header(window, 0)  # Reversed: 0.png goes to the bottom
    qtbot.wait(50)
    current = window.view.visualRect(window.view.currentIndex())
    assert window.view.viewport().rect().intersects(current)
