"""The error log (error_log.py): what testers of SortiFy.exe can send when something goes wrong.
Uses a temporary log file, never the real one."""
import sys
import threading

import pytest

import error_log
from version import VERSION


@pytest.fixture
def log_file(tmp_path, monkeypatch):
    """Sets the log up in a temporary file. The hooks it installs are put back afterwards."""
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    monkeypatch.setattr(error_log, "on_error", None)
    monkeypatch.setattr(error_log, "_last_told", None)
    path = tmp_path / "logs" / "sortify.log"
    error_log.setup(str(path))
    yield path
    error_log.close()


def raise_and_report(message):
    try:
        raise ValueError(message)
    except ValueError:
        sys.excepthook(*sys.exc_info())


def test_the_log_is_a_temporary_one():
    assert "sortify-tests-" in error_log.LOG_PATH


def test_each_session_starts_with_the_version(log_file):
    assert f"SortiFy {VERSION} started" in log_file.read_text(encoding="utf-8")


def test_the_helper_only_writes_on_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    path = tmp_path / "sortify.log"
    error_log.setup(str(path), announce=False)
    error_log.close()
    assert not path.exists() or path.read_text(encoding="utf-8") == ""


def test_unexpected_errors_are_written_with_their_details(log_file):
    raise_and_report("boom")
    text = log_file.read_text(encoding="utf-8")
    assert "Unexpected error" in text
    assert "ValueError: boom" in text
    assert "raise_and_report" in text  # Where it happened


def test_errors_in_background_threads_are_written(log_file):
    thread = threading.Thread(target=lambda: 1 / 0)
    thread.start()
    thread.join()
    assert "ZeroDivisionError" in log_file.read_text(encoding="utf-8")


def test_the_user_is_told_once_for_a_burst_of_errors(log_file, monkeypatch):
    told = []
    monkeypatch.setattr(error_log, "on_error", lambda: told.append(1))
    clock = [100.0]
    monkeypatch.setattr(error_log.time, "monotonic", lambda: clock[0])
    raise_and_report("first")
    raise_and_report("second")
    assert len(told) == 1
    clock[0] += error_log.REPEAT_SILENCE + 1
    raise_and_report("later")
    assert len(told) == 2
    assert "second" in log_file.read_text(encoding="utf-8")  # Every error is still written


def test_the_log_stays_small(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    monkeypatch.setattr(error_log, "MAX_BYTES", 2000)
    path = tmp_path / "sortify.log"
    error_log.setup(str(path))
    for n in range(200):
        error_log.log.info("line %d with some padding to fill the file up quickly", n)
    error_log.close()
    files = sorted(p.name for p in tmp_path.iterdir())
    assert files == ["sortify.log", "sortify.log.1", "sortify.log.2"]
    assert all((tmp_path / name).stat().st_size <= 2000 for name in files)


def test_an_unwritable_log_does_not_stop_the_app(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    blocker = tmp_path / "file"
    blocker.write_text("a file where the log's folder should be")
    error_log.setup(str(blocker / "sortify.log"))
    assert error_log.path is None
    raise_and_report("still fine")
    error_log.close()
