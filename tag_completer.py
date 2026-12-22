# A text box for tags that suggests the ones already in use while typing, most used first,
# and warns about near-duplicates ("tag 2" when "tag2" exists). Used everywhere tags are typed:
# the inline editor, the add-tag dialog and the search dialog.
# Known tags come as {lowercase tag: (spelling, number of images)}, from cache.TagCache.all_tags().
import re

from PyQt6.QtCore import QEvent, QModelIndex, QStringListModel, Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication, QCompleter, QLineEdit

from image_tree_model import natural_key
from workers import TagSearch

MAX_SUGGESTIONS = 10


def suggestions(fragment, known, exclude=()):
    """Known tags that the fragment being typed could become: from the start of any word,
    ignoring case, most used first. exclude: tags already in the text box.
    Returns [(spelling, count)]."""
    fragment = fragment.strip().lower()
    if not fragment:
        return []
    search = TagSearch([fragment])
    skip = {tag.lower() for tag in exclude} | {fragment}
    found = [(spelling, count) for key, (spelling, count) in known.items()
             if key not in skip and search.same(fragment, key)]
    found.sort(key=lambda item: (-item[1], natural_key(item[0])))
    return found[:MAX_SUGGESTIONS]


def comparable(tag):
    """What near-duplicates have in common: no capitals, spaces, - or _ ("Tag-2" -> "tag2")."""
    return re.sub(r"[\s\-_]+", "", tag.casefold())


def near_duplicate(tag, known):
    """The known tag that tag looks like but isn't exactly ("tag 2" -> ("tag2", 8)), or None."""
    target = comparable(tag)
    if not target:
        return None
    best = None
    for spelling, count in known.values():
        if spelling != tag and comparable(spelling) == target and (best is None or count > best[1]):
            best = (spelling, count)
    return best


def tag_span(text, cursor):
    """Where the tag the cursor is in starts and ends: between the commas around it."""
    start = text.rfind(",", 0, cursor) + 1
    end = text.find(",", cursor)
    return start, len(text) if end == -1 else end


class TagLineEdit(QLineEdit):
    """A QLineEdit for comma-separated tags with suggestions. ↓/↑ choose one, Enter or Tab takes it
    (adding ", " for the next tag), Tab takes the first if none is chosen; Esc closes the list.
    Without a chosen suggestion, Enter does what it always does (save, search...).
    hint_changed gives the near-duplicate warning, or ""."""
    hint_changed = pyqtSignal(str)

    def __init__(self, known=None, parent=None):
        super().__init__(parent)
        self.known = known or {}
        self.list = QStringListModel(self)
        self.spellings = []  # The tag of each suggestion shown, in order
        self.completer = QCompleter(self.list, self)
        self.completer.setWidget(self)  # Not setCompleter: it would replace the whole text, not one tag
        self.completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)  # Filtered here
        self.completer.activated[QModelIndex].connect(self.take)
        self.just_took = False  # The key that took a suggestion also reaches the box: it must do nothing else
        self.hint = ""
        self.textEdited.connect(self.suggest)
        self.textChanged.connect(self.update_hint)
        # Filters run newest first: this one sees the keys before the completer's own
        self.completer.popup().installEventFilter(self)

    def set_known(self, known):
        self.known = known or {}
        self.update_hint()

    def current_tags(self):
        return [tag.strip() for tag in self.text().split(",") if tag.strip()]

    def suggest(self):
        text, cursor = self.text(), self.cursorPosition()
        start, end = tag_span(text, cursor)
        others = [t for t in self.current_tags() if t.lower() != text[start:end].strip().lower()]
        found = suggestions(text[start:cursor], self.known, others)
        if not found:
            self.completer.popup().hide()
            return
        self.spellings = [spelling for spelling, _ in found]
        self.list.setStringList([f"{spelling}  ({count})" for spelling, count in found])
        self.completer.complete()  # Shows the list under the box, nothing chosen yet
        self.completer.popup().setCurrentIndex(self.list.index(-1, 0))

    def take(self, index):
        """Replaces the tag being typed with the chosen one, and gets ready for the next tag."""
        spelling = self.spellings[index.row()]
        text, cursor = self.text(), self.cursorPosition()
        start, end = tag_span(text, cursor)
        before = text[:start] + (" " if start else "")
        after = text[end:]
        new = before + spelling + (", " if not after else "")
        self.setText(new + after)
        self.setCursorPosition(len(new))
        self.just_took = True

    def eventFilter(self, watched, event):
        """Enter with the list open but no suggestion chosen: close the list and let Enter do what it
        always does (save, search...). The completer would otherwise swallow it."""
        popup = self.completer.popup()
        if watched is popup and event.type() == QEvent.Type.KeyPress and not popup.currentIndex().isValid():
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                popup.hide()
                QApplication.sendEvent(self, event)
                return True
            if event.key() == Qt.Key.Key_Tab:  # Tab with nothing chosen takes the first suggestion
                popup.hide()
                self.take(self.list.index(0, 0))
                self.just_took = False  # This Tab is used up here: it never reaches the box
                return True
        return super().eventFilter(watched, event)

    def event(self, event):
        # The completer hands the key that took a suggestion on to the box afterwards:
        # without this, Enter would also save or close the dialog, and Tab would leave the box
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride) and self.just_took:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
                if event.type() == QEvent.Type.KeyPress:
                    self.just_took = False
                event.accept()
                return True
        return super().event(event)

    def update_hint(self):
        hint = ""
        for tag in self.current_tags():
            found = near_duplicate(tag, self.known)
            if found:
                images = "1 imatge" if found[1] == 1 else f"{found[1]} imatges"
                hint = f"Ja existeix «{found[0]}» ({images}): «{tag}» seria una etiqueta diferent"
                break
        if hint != self.hint:
            self.hint = hint
            self.hint_changed.emit(hint)
