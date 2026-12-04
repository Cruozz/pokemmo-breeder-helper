"""tk.Canvas on QGraphicsView: the subset used by the live preview, the route mind map and the text steps.

Items keep Tk-style integer ids and tags (including the implicit "current" tag for the item under the
pointer), and mouse/keyboard events are dispatched to Tk-style bindings such as ``<Shift-B1-Motion>``.
"""
from __future__ import annotations

import itertools
from functools import lru_cache
from types import SimpleNamespace
from typing import Any, Callable, Iterable

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractScrollArea, QFrame, QGraphicsEllipseItem, QGraphicsItem, QGraphicsPathItem, QGraphicsPixmapItem,
                               QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsTextItem, QGraphicsView)

TEXT_ITEMS = (QGraphicsTextItem, QGraphicsSimpleTextItem)
WHEEL_PIXELS = 60  # scroll distance of one 120-unit wheel notch

KEY_NAMES = {
    Qt.Key.Key_Return: "<Return>", Qt.Key.Key_Enter: "<Return>", Qt.Key.Key_Space: "<space>",
    Qt.Key.Key_Home: "<Home>", Qt.Key.Key_End: "<End>", Qt.Key.Key_Escape: "<Escape>",
    Qt.Key.Key_Up: "<Up>", Qt.Key.Key_Down: "<Down>", Qt.Key.Key_Left: "<Left>", Qt.Key.Key_Right: "<Right>",
}
ANCHOR_SHIFT = {  # fraction of (width, height) to subtract from the anchor point
    "nw": (0, 0), "n": (0.5, 0), "ne": (1, 0), "w": (0, 0.5), "center": (0.5, 0.5), "e": (1, 0.5),
    "sw": (0, 1), "s": (0.5, 1), "se": (1, 1),
}


def _color(value: str | None) -> QColor | None:
    return QColor(value) if value else None


def qt_font(font: Any) -> QFont:
    """Tk font spec -> QFont: (family, size[, 'bold']) where size>0 is points and size<0 is pixels."""
    if isinstance(font, QFont):
        return font
    return QFont(_cached_font(tuple(font) if isinstance(font, list) else font))


@lru_cache(maxsize=256)
def _cached_font(font: Any) -> QFont:
    family, size, styles = "", 10, ()
    if isinstance(font, (tuple, list)):
        family = str(font[0]) if font else ""
        size = int(font[1]) if len(font) > 1 else 10
        styles = tuple(str(part) for part in font[2:])
    elif isinstance(font, str) and font:
        family = font
    qfont = QFont(family) if family else QFont()
    if size < 0:
        qfont.setPixelSize(-size)
    else:
        qfont.setPointSizeF(float(size))
    qfont.setBold(any("bold" in part for part in styles))
    qfont.setStyleStrategy(QFont.StyleStrategy.NoAntialias)
    return qfont


def _event(**values) -> SimpleNamespace:
    values.setdefault("delta", 0)
    values.setdefault("state", 0)
    values.setdefault("keysym", "")
    values.setdefault("char", "")
    return SimpleNamespace(**values)


