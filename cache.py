# A cache of what was read from each image last time, kept in a SQLite database.
# The images stay the real record of the tags: the cache only saves re-reading files
# that haven't changed (same size and modification time). If it is lost or damaged
# it is rebuilt by reading the files again.
#
# SQLite connections can't be shared between threads: each thread opens its own TagCache.
import json
import os
import sqlite3

SCHEMA_VERSION = 2  # 2: version 1 could have locked images saved as "not an image"
DB_PATH = os.environ.get("SORTIFY_CACHE_DB") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Sortify", "cache.db")

SCHEMA = """
CREATE TABLE images (
    id       INTEGER PRIMARY KEY,
    folder   TEXT    NOT NULL,      -- normalised with folder_key()
    name     TEXT    NOT NULL,
    size     INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    fmt      TEXT,                  -- "PNG"/"JPEG", NULL if not a supported image
    tags     TEXT    NOT NULL,      -- JSON list, in the image's own order
    UNIQUE (folder, name)
);
-- One row per (image, tag), lowercase: finds every image with a tag without going through them all
CREATE TABLE image_tags (
    image_id INTEGER NOT NULL REFERENCES images(id) ON DELETE CASCADE,
    tag      TEXT    NOT NULL,
    PRIMARY KEY (image_id, tag)
) WITHOUT ROWID;
CREATE INDEX image_tags_by_tag ON image_tags (tag, image_id);
"""

_usable = True  # False if the cache couldn't be set up: the app then reads every file, as before


def folder_key(folder):
    """C:/Photos and c:\\photos are the same folder on Windows: store them the same way."""
    return os.path.normcase(os.path.abspath(folder))


def tag_key(tag):
    return tag.strip().lower()  # Same comparison as an exact workers.TagSearch


def prepare(path=DB_PATH):
    """Called once at startup, before any thread uses the cache. Creates the database,
    or deletes and recreates it if it is damaged or from another version of Sortify."""
    global _usable
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            _check_or_create(path)
        except sqlite3.DatabaseError:
            for suffix in ("", "-wal", "-shm"):
                if os.path.exists(path + suffix):
                    os.remove(path + suffix)
            _check_or_create(path)
        _usable = True
    except (OSError, sqlite3.Error):
        _usable = False
    return _usable


def _check_or_create(path):
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")  # One thread can read while another writes
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version == SCHEMA_VERSION:
            conn.execute("SELECT count(*) FROM images").fetchone()  # Fails if the file is damaged
            return
        conn.executescript("DROP TABLE IF EXISTS image_tags; DROP TABLE IF EXISTS images;")
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    finally:
        conn.close()


def open_cache(path=DB_PATH):
    """Opens a connection for the calling thread, or returns None if the cache can't be used."""
    if not _usable:
        return None
    try:
        return TagCache(path)
    except sqlite3.Error:
        return None


class TagCache:
    def __init__(self, path=DB_PATH):
        self.conn = sqlite3.connect(path, timeout=10)  # Waits up to 10 s if another thread is writing
        self.conn.execute("PRAGMA foreign_keys = ON")

    def close(self):
        self.conn.close()

    def folder_rows(self, folder):
        """What was saved for a folder: {name: (size, mtime_ns, fmt, tags)}."""
        rows = self.conn.execute(
            "SELECT name, size, mtime_ns, fmt, tags FROM images WHERE folder = ?", (folder_key(folder),))
        return {name: (size, mtime_ns, fmt, json.loads(tags)) for name, size, mtime_ns, fmt, tags in rows}

    def save(self, folder, items):
        """Saves what was read from some files of a folder: [(name, size, mtime_ns, fmt, tags)].
        fmt is None for files that aren't supported images (so they aren't reopened every time)."""
        key = folder_key(folder)
        with self.conn:  # One transaction for the whole batch
            for name, size, mtime_ns, fmt, tags in items:
                image_id = self.conn.execute(
                    "INSERT INTO images (folder, name, size, mtime_ns, fmt, tags) VALUES (?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT (folder, name) DO UPDATE SET"
                    " size = excluded.size, mtime_ns = excluded.mtime_ns, fmt = excluded.fmt, tags = excluded.tags"
                    " RETURNING id",
                    (key, name, size, mtime_ns, fmt, json.dumps(tags))).fetchone()[0]
                self._set_tag_rows(image_id, tags)

    def update_tags(self, path, tags, size, mtime_ns):
        """Records a tag change Sortify just wrote to an image."""
        folder, name = os.path.split(path)
        with self.conn:
            row = self.conn.execute(
                "UPDATE images SET size = ?, mtime_ns = ?, tags = ? WHERE folder = ? AND name = ? RETURNING id",
                (size, mtime_ns, json.dumps(tags), folder_key(folder), name)).fetchone()
            if row:
                self._set_tag_rows(row[0], tags)

    def remove(self, folder, names):
        """Forgets files that are no longer in the folder."""
        key = folder_key(folder)
        with self.conn:
            self.conn.executemany("DELETE FROM images WHERE folder = ? AND name = ?",
                                  [(key, name) for name in names])

    def find(self, tag, folder=None):
        """Images that have tag (ignoring case), in one folder or in every folder seen.
        Returns [(folder, name)]. Not used by the UI yet: it is the base for searching
        several tags or folders without reading any file."""
        query = ("SELECT images.folder, images.name FROM image_tags"
                 " JOIN images ON images.id = image_tags.image_id WHERE image_tags.tag = ?")
        params = [tag_key(tag)]
        if folder is not None:
            query += " AND images.folder = ?"
            params.append(folder_key(folder))
        return self.conn.execute(query + " ORDER BY images.folder, images.name", params).fetchall()

    def all_tags(self):
        """Every tag of every image seen, for suggestions: {lowercase tag: (spelling, images)}.
        The spelling is the one most images use ("fire" if 10 have fire and 1 has Fire)."""
        spellings = {}
        for (tags,) in self.conn.execute("SELECT tags FROM images WHERE tags != '[]'"):
            for tag in json.loads(tags):
                counts = spellings.setdefault(tag_key(tag), {})
                counts[tag] = counts.get(tag, 0) + 1
        return {key: (max(counts, key=counts.get), sum(counts.values())) for key, counts in spellings.items()}

    def _set_tag_rows(self, image_id, tags):
        self.conn.execute("DELETE FROM image_tags WHERE image_id = ?", (image_id,))
        self.conn.executemany("INSERT OR IGNORE INTO image_tags (image_id, tag) VALUES (?, ?)",
                              [(image_id, tag_key(tag)) for tag in tags])
