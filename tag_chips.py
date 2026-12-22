"""Draws the tags column as coloured chips, [fire] [water] [+2], instead of "fire, water, ...".
Only the drawing changes: the column's text, its inline editor and the search stay as they were."""
import zlib

from PyQt6.QtCore import QPersistentModelIndex, QRectF, Qt
from PyQt6.QtGui import QColor, QFontMetrics, QPainter
from PyQt6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from tag_completer import TagLineEdit

CHIP_PADDING = 7  # Space between a chip's text and its sides
CHIP_GAP = 4      # Space between two chips
CELL_MARGIN = 4   # Space between the chips and the cell's edges


def tag_colour(tag, dark):
    """The tag's colour: always the same for the same tag, in every session.
    zlib.crc32 rather than hash(), which Python changes on every run."""
    hue = zlib.crc32(tag.lower().encode("utf-8")) % 360
    # Deep colours under white text on a dark theme, pale ones under black text on a light one
    return QColor.fromHsl(hue, 110, 80 if dark else 205)


class TagChipDelegate(QStyledItemDelegate):
    """For the tags column only (setItemDelegateForColumn). Its editor is the default one."""

    def __init__(self, parent=None, known_tags=None, on_hint=None):
        super().__init__(parent)
        self.known_tags = known_tags  # Called when an editor opens: the tags to suggest
        self.on_hint = on_hint        # Called with the editor's near-duplicate warning ("" for none)
        self.editing = None  # The cell whose inline editor is open: drawn without chips

    def createEditor(self, parent, option, index):
        self.editing = QPersistentModelIndex(index)
        editor = TagLineEdit(self.known_tags() if self.known_tags else {}, parent)  # Suggests tags in use
        editor.setFrame(False)
        if self.on_hint:
            editor.hint_changed.connect(self.on_hint)
        return editor

    def destroyEditor(self, editor, index):
        self.editing = None
        if self.on_hint:
            self.on_hint("")
        super().destroyEditor(editor, index)

    def paint(self, painter, option, index):
        # The cell's background first (selection, alternating rows, focus), without the text
        background = QStyleOptionViewItem(option)
        self.initStyleOption(background, index)
        background.text = ""
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, background, painter, option.widget)

        tags = index.model().tags(index.row())
        if not tags or index == self.editing:
            return  # The editor is see-through: the chips would show under its text
        metrics = QFontMetrics(option.font)
        area = option.rect.adjusted(CELL_MARGIN, CELL_MARGIN, -CELL_MARGIN, -CELL_MARGIN)
        height = min(area.height(), metrics.height() + 4)
        top = area.top() + (area.height() - height) / 2

        def width(text):
            return metrics.horizontalAdvance(text) + 2 * CHIP_PADDING

        # As many chips as fit, keeping room for a "+N" chip for the rest
        widths = [width(tag) for tag in tags]
        shown = len(tags)
        while shown:
            needed = sum(widths[:shown]) + CHIP_GAP * (shown - 1)
            if shown < len(tags):
                needed += CHIP_GAP + width(f"+{len(tags) - shown}")
            if needed <= area.width():
                break
            shown -= 1

        dark = option.palette.base().color().lightness() < 128
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipRect(option.rect)  # A very narrow column cuts the "+N" chip off
        painter.setFont(option.font)
        x = area.left()
        for tag, chip_width in zip(tags[:shown], widths):
            self.draw_chip(painter, QRectF(x, top, chip_width, height), tag, tag_colour(tag, dark), dark)
            x += chip_width + CHIP_GAP
        if shown < len(tags):
            more = f"+{len(tags) - shown}"
            grey = QColor(90, 90, 90) if dark else QColor(215, 215, 215)
            self.draw_chip(painter, QRectF(x, top, width(more), height), more, grey, dark)
        painter.restore()

    @staticmethod
    def draw_chip(painter, rect, text, colour, dark):
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawRoundedRect(rect, 5, 5)
        painter.setPen(QColor("white") if dark else QColor("black"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