class Canvas(QGraphicsView):
    def __init__(self, master=None, background: str = "#1C2430", width: int = 1, height: int = 1, **_kwargs) -> None:
        self._scene = QGraphicsScene()
        super().__init__(self._scene)
        self.setBackgroundBrush(QColor(background))
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # The background brush always covers the exposed area, so Qt can skip the parents.
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setOptimizationFlag(QGraphicsView.OptimizationFlag.DontSavePainterState, True)
        self._items: dict[int, QGraphicsItem] = {}
        self._tags: dict[int, tuple[str, ...]] = {}
        self._ids = itertools.count(1)
        self._handlers: dict[str, list[Callable]] = {}
        self._pointer = QPointF(-1e9, -1e9)
        self._scan_origin: tuple[int, int, int, int] | None = None
        self._yscroll: Callable | None = None
        self._xscroll: Callable | None = None
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._notify_scroll())
        self.verticalScrollBar().rangeChanged.connect(lambda *_: self._notify_scroll())
        self.horizontalScrollBar().valueChanged.connect(lambda _v: self._notify_scroll())

    # ---- geometry helpers used by the shared Tk code ----
    def pack(self, *_a, **_k) -> None:
        self.show()

    grid = place = pack

    def pack_forget(self) -> None:
        self.hide()

    grid_remove = grid_forget = pack_forget

    def winfo_width(self) -> int:
        return self.viewport().width()

    def winfo_height(self) -> int:
        return self.viewport().height()

    def winfo_exists(self) -> bool:
        return True

    def winfo_ismapped(self) -> bool:
        return self.isVisible()

    def focus_set(self) -> None:
        self.setFocus()

    focus = focus_set

    def update_idletasks(self) -> None:
        return None

    # ---- bindings and event dispatch ----
    def bind(self, sequence: str, callback: Callable | None = None, add: str | None = None) -> None:
        if callback is None:
            return
        if not add:
            self._handlers[sequence] = []
        self._handlers.setdefault(sequence, []).append(callback)

    def _fire(self, sequences: Iterable[str], event) -> bool:
        for sequence in sequences:
            handlers = self._handlers.get(sequence)
            if handlers:
                return any(callback(event) == "break" for callback in list(handlers)) or True
        return False

    def _mouse_event(self, qt_event) -> SimpleNamespace:
        pos = qt_event.position()
        self._pointer = self.mapToScene(int(pos.x()), int(pos.y()))
        global_pos = qt_event.globalPosition()
        shift = bool(qt_event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        control = bool(qt_event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        return _event(x=int(pos.x()), y=int(pos.y()), x_root=int(global_pos.x()), y_root=int(global_pos.y()),
                      widget=self, state=(1 if shift else 0) | (4 if control else 0))

    @staticmethod
    def _button(qt_event) -> int:
        return {Qt.MouseButton.LeftButton: 1, Qt.MouseButton.MiddleButton: 2, Qt.MouseButton.RightButton: 3}.get(qt_event.button(), 0)

    def mousePressEvent(self, qt_event) -> None:
        event = self._mouse_event(qt_event)
        button = self._button(qt_event)
        prefix = "Shift-" if event.state & 1 else ""
        self.setFocus()
        if button and not self._fire((f"<{prefix}ButtonPress-{button}>", f"<{prefix}Button-{button}>", f"<ButtonPress-{button}>", f"<Button-{button}>"), event):
            super().mousePressEvent(qt_event)

    def mouseMoveEvent(self, qt_event) -> None:
        event = self._mouse_event(qt_event)
        buttons = qt_event.buttons()
        prefix = "Shift-" if event.state & 1 else ""
        if buttons & Qt.MouseButton.LeftButton:
            self._fire((f"<{prefix}B1-Motion>", "<B1-Motion>"), event)
        elif buttons & Qt.MouseButton.MiddleButton:
            self._fire(("<B2-Motion>",), event)
        else:
            self._fire(("<Motion>",), event)

    def mouseReleaseEvent(self, qt_event) -> None:
        event = self._mouse_event(qt_event)
        button = self._button(qt_event)
        prefix = "Shift-" if event.state & 1 else ""
        if button:
            self._fire((f"<{prefix}ButtonRelease-{button}>", f"<ButtonRelease-{button}>"), event)

    def mouseDoubleClickEvent(self, qt_event) -> None:
        event = self._mouse_event(qt_event)
        button = self._button(qt_event)
        if button:
            self._fire((f"<Double-Button-{button}>",), event)

    def wheelEvent(self, qt_event) -> None:
        pos = qt_event.position()
        self._pointer = self.mapToScene(int(pos.x()), int(pos.y()))
        modifiers = qt_event.modifiers()
        event = _event(delta=qt_event.angleDelta().y() or qt_event.angleDelta().x(), x=int(pos.x()), y=int(pos.y()), widget=self)
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            sequences = ("<Control-MouseWheel>",)
        elif modifiers & Qt.KeyboardModifier.ShiftModifier:
            sequences = ("<Shift-MouseWheel>",)
        else:
            sequences = ("<MouseWheel>",)
        if not self._fire(sequences, event):
            super().wheelEvent(qt_event)

    def keyPressEvent(self, qt_event) -> None:
        name = KEY_NAMES.get(qt_event.key())
        text = qt_event.text()
        sequences = [name] if name else []
        if text and text.isprintable() and not name:
            sequences.append(f"<{text}>")
        event = _event(keysym=(name or text).strip("<>"), char=text, widget=self)
        if not (sequences and self._fire(sequences, event)):
            super().keyPressEvent(qt_event)

    def resizeEvent(self, qt_event) -> None:
        super().resizeEvent(qt_event)
        self._fire(("<Configure>",), _event(width=self.viewport().width(), height=self.viewport().height(), widget=self))

    def leaveEvent(self, qt_event) -> None:
        super().leaveEvent(qt_event)
        self._fire(("<Leave>",), _event(widget=self))

    # ---- items ----
    def _add(self, item: QGraphicsItem, tags) -> int:
        item_id = next(self._ids)
        self._items[item_id] = item
        self._tags[item_id] = (tags,) if isinstance(tags, str) else tuple(tags or ())
        item.setData(0, item_id)
        item.setZValue(item_id * 1e-6)
        return item_id

    @staticmethod
    def _pen(color: str | None, width: float, dash=None) -> QPen:
        if not color:
            return QPen(Qt.PenStyle.NoPen)
        pen = QPen(QColor(color))
        pen.setWidthF(max(0.0, float(width)))
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        if dash:
            pen.setDashPattern([max(1.0, float(part) / max(1.0, float(width))) for part in dash])
        return pen

    def create_rectangle(self, x1, y1, x2, y2, outline: str = "#000000", width: float = 1, fill: str = "", dash=None, tags=(), **_kwargs) -> int:
        item = QGraphicsRectItem(QRectF(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)))
        item.setPen(self._pen(outline, width, dash))
        item.setBrush(QBrush(QColor(fill)) if fill else QBrush(Qt.BrushStyle.NoBrush))
        self._scene.addItem(item)
        return self._add(item, tags)

    def create_round_rectangle(self, x1, y1, x2, y2, radius, outline: str = "#000000", width: float = 1, fill: str = "", dash=None, tags=(), **_kwargs) -> int:
        path = QPainterPath()
        path.addRoundedRect(QRectF(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)), float(radius), float(radius))
        item = QGraphicsPathItem(path)
        item.setPen(self._pen(outline, width, dash))
        item.setBrush(QBrush(QColor(fill)) if fill else QBrush(Qt.BrushStyle.NoBrush))
        self._scene.addItem(item)
        return self._add(item, tags)

    def create_oval(self, x1, y1, x2, y2, outline: str = "#000000", width: float = 1, fill: str = "", dash=None, tags=(), **_kwargs) -> int:
        item = QGraphicsEllipseItem(QRectF(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)))
        item.setPen(self._pen(outline, width, dash))
        item.setBrush(QBrush(QColor(fill)) if fill else QBrush(Qt.BrushStyle.NoBrush))
        self._scene.addItem(item)
        return self._add(item, tags)

    def create_line(self, *coords, fill: str = "#000000", width: float = 1, dash=None, tags=(), **_kwargs) -> int:
        points = list(coords[0]) if len(coords) == 1 and isinstance(coords[0], (list, tuple)) else list(coords)
        path = QPainterPath(QPointF(float(points[0]), float(points[1])))
        for index in range(2, len(points) - 1, 2):
            path.lineTo(float(points[index]), float(points[index + 1]))
        item = QGraphicsPathItem(path)
        pen = self._pen(fill, width, dash)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        item.setPen(pen)
        self._scene.addItem(item)
        return self._add(item, tags)

    def create_text(self, x, y, text: str = "", anchor: str = "center", width: float = 0, fill: str = "#000000", font=None, justify: str = "left", tags=(), margin: float = 0.0, **_kwargs) -> int:
        if width:
            item = QGraphicsTextItem()
            item.document().setDocumentMargin(float(margin))
            item.setFont(qt_font(font))
            item.setDefaultTextColor(QColor(fill or "#000000"))
            item.setTextWidth(float(width))
            item.setPlainText(str(text))
            item._margin = float(margin)
        else:
            # Unwrapped labels skip QTextDocument, several times cheaper to build and paint. It does
            # not clip its own ink, so synthetic-bold pixels need no document margin.
            item = QGraphicsSimpleTextItem(str(text))
            item.setFont(qt_font(font))
            item.setBrush(QColor(fill or "#000000"))
            item._margin = 0.0
        item._anchor = (float(x), float(y), anchor)
        self._place_text(item)
        self._scene.addItem(item)
        return self._add(item, tags)

    @staticmethod
    def _place_text(item) -> None:
        x, y, anchor = item._anchor
        rect = item.boundingRect()
        margin = item._margin
        if margin:
            # Anchor against the document rect inside the margin so the ink
            # lands exactly where a margin-free item would put it.
            rect = rect.adjusted(margin, margin, -margin, -margin)
        shift_x, shift_y = ANCHOR_SHIFT.get(anchor, (0.5, 0.5))
        item.setPos(x - (rect.left() + rect.width() * shift_x), y - (rect.top() + rect.height() * shift_y))

    def create_image(self, x, y, image=None, anchor: str = "center", tags=(), **_kwargs) -> int:
        pixmap = getattr(image, "pixmap", None) or QPixmap()
        item = QGraphicsPixmapItem(pixmap)
        item._anchor = (float(x), float(y), anchor)
        self._place_image(item)
        self._scene.addItem(item)
        return self._add(item, tags)

    @staticmethod
    def _place_image(item: QGraphicsPixmapItem) -> None:
        x, y, anchor = item._anchor
        shift_x, shift_y = ANCHOR_SHIFT.get(anchor, (0.5, 0.5))
        item.setPos(x - item.pixmap().width() * shift_x, y - item.pixmap().height() * shift_y)

    def create_window(self, *_args, **_kwargs) -> int:
        return 0

    def _resolve(self, spec) -> list[int]:
        if spec is None:
            return []
        if isinstance(spec, int) or (isinstance(spec, str) and spec.isdigit()):
            return [int(spec)] if int(spec) in self._items else []
        if spec == "all":
            return list(self._items)
        if spec == "current":
            return list(self.find_withtag("current"))
        return [item_id for item_id, tags in self._tags.items() if spec in tags]

    def find_withtag(self, spec) -> tuple[int, ...]:
        if spec == "current":
            for item in self._scene.items(self._pointer):
                item_id = item.data(0)
                if item_id in self._items:
                    return (item_id,)
            return ()
        return tuple(self._resolve(spec))

    def find_overlapping(self, x1, y1, x2, y2) -> tuple[int, ...]:
        area = QRectF(min(x1, x2), min(y1, y2), max(1.0, abs(x2 - x1)), max(1.0, abs(y2 - y1)))
        found = [item.data(0) for item in self._scene.items(area) if item.data(0) in self._items]
        return tuple(sorted(found))

    def gettags(self, spec) -> tuple[str, ...]:
        ids = self._resolve(spec)
        return self._tags.get(ids[0], ()) if ids else ()

    def bbox(self, *specs):
        rect = QRectF()
        for spec in specs or ("all",):
            for item_id in self._resolve(spec):
                rect = rect.united(self._items[item_id].sceneBoundingRect())
        if rect.isNull():
            return None
        return (int(rect.left()), int(rect.top()), int(rect.right() + 0.999), int(rect.bottom() + 0.999))

    def coords(self, spec, *values):
        ids = self._resolve(spec)
        if not ids:
            return []
        item = self._items[ids[0]]
        if len(values) == 1 and isinstance(values[0], (list, tuple)):
            values = tuple(values[0])
        if values:
            if isinstance(item, QGraphicsRectItem) and len(values) == 4:
                x1, y1, x2, y2 = (float(v) for v in values)
                item.setRect(QRectF(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)))
            elif isinstance(item, (QGraphicsPixmapItem, *TEXT_ITEMS)) and len(values) >= 2:
                item._anchor = (float(values[0]), float(values[1]), item._anchor[2])
                self._place_image(item) if isinstance(item, QGraphicsPixmapItem) else self._place_text(item)
        if isinstance(item, QGraphicsRectItem):
            rect = item.rect()
            return [rect.left(), rect.top(), rect.right(), rect.bottom()]
        anchor = getattr(item, "_anchor", (item.pos().x(), item.pos().y(), "nw"))
        return [anchor[0], anchor[1]]

    def itemconfigure(self, spec, **options) -> None:
        for item_id in self._resolve(spec):
            item = self._items[item_id]
            if isinstance(item, QGraphicsPixmapItem) and options.get("image") is not None:
                item.setPixmap(options["image"].pixmap)
                self._place_image(item)
            if isinstance(item, QGraphicsRectItem):
                pen = item.pen()
                if "outline" in options:
                    pen = self._pen(options["outline"], options.get("width", pen.widthF()))
                elif "width" in options:
                    pen.setWidthF(float(options["width"]))
                item.setPen(pen)
                if "fill" in options:
                    item.setBrush(QBrush(QColor(options["fill"])) if options["fill"] else QBrush(Qt.BrushStyle.NoBrush))
            if isinstance(item, QGraphicsPathItem) and ("fill" in options or "width" in options):
                pen = item.pen()
                if "fill" in options:
                    pen.setColor(QColor(options["fill"]))
                if "width" in options:
                    pen.setWidthF(float(options["width"]))
                item.setPen(pen)
            if isinstance(item, QGraphicsSimpleTextItem):
                if "fill" in options:
                    item.setBrush(QColor(options["fill"]))
                if "text" in options:
                    item.setText(str(options["text"]))
                    self._place_text(item)
            elif isinstance(item, QGraphicsTextItem):
                if "fill" in options:
                    item.setDefaultTextColor(QColor(options["fill"]))
                if "text" in options:
                    item.setPlainText(str(options["text"]))
                    self._place_text(item)
            if "state" in options:
                item.setVisible(options["state"] != "hidden")

    itemconfig = itemconfigure

    def set_tooltip(self, spec, text: str) -> None:
        for item_id in self._resolve(spec):
            self._items[item_id].setToolTip(text)

    def tag_lower(self, spec, *_args) -> None:
        for item_id in self._resolve(spec):
            self._items[item_id].setZValue(-1)

    def tag_raise(self, spec, *_args) -> None:
        for item_id in self._resolve(spec):
            self._items[item_id].setZValue(1e6)

    def delete(self, *specs) -> None:
        for spec in specs:
            if spec == "all":
                self._scene.clear()
                self._items.clear()
                self._tags.clear()
                return
            for item_id in self._resolve(spec):
                self._scene.removeItem(self._items.pop(item_id))
                self._tags.pop(item_id, None)

    # ---- scrolling ----
    def configure(self, scrollregion=None, cursor=None, yscrollcommand=None, xscrollcommand=None, background=None, **_kwargs) -> None:
        if scrollregion is not None:
            x1, y1, x2, y2 = (float(value) for value in scrollregion)
            self._scene.setSceneRect(QRectF(x1, y1, x2 - x1, y2 - y1))
        if cursor is not None:
            self.viewport().setCursor(Qt.CursorShape.SizeAllCursor if cursor == "fleur" else Qt.CursorShape.ArrowCursor)
        if yscrollcommand is not None:
            self._yscroll = yscrollcommand
        if xscrollcommand is not None:
            self._xscroll = xscrollcommand
        if background:
            self.setBackgroundBrush(QColor(background))

    config = configure

    def cget(self, key: str):
        if key == "scrollregion":
            rect = self._scene.sceneRect()
            return f"{rect.left():g} {rect.top():g} {rect.right():g} {rect.bottom():g}"
        if key == "width":
            return self.viewport().width()
        if key == "height":
            return self.viewport().height()
        return ""

    def _notify_scroll(self) -> None:
        if callable(self._yscroll):
            first, last = self.yview()
            self._yscroll(str(first), str(last))

    @staticmethod
    def _fraction(bar) -> tuple[float, float]:
        total = bar.maximum() - bar.minimum() + bar.pageStep()
        if total <= 0:
            return (0.0, 1.0)
        first = (bar.value() - bar.minimum()) / total
        return (first, min(1.0, first + bar.pageStep() / total))

    def _view(self, bar, args):
        if not args:
            return self._fraction(bar)
        if args[0] == "moveto":
            self._moveto(bar, float(args[1]))
        elif args[0] == "scroll":
            self._scroll(bar, int(args[1]), args[2] if len(args) > 2 else "units")
        return None

    def xview(self, *args):
        return self._view(self.horizontalScrollBar(), args)

    def yview(self, *args):
        return self._view(self.verticalScrollBar(), args)

    @staticmethod
    def _moveto(bar, fraction: float) -> None:
        bar.setValue(int(bar.minimum() + (bar.maximum() - bar.minimum() + bar.pageStep()) * float(fraction)))

    @staticmethod
    def _scroll(bar, amount: int, what: str) -> None:
        bar.setValue(bar.value() + int(amount) * (bar.pageStep() if what == "pages" else max(16, bar.singleStep())))

    def xview_moveto(self, fraction: float) -> None:
        self._moveto(self.horizontalScrollBar(), fraction)

    def yview_moveto(self, fraction: float) -> None:
        self._moveto(self.verticalScrollBar(), fraction)

    def xview_scroll(self, amount: int, what: str = "units") -> None:
        self._scroll(self.horizontalScrollBar(), amount, what)

    def yview_scroll(self, amount: int, what: str = "units") -> None:
        self._scroll(self.verticalScrollBar(), amount, what)

    def canvasx(self, x: float, *_args) -> float:
        return self.mapToScene(int(x), 0).x()

    def canvasy(self, y: float, *_args) -> float:
        return self.mapToScene(0, int(y)).y()

    def scan_mark(self, x: int, y: int) -> None:
        self._scan_origin = (int(x), int(y), self.horizontalScrollBar().value(), self.verticalScrollBar().value())

    def scan_dragto(self, x: int, y: int, gain: int = 10) -> None:
        if self._scan_origin is None:
            return
        start_x, start_y, h_value, v_value = self._scan_origin
        self.horizontalScrollBar().setValue(h_value - (int(x) - start_x) * gain)
        self.verticalScrollBar().setValue(v_value - (int(y) - start_y) * gain)

    def wheel_scroll(self, delta: int, horizontal: bool = False) -> None:
        """One wheel step. Inside a scrolling page, first bring this view fully on screen,
        then scroll the view itself, and hand the step back to the page at either end."""
        if not delta:
            return
        step = -round(delta * WHEEL_PIXELS / 120) or (-1 if delta > 0 else 1)
        if not horizontal and self._scroll_page(step, reveal_only=True):
            return
        bar = self.horizontalScrollBar() if horizontal else self.verticalScrollBar()
        before = bar.value()
        bar.setValue(before + step)
        if bar.value() == before and not horizontal:
            self._scroll_page(step)

    def _page_area(self) -> QAbstractScrollArea | None:
        widget = self.parentWidget()
        while widget is not None and not isinstance(widget, QAbstractScrollArea):
            widget = widget.parentWidget()
        return widget

    def _scroll_page(self, step: int, reveal_only: bool = False) -> bool:
        area = self._page_area()
        if area is None:
            return False
        if reveal_only:
            top = self.mapTo(area.viewport(), QPoint(0, 0)).y()
            hidden = top + self.height() - area.viewport().height() if step > 0 else top
            if (step > 0) != (hidden > 0) or not hidden:
                return False
            step = min(step, hidden) if step > 0 else max(step, hidden)
        bar = area.verticalScrollBar()
        before = bar.value()
        bar.setValue(before + step)
        return bar.value() != before
