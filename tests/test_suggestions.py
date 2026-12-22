"""Suggesting tags already in use while typing, and warning about near-duplicates (tag_completer.py)."""
import os

import pytest
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication

import cache
from conftest import make_images
from dialog_window import DialogWindow
from tag_completer import TagLineEdit, near_duplicate, suggestions, tag_span
from test_search import scan

KNOWN = {"water": ("water", 12), "waterfall": ("waterfall", 3), "sea water": ("sea water", 5),
         "fire": ("fire", 20), "tag2": ("tag2", 8), "tag10": ("tag10", 8)}


def spellings(found):
    return [spelling for spelling, _ in found]


def test_from_the_start_of_any_word_most_used_first():
    assert spellings(suggestions("wa", KNOWN)) == ["water", "sea water", "waterfall"]
    assert spellings(suggestions("WAT", KNOWN)) == ["water", "sea water", "waterfall"]
    assert suggestions("ater", KNOWN) == []  # Not from the middle of a word


def test_ties_in_number_order():
    assert spellings(suggestions("tag", KNOWN)) == ["tag2", "tag10"]


def test_no_suggestions_for_nothing_or_the_exact_tag():
    assert suggestions("", KNOWN) == [] and suggestions("  ", KNOWN) == []
    assert spellings(suggestions("water", KNOWN)) == ["sea water", "waterfall"]


def test_tags_already_typed_are_not_suggested():
    assert spellings(suggestions("wa", KNOWN, exclude=["Water"])) == ["sea water", "waterfall"]


def test_counts_come_with_the_suggestions():
    assert suggestions("fi", KNOWN) == [("fire", 20)]


@pytest.mark.parametrize("typed, expected", [
    ("tag 2", ("tag2", 8)),
    ("Tag-2", ("tag2", 8)),
    ("TAG_2", ("tag2", 8)),
    ("Fire", ("fire", 20)),
    ("fire", None),        # Exactly an existing tag: nothing to warn about
    ("fireplace", None),   # A different tag, not a near-duplicate
    ("seawater", ("sea water", 5)),
    ("", None),
])
def test_near_duplicates(typed, expected):
    assert near_duplicate(typed, KNOWN) == expected


def test_tag_span_is_between_commas():
    assert tag_span("fire, wa", 8) == (5, 8)
    assert tag_span("fire, wa, grass", 7) == (5, 8)
    assert tag_span("fire", 2) == (0, 4)


def test_taking_a_suggestion_completes_the_current_tag(qtbot):
    box = TagLineEdit(KNOWN)
    qtbot.addWidget(box)
    box.setText("fire, wa")
    box.suggest()
    assert box.spellings == ["water", "sea water", "waterfall"]
    box.take(box.list.index(1, 0))
    assert box.text() == "fire, sea water, "
    assert box.cursorPosition() == len(box.text())


def test_taking_a_suggestion_in_the_middle_keeps_the_rest(qtbot):
    box = TagLineEdit(KNOWN)
    qtbot.addWidget(box)
    box.setText("fire, wa, grass")
    box.setCursorPosition(8)
    box.suggest()
    box.take(box.list.index(0, 0))
    assert box.text() == "fire, water, grass"


def test_near_duplicate_hint(qtbot):
    box = TagLineEdit(KNOWN)
    qtbot.addWidget(box)
    hints = []
    box.hint_changed.connect(hints.append)
    box.setText("fire, tag 2")
    assert hints == ["Ja existeix «tag2» (8 imatges): «tag 2» seria una etiqueta diferent"]
    box.setText("fire, tag2")
    assert hints[-1] == ""


def test_enter_with_nothing_chosen_still_saves(qtbot):
    """The list used to swallow Enter: the dialog didn't close."""
    dialog = DialogWindow("Etiqueta", "x", None, KNOWN)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.line_edit.setText("wat")
    dialog.line_edit.suggest()
    popup = dialog.line_edit.completer.popup()
    enter = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(popup, enter)
    assert dialog.result() == DialogWindow.DialogCode.Accepted
    assert dialog.get_user_input() == "wat"


def test_the_dialog_shows_the_near_duplicate_hint(qtbot):
    dialog = DialogWindow("Etiqueta", "x", None, KNOWN)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.line_edit.setText("Fire")
    assert dialog.hint_label.isVisible() and "«fire»" in dialog.hint_label.text()


def test_the_cache_knows_every_tag_with_counts(tmp_path):
    cache.prepare()
    # Names no other test uses: the test cache is shared by the whole run
    folder = make_images(tmp_path / "f", {"1.png": ["ember", "Lagoon"], "2.png": ["ember", "lagoon"],
                                          "3.png": ["lagoon"], "4.png": []})
    scan([folder])
    db = cache.open_cache()
    try:
        known = db.all_tags()
    finally:
        db.close()
    assert known["ember"] == ("ember", 2)
    assert known["lagoon"] == ("lagoon", 3)  # The spelling most images use


def test_the_window_suggests_tags_from_the_cache_and_the_list(qtbot, window, tmp_path):
    from conftest import wait_idle
    other = make_images(tmp_path / "other", {"1.png": ["holiday"]})
    window.open_folders([other])
    wait_idle(qtbot, window)
    here = make_images(tmp_path / "here", {"1.png": ["fire"]})
    window.open_folders([here])
    wait_idle(qtbot, window)
    known = window.known_tags()
    assert known["holiday"][0] == "holiday"  # From another folder, through the cache
    assert known["fire"][0] == "fire"
