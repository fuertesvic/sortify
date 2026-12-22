"""Tag colours (tag_chips.py) and opening images (external_viewer.py)."""
import os
import sys

import external_viewer
from tag_chips import tag_colour


def test_a_tag_always_gets_the_same_colour():
    assert tag_colour("fire", dark=True) == tag_colour("fire", dark=True)
    assert tag_colour("Fire", dark=True) == tag_colour("fire", dark=True)  # Case doesn't matter
    assert tag_colour("fire", dark=True) != tag_colour("water", dark=True)


def test_tag_colours_suit_the_theme():
    assert tag_colour("fire", dark=True).lightness() < 128   # Under white text
    assert tag_colour("fire", dark=False).lightness() > 128  # Under black text


def test_viewer_helper_from_source(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    command = external_viewer.helper_command("C:/a.png")
    assert command[0] == sys.executable
    assert command[1].endswith("external_viewer.py") and command[2] == "C:/a.png"


def test_viewer_helper_in_the_exe(monkeypatch):
    """In SortiFy.exe there is no python nor .py file: the exe runs itself with a flag (see main.py)."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert external_viewer.helper_command("C:/a.png") == [sys.executable, external_viewer.HELPER_FLAG, "C:/a.png"]


def test_opens_are_ignored_for_a_moment(opened, monkeypatch):
    """Many viewer windows at once can crash the OS: opens within the cooldown are ignored."""
    clock = [1000.0]
    monkeypatch.setattr(external_viewer.time, "monotonic", lambda: clock[0])
    assert external_viewer.open_image("C:/a.png")
    assert external_viewer.open_image("C:/b.png")  # Ignored, but not an error
    assert opened == [os.path.abspath("C:/a.png")]
    clock[0] += external_viewer.OPEN_COOLDOWN + 0.1
    external_viewer.open_image("C:/b.png")
    assert opened == [os.path.abspath("C:/a.png"), os.path.abspath("C:/b.png")]
