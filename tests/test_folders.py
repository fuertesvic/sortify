"""Copying images into one folder per tag (FolderJob in workers.py)."""
import os

import pytest

from conftest import make_images
from metadata_manager import read_tags
from workers import UNTAGGED_FOLDER, FolderJob, copy_target, folder_name


def contents(folder):
    """{folder name: [file names]} under folder."""
    return {name: sorted(os.listdir(os.path.join(folder, name))) for name in sorted(os.listdir(folder))}


def copy(folder, tags, untagged=False, names=None):
    names = names or sorted(n for n in os.listdir(folder) if n.endswith((".png", ".jpg")))
    images = [(os.path.join(folder, n), read_tags(os.path.join(folder, n))) for n in names]
    job = FolderJob(images, tags, os.path.join(folder, "Per etiquetes"), untagged)
    job.run()
    return job


@pytest.mark.parametrize("tag, name", [
    ("fire", "fire"),
    ("a/b", "a_b"),
    ('x:y*z?"', "x_y_z__"),
    ("CON", "_CON"),
    ("lpt1.old", "_lpt1.old"),
    ("etc.", "etc"),
    ("..", "_"),           # Never a way out of the destination
    ("  ", "_"),
    ("vacances d'estiu", "vacances d'estiu"),
])
def test_folder_names_windows_accepts(tag, name):
    assert folder_name(tag) == name


def test_one_folder_per_tag_and_copies_in_each(folder):
    job = copy(folder, ["fire", "water", "grass", "holiday"])
    assert contents(job.destination) == {
        "fire": ["1.png", "2.png", "photo.jpg"],
        "grass": ["3.png"],
        "holiday": ["photo.jpg"],
        "water": ["2.png"],
    }
    assert job.copied == 6 and job.failed == [] and job.folders == {"fire", "water", "grass", "holiday"}


def test_originals_are_untouched_and_copies_keep_their_tags(folder):
    before = {n: os.stat(os.path.join(folder, n)).st_mtime_ns for n in os.listdir(folder)}
    job = copy(folder, ["water"])
    copied = os.path.join(job.destination, "water", "2.png")
    assert read_tags(copied) == ["fire", "water"]
    assert os.stat(copied).st_mtime_ns == before["2.png"]  # Keeps the original's date
    assert {n: os.stat(os.path.join(folder, n)).st_mtime_ns
            for n in os.listdir(folder) if n != "Per etiquetes"} == before


def test_only_the_chosen_tags(folder):
    assert contents(copy(folder, ["grass"]).destination) == {"grass": ["3.png"]}


def test_untagged_images_only_when_asked(folder):
    assert UNTAGGED_FOLDER not in contents(copy(folder, ["grass"]).destination)
    assert contents(copy(folder, ["grass"], untagged=True).destination)[UNTAGGED_FOLDER] == ["4.png"]


def test_tags_differing_in_case_share_a_folder(tmp_path):
    folder = make_images(tmp_path, {"1.png": ["Fire"], "2.png": ["fire"], "3.png": ["Fire", "fire"]})
    job = copy(folder, ["Fire", "fire"])
    assert contents(job.destination) == {"Fire": ["1.png", "2.png", "3.png"]}
    assert job.copied == 3


def test_copying_again_does_not_duplicate(folder):
    copy(folder, ["fire"])
    again = copy(folder, ["fire"])
    assert again.copied == 0 and again.already_there == 3
    assert contents(again.destination) == {"fire": ["1.png", "2.png", "photo.jpg"]}


def test_a_different_file_with_the_same_name_is_never_overwritten(tmp_path):
    a = make_images(tmp_path / "a", {"1.png": ["fire"]})
    b = make_images(tmp_path / "b", {"1.png": ["fire", "other"]})  # Same name, different contents
    destination = str(tmp_path / "out")
    for folder in (a, b):
        FolderJob([(os.path.join(folder, "1.png"), read_tags(os.path.join(folder, "1.png")))],
                  ["fire"], destination).run()
    assert sorted(os.listdir(os.path.join(destination, "fire"))) == ["1 (2).png", "1.png"]
    assert read_tags(os.path.join(destination, "fire", "1 (2).png")) == ["fire", "other"]


def test_copy_target_finds_a_free_name(tmp_path):
    source = tmp_path / "source.png"
    source.write_bytes(b"new")
    for name in ("1.png", "1 (2).png"):
        (tmp_path / name).write_bytes(b"something else")
    assert copy_target(str(tmp_path), "1.png", str(source)) == (str(tmp_path / "1 (3).png"), False)


def test_a_cancelled_copy_stops(folder):
    names = sorted(n for n in os.listdir(folder) if n.endswith((".png", ".jpg")))
    job = FolderJob([(os.path.join(folder, n), read_tags(os.path.join(folder, n))) for n in names],
                    ["fire"], os.path.join(folder, "Per etiquetes"))
    job.cancel()
    job.run()
    assert job.copied == 0 and not os.path.exists(job.destination)


def test_failures_are_reported_and_the_rest_continue(folder, tmp_path):
    images = [(os.path.join(folder, "gone.png"), ["fire"]), (os.path.join(folder, "1.png"), ["fire"])]
    job = FolderJob(images, ["fire"], str(tmp_path / "out"))
    job.run()
    assert job.copied == 1 and len(job.failed) == 1 and job.failed[0].startswith("gone.png")


def test_dialog_choices_survive_closing(qtbot):
    """The untagged choice was once lost because it was read after the dialog had closed."""
    from PyQt6.QtCore import Qt
    from dialog_window import TagFoldersDialog
    dialog = TagFoldersDialog(["water", "Fire", "tag10", "tag2"], True, "C:/out", lambda start: "")
    qtbot.addWidget(dialog)
    assert [dialog.list.item(r).text() for r in range(dialog.list.count())] == ["Fire", "tag2", "tag10", "water"]
    dialog.list.item(0).setCheckState(Qt.CheckState.Unchecked)
    dialog.untagged.setChecked(True)
    dialog.show()
    dialog.accept()
    assert dialog.chosen_tags() == ["tag2", "tag10", "water"]
    assert dialog.include_untagged()


def test_dialog_copy_button_needs_something_to_copy(qtbot):
    from PyQt6.QtCore import Qt
    from dialog_window import TagFoldersDialog
    dialog = TagFoldersDialog(["fire"], False, "C:/out", lambda start: "")
    qtbot.addWidget(dialog)
    dialog.list.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert not dialog.copy_button.isEnabled()
    assert not dialog.include_untagged()  # No untagged images: the option doesn't apply
