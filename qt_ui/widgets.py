"""Small shared building blocks for the pixel-style Qt UI."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, QSize
from PySide6.QtWidgets import QAbstractScrollArea, QFrame, QLabel, QLayout, QLayoutItem, QSpacerItem, QVBoxLayout, QWidget, QWidgetItem


class ViewportHeight(QObject):
    """Keeps `widget` as tall as the visible part of `area` (minus `margin`), so a section that
    lives inside a scrolling page fits on screen once the page is scrolled to it.

    It also pins the page to its real content height at the current width. FlowLayout reports a
    worst-case minimum (every item on its own line), and QScrollArea sizes the page from that
    minimum, which spread the planner's rows apart and left large empty bands."""

    def __init__(self, area: QAbstractScrollArea, widget: QWidget, *, margin: int = 0, minimum: int = 0) -> None:
        super().__init__(area)
        self.area, self.widget, self.margin, self.minimum = area, widget, margin, minimum
        area.viewport().installEventFilter(self)
        area.widget().installEventFilter(self)
        self.apply()

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            self.apply()
        return False

    def apply(self) -> None:
        height = max(self.minimum, self.area.viewport().height() - self.margin)
        if self.widget.minimumHeight() != height or self.widget.maximumHeight() != height:
            self.widget.setFixedHeight(height)
        page = self.area.widget()
        layout = page.layout() if page is not None else None
        if layout is not None and layout.hasHeightForWidth():
            content = layout.heightForWidth(self.area.viewport().width())
            if content > 0 and page.minimumHeight() != content:
                page.setMinimumHeight(content)


class FlowLayout(QLayout):
    """Horizontal layout that wraps items onto new lines when they do not fit.

    ``addStretch()`` inserts a spacer marker: when the line it lands on has leftover
    width, the spacer absorbs it so everything after it stays right-aligned.  A spacer
    that would start a line is dropped instead.
    """

    def __init__(self, parent: QWidget | None = None, spacing: int = -1) -> None:
        super().__init__(parent)
        self._entries: list[list] = []  # [QLayoutItem, stretch, is_spacer_marker]
        if spacing >= 0:
            self.setSpacing(spacing)

    # ---- QLayout contract ----
    def addItem(self, item: QLayoutItem) -> None:
        self._entries.append([item, 0, False])

    def count(self) -> int:
        return len(self._entries)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._entries[index][0] if 0 <= index < len(self._entries) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._entries.pop(index)[0] if 0 <= index < len(self._entries) else None

    # ---- convenience API used by the planner bars ----
    def addWidget(self, widget: QWidget, stretch: int = 0, *_args, **_kwargs) -> None:
        self.addChildWidget(widget)
        self._entries.append([QWidgetItem(widget), stretch, False])

    def addStretch(self) -> None:
        self._entries.append([QSpacerItem(0, 0), 0, True])

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        margins = self.contentsMargins()
        width = height = 0
        count = 0
        for item, _stretch, marker in self._visible_entries():
            hint = item.sizeHint()
            width += hint.width()
            height = max(height, hint.height())
            count += 1
        width += self.spacing() * max(0, count - 1)
        return QSize(width + margins.left() + margins.right(), height + margins.top() + margins.bottom())

    def minimumSize(self) -> QSize:
        margins = self.contentsMargins()
        width = height = 0
        count = 0
        for item, _stretch, marker in self._visible_entries():
            hint = item.minimumSize()
            width = max(width, hint.width())
            height += hint.height()
            count += 1
        height += self.spacing() * max(0, count - 1)
        return QSize(width + margins.left() + margins.right(), height + margins.top() + margins.bottom())

    # ---- internals ----
    def _visible_entries(self):
        for item, stretch, marker in self._entries:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            yield item, stretch, marker

    def _base_width(self, item: QLayoutItem, stretch: int, marker: bool, avail: float) -> float:
        if marker:
            return 0.0
        if stretch > 0:
            width = item.minimumSize().width()
            if width <= 0:
                width = item.sizeHint().width()
        else:
            width = item.sizeHint().width()
        return max(0.0, min(float(width), avail))

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        margins = self.contentsMargins()
        avail = max(0.0, rect.width() - margins.left() - margins.right())
        spacing = self.spacing()

        lines: list[list[list]] = []  # each entry: [item, stretch, marker, base_width]
        current: list[list] = []
        used = 0.0
        for item, stretch, marker in self._visible_entries():
            base = self._base_width(item, stretch, marker, avail)
            if current and used + spacing + base > avail + 0.5:
                lines.append(current)
                current, used = [], 0.0
            if not current and marker:
                continue  # a spacer at the start of a line is dropped
            current.append([item, stretch, marker, base])
            used = used + spacing + base if used else base
        if current:
            lines.append(current)

        y = rect.y() + margins.top()
        for line in lines:
            line_width = sum(entry[3] for entry in line) + spacing * (len(line) - 1)
            leftover = max(0.0, avail - line_width)
            widths = {id(entry[0]): entry[3] for entry in line}
            markers = [entry for entry in line if entry[2]]
            if markers:
                widths[id(markers[0][0])] += leftover
            else:
                total_stretch = sum(entry[1] for entry in line if entry[1] > 0)
                if total_stretch > 0:
                    for entry in line:
                        if entry[1] > 0:
                            widths[id(entry[0])] += leftover * entry[1] / total_stretch

            heights = []
            for item, _stretch, _marker, _base in line:
                assigned = widths[id(item)]
                height = item.heightForWidth(int(assigned)) if item.hasHeightForWidth() else 0
                if height <= 0:
                    height = item.sizeHint().height()
                heights.append(max(0, height))
            line_height = max(heights)

            x = rect.x() + margins.left()
            for (item, _stretch, _marker, _base), height in zip(line, heights):
                assigned = widths[id(item)]
                if not test_only:
                    item.setGeometry(QRect(int(x), int(y + (line_height - height) / 2),
                                           int(assigned), int(height)))
                x += assigned + spacing
            y += line_height + spacing

        return max(0, int(y - spacing - rect.y() + margins.bottom()))


def window_frame(title: str, *contents: QWidget | QLayout, red: bool = False) -> QFrame:
    """A GBA text window: dark frame, white gap, blue (or red) ring, with a small header line."""
    from .tk_widgets import Frame

    frame = Frame(objectName="WindowRed" if red else "Window")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(10, 6, 10, 8)
    layout.setSpacing(6)
    if title:
        layout.addWidget(QLabel(f"■ {title}", objectName="Section"))
    for item in contents:
        if isinstance(item, QLayout):
            layout.addLayout(item)
        else:
            layout.addWidget(item, 1 if not isinstance(item, QLabel) else 0)
    return frame


def push_button(text: str, variant: str = "", parent: QWidget | None = None):
    from PySide6.QtWidgets import QPushButton

    button = QPushButton(text, parent)
    if variant:
        button.setProperty("variant", variant)
    return button
