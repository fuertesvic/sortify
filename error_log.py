# Writes what goes wrong to a log file, so testers of SortiFy.exe (which has no console)
# can send it: %LOCALAPPDATA%\Sortify\sortify.log, next to the tag cache.
# Unexpected errors (anywhere: the window, background jobs, the image viewer helper) are
# written with their details, and on_error is called so the window can tell the user,
# instead of the app closing without a word.
# This module doesn't use Qt: on_error may be called from any thread.
import logging
import logging.handlers
import os
import platform
import sys
import threading
import time

from version import VERSION

LOG_PATH = os.environ.get("SORTIFY_LOG") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Sortify", "sortify.log")
MAX_BYTES = 1_000_000   # Then it starts a new file...
BACKUPS = 2             # ...keeping the 2 previous ones (sortify.log.1, .2)
REPEAT_SILENCE = 5.0    # Seconds after telling the user about an error during which others are only logged

log = logging.getLogger("sortify")
path = LOG_PATH         # The file actually used (None if it couldn't be opened)
on_error = None         # Called with no arguments, from any thread, after an unexpected error is logged
_last_told = None       # time.monotonic() when on_error was last called


def setup(log_path=LOG_PATH, announce=True):
    """Called first thing in main.py. announce=False for the image viewer helper,
    which runs on every image opened: it only writes if something goes wrong."""
    global path
    close()
    log.setLevel(logging.INFO)
    log.propagate = False
    if sys.stderr is not None:  # Run from source: errors also in the terminal (the exe has no console)
        terminal = logging.StreamHandler()
        terminal.setLevel(logging.WARNING)
        log.addHandler(terminal)
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            log_path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(process)d] %(message)s"))
        log.addHandler(handler)
        path = log_path
    except OSError:
        path = None  # Can't write there: SortiFy works anyway, without a log
    if announce:
        log.info("SortiFy %s started (Windows %s, Python %s%s)", VERSION, platform.version(),
                 platform.python_version(), ", exe" if getattr(sys, "frozen", False) else "")
    sys.excepthook = unexpected
    threading.excepthook = lambda args: unexpected(args.exc_type, args.exc_value, args.exc_traceback)


def close():
    for handler in log.handlers[:]:
        handler.close()
        log.removeHandler(handler)


def unexpected(exc_type, exc_value, exc_traceback):
    """For any error nothing else caught. PyQt6 would otherwise close the whole app."""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    log.error("Unexpected error", exc_info=(exc_type, exc_value, exc_traceback))
    tell_user()


def tell_user():
    """Calls on_error, but not again for REPEAT_SILENCE seconds: one failure can cause many errors."""
    global _last_told
    now = time.monotonic()
    if on_error is None or (_last_told is not None and now - _last_told < REPEAT_SILENCE):
        return
    _last_told = now
    on_error()
