"""Qt widgets exposing the small Tk widget API that the shared App logic calls.

Layout code is written natively in Qt; these adapters only keep calls such as ``configure(text=...)``,
``pack_forget()``, ``insert(...)`` or ``selection()`` working on the corresponding Qt widgets.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable

import itertools
from types import SimpleNamespace

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPen, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QCheckBox, QComboBox, QFrame, QGraphicsScene, QGraphicsView, QLabel, QLineEdit, QListWidget, QPlainTextEdit, QProgressBar, QPushButton, QTabWidget, QTreeWidget, QTreeWidgetItem, QWidget

from .compat import Var

_MISSING = object()

STYLE_VARIANTS = {"Primary.TButton": "primary", "Teal.TButton": "blue", "Danger.TButton": "danger"}
LABEL_STYLES = {
    "StatusInfo.TLabel": "info", "Status.TLabel": "info", "InfoBanner.TLabel": "info", "Mode.TLabel": "info",
    "StatusSuccess.TLabel": "success", "Success.TLabel": "success",
    "StatusWarning.TLabel": "warning", "Warning.TLabel": "warning",
    "StatusDanger.TLabel": "danger", "Danger.TLabel": "danger",
    "Muted.TLabel": "muted", "Meta.TLabel": "muted", "Field.TLabel": "field", "Section.TLabel": "field",
}


class TkGeometry:
    """pack/grid visibility calls map to show/hide; the Qt layout already owns placement."""

    def pack(self, *_args, **_kwargs) -> None:
        self.show()

    def grid(self, *_args, **_kwargs) -> None:
        self.show()

    def pack_forget(self) -> None:
        self.hide()

    def grid_remove(self) -> None:
        self.hide()

    grid_forget = grid_remove

    def grid_configure(self, **_kwargs) -> None:
        return None

    def winfo_manager(self) -> str:
        return "pack" if self.isVisible() or not self.isHidden() else ""

    def winfo_ismapped(self) -> bool:
        return self.isVisible()

    def winfo_width(self) -> int:
        return self.width()

    def winfo_height(self) -> int:
        return self.height()

    def winfo_reqheight(self) -> int:
        return self.sizeHint().height()

    def winfo_reqwidth(self) -> int:
        return self.sizeHint().width()

    def winfo_exists(self) -> bool:
        return True

    def winfo_viewable(self) -> bool:
        return self.isVisible()

    def winfo_toplevel(self):
        return self.window()

    def __str__(self) -> str:
        return f"{type(self).__name__}#{id(self)}"

    def focus(self) -> None:
        self.setFocus()

    focus_set = focus

    def columnconfigure(self, *_args, **_kwargs) -> None:
        return None

    rowconfigure = columnconfigure

    def bind(self, *_args, **_kwargs) -> None:
        return None

    def cget(self, key: str):
        return None

    def __setitem__(self, key: str, value) -> None:
        self.configure(**{key: value})

    def __getitem__(self, key: str):
        return self.cget(key)


class Frame(TkGeometry, QFrame):
    """Container that also answers the Tk geometry calls (pack_forget, grid_remove, winfo_*)."""

    def configure(self, **_kwargs) -> None:
        return None

    config = configure


def _bind_text(widget: QWidget, setter: Callable[[str], None], variable: Var | None) -> None:
    if variable is not None:
        setter(str(variable.get()))
        variable.changed.connect(lambda value: setter(str(value)))


class Label(TkGeometry, QLabel):
    def __init__(self, text: str = "", textvariable: Var | None = None, style: str = "", wrap: bool = False, parent=None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(wrap)
        self._textvariable = textvariable
        _bind_text(self, self.setText, textvariable)
        self.configure(style=style)

    def configure(self, **kwargs: Any) -> None:
        image = kwargs.get("image", _MISSING)
        if image is not _MISSING and image not in ("", None) and hasattr(image, "pixmap"):
            self.setPixmap(image.pixmap)
        else:
            if image is not _MISSING:
                self.setPixmap(QPixmap())
            if "text" in kwargs:
                self.setText(str(kwargs["text"]))
        if "style" in kwargs:
            self.setProperty("tone", LABEL_STYLES.get(kwargs["style"] or "", ""))
            self.style().unpolish(self)
            self.style().polish(self)
        if "wraplength" in kwargs:
            self.setWordWrap(True)

    config = configure

    def cget(self, key: str) -> Any:
        return self.text() if key == "text" else None


class Button(TkGeometry, QPushButton):
    def __init__(self, text: str = "", command: Callable | None = None, style: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self._command = command
        self.clicked.connect(lambda: self._command() if self._command else None)
        self.configure(style=style)

    def configure(self, **kwargs: Any) -> None:
        if "text" in kwargs:
            self.setText(str(kwargs["text"]))
        if "image" in kwargs:
            image = kwargs["image"]
            if image not in ("", None) and hasattr(image, "pixmap"):
                self.setIcon(QIcon(image.pixmap))
                self.setIconSize(QSize(image.pixmap.width(), image.pixmap.height()))
            else:
                self.setIcon(QIcon())
        if "state" in kwargs:
            self.setEnabled(str(kwargs["state"]) != "disabled")
        if "command" in kwargs:
            self._command = kwargs["command"]
        if "style" in kwargs:
            self.setProperty("variant", STYLE_VARIANTS.get(kwargs["style"] or "", ""))
            self.style().unpolish(self)
            self.style().polish(self)

    config = configure

    def instate(self, states) -> bool:
        for state in states or ():
            if state == "disabled" and self.isEnabled():
                return False
            if state == "!disabled" and not self.isEnabled():
                return False
        return True

    def cget(self, key: str) -> Any:
        if key == "text":
            return self.text()
        if key == "state":
            return "normal" if self.isEnabled() else "disabled"
        return None

    def invoke(self) -> None:
        if self.isEnabled():
            self.click()


class Entry(TkGeometry, QLineEdit):
    def __init__(self, textvariable: Var | None = None, parent=None) -> None:
        super().__init__(parent)
        self._variable = textvariable
        self._handlers: dict[str, list[Callable]] = {}
        self.returnPressed.connect(lambda: self._emit("<Return>"))
        if textvariable is not None:
            self.setText(str(textvariable.get()))
            textvariable.changed.connect(self._from_variable)
            self.textEdited.connect(textvariable.set)

    def bind(self, sequence: str, callback: Callable, add: str | None = None) -> None:
        if not add:
            self._handlers[sequence] = []
        self._handlers.setdefault(sequence, []).append(callback)

    def _emit(self, sequence: str) -> None:
        for callback in list(self._handlers.get(sequence, ())):
            callback(None)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._emit("<FocusOut>")

    def _from_variable(self, value) -> None:
        if self.text() != str(value):
            self.setText(str(value))

    def configure(self, **kwargs: Any) -> None:
        if "state" in kwargs:
            state = str(kwargs["state"])
            self.setEnabled(state != "disabled")
            self.setReadOnly(state == "readonly")

    config = configure

    def get(self) -> str:
        return self.text()

    def delete(self, _first, _last=None) -> None:
        self.clear()

    def insert(self, _index, text: str) -> None:
        self.insert_text(text)

    def insert_text(self, text: str) -> None:
        self.setText(self.text() + text)


class Combobox(TkGeometry, QComboBox):
    def __init__(self, textvariable: Var | None = None, values: Iterable[str] = (), editable: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setEditable(editable)
        self._variable = textvariable
        self.addItems([str(value) for value in values])
        if textvariable is not None:
            self.setCurrentText(str(textvariable.get()))
            textvariable.changed.connect(lambda value: self.currentText() != str(value) and self.setCurrentText(str(value)))
            self.currentTextChanged.connect(lambda text: textvariable.get() != text and textvariable.set(text))

    def configure(self, **kwargs: Any) -> None:
        if "values" in kwargs:
            current = self.currentText()
            self.blockSignals(True)
            self.clear()
            self.addItems([str(value) for value in kwargs["values"]])
            self.setCurrentText(current)
            self.blockSignals(False)
        if "state" in kwargs:
            self.setEnabled(str(kwargs["state"]) != "disabled")

    config = configure

    def current(self, index: int | None = None) -> int:
        if index is not None:
            self.setCurrentIndex(index)
        return self.currentIndex()

    def bind(self, sequence: str, callback: Callable, add: str | None = None) -> None:
        if sequence == "<<ComboboxSelected>>":
            self.activated.connect(lambda _index: callback(None))

    def get(self) -> str:
        return self.currentText()

    def set(self, value: str) -> None:
        self.setCurrentText(str(value))

    def cget(self, key: str):
        if key == "values":
            return tuple(self.itemText(index) for index in range(self.count()))
        if key == "state":
            return "normal" if self.isEnabled() else "disabled"
        return None


class Treeview(TkGeometry, QTreeWidget):
    """ttk.Treeview (headings mode) on a QTreeWidget, keyed by the same item ids."""

    def __init__(self, columns: Iterable[str], selectmode: str = "browse", parent=None) -> None:
        super().__init__(parent)
        self._columns = list(columns)
        self._items: dict[str, QTreeWidgetItem] = {}
        self._ids = itertools.count(1)
        self._tags: dict[str, tuple[QColor | None, QColor | None]] = {}
        self._alignments: dict[int, Qt.AlignmentFlag] = {}
        self._heading_commands: dict[int, Callable] = {}
        self._handlers: dict[str, list[Callable]] = {}
        self.setColumnCount(len(self._columns))
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setAlternatingRowColors(True)
        self.header().setSectionsClickable(True)
        self.header().sectionClicked.connect(self._on_header_clicked)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if selectmode == "extended" else QAbstractItemView.SelectionMode.SingleSelection)
        self.itemSelectionChanged.connect(lambda: self._emit("<<TreeviewSelect>>"))
        self.itemDoubleClicked.connect(lambda *_: self._emit("<Double-Button-1>"))

    def _on_header_clicked(self, section: int) -> None:
        command = self._heading_commands.get(section)
        if callable(command):
            command()

    def keyPressEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_A:
            if "<Control-a>" in self._handlers:
                self._emit("<Control-a>")
                return
        super().keyPressEvent(event)

    def bind(self, sequence: str, callback: Callable, add: str | None = None) -> None:
        self._handlers.setdefault(sequence, []).append(callback)

    def _emit(self, sequence: str) -> None:
        for callback in self._handlers.get(sequence, []):
            callback(None)

    def heading(self, column: str, text: str | None = None, command: Callable | None = None, **_kwargs) -> None:
        index = self._columns.index(column)
        if text is not None:
            self.headerItem().setText(index, text)
        if command is not None:
            self._heading_commands[index] = command

    def column(self, column: str, width: int | None = None, anchor: str | None = None, **_kwargs) -> None:
        index = self._columns.index(column)
        if width:
            self.setColumnWidth(index, width)
        if anchor:
            align = {
                "w": Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                "e": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                "center": Qt.AlignmentFlag.AlignCenter,
            }.get(anchor)
            if align is not None:
                self._alignments[index] = align

    def tag_configure(self, tag: str, background: str | None = None, foreground: str | None = None, **_kwargs) -> None:
        self._tags[tag] = (QColor(background) if background else None, QColor(foreground) if foreground else None)

    def insert(self, _parent: str, _index, iid: str | None = None, values: Iterable[Any] = (), tags: Iterable[str] = (), **_kwargs) -> str:
        iid = str(iid if iid is not None else f"I{next(self._ids):04X}")
        item = QTreeWidgetItem([str(value) for value in values])
        item.setData(0, Qt.ItemDataRole.UserRole, iid)
        for column in range(len(self._columns)):
            item.setTextAlignment(column, self._alignments.get(column, Qt.AlignmentFlag.AlignCenter))
        for tag in tags or ():
            background, foreground = self._tags.get(tag, (None, None))
            for column in range(len(self._columns)):
                if background is not None:
                    item.setBackground(column, background)
                if foreground is not None:
                    item.setForeground(column, foreground)
        self.addTopLevelItem(item)
        self._items[iid] = item
        return iid

    def delete(self, *iids: str) -> None:
        self.blockSignals(True)
        try:
            if len(iids) == self.topLevelItemCount() and len(iids) == len(self._items):
                self.clear()
                self._items.clear()
                return
            for iid in iids:
                item = self._items.pop(str(iid), None)
                if item is not None:
                    self.takeTopLevelItem(self.indexOfTopLevelItem(item))
        finally:
            self.blockSignals(False)

    def get_children(self, _item: str = "") -> tuple[str, ...]:
        return tuple(self.topLevelItem(index).data(0, Qt.ItemDataRole.UserRole) for index in range(self.topLevelItemCount()))

    def selection(self) -> tuple[str, ...]:
        return tuple(item.data(0, Qt.ItemDataRole.UserRole) for item in self.selectedItems())

    def selection_set(self, items) -> None:
        ids = [items] if isinstance(items, str) else list(items)
        self.blockSignals(True)
        self.clearSelection()
        for iid in ids:
            item = self._items.get(str(iid))
            if item is not None:
                item.setSelected(True)
        self.blockSignals(False)
        self._emit("<<TreeviewSelect>>")

    def selection_clear(self) -> None:
        self.clearSelection()

    def see(self, iid: str) -> None:
        item = self._items.get(str(iid))
        if item is not None:
            self.scrollToItem(item)

    def focus(self, iid: str | None = None):
        if iid is None:
            current = self.currentItem()
            return current.data(0, Qt.ItemDataRole.UserRole) if current else ""
        item = self._items.get(str(iid))
        if item is not None:
            self.setCurrentItem(item)
        return iid

    def identify_row(self, y: int) -> str:
        item = self.itemAt(5, y)
        return item.data(0, Qt.ItemDataRole.UserRole) if item else ""

    def item(self, iid: str, option: str | None = None, **kwargs):
        item = self._items.get(str(iid))
        if item is None:
            return {}
        if "values" in kwargs:
            for column, value in enumerate(kwargs["values"]):
                item.setText(column, str(value))
            return None
        values = tuple(item.text(column) for column in range(len(self._columns)))
        return values if option == "values" else {"values": values}

    def exists(self, iid: str) -> bool:
        return str(iid) in self._items

    def configure(self, **_kwargs) -> None:
        return None

    config = configure

    def yview(self) -> tuple[float, float]:
        bar = self.verticalScrollBar()
        total = bar.maximum() - bar.minimum() + bar.pageStep()
        if total <= 0:
            return (0.0, 1.0)
        first = (bar.value() - bar.minimum()) / total
        return (first, min(1.0, first + bar.pageStep() / total))

    def yview_moveto(self, fraction: float) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(int(bar.maximum() * fraction))

    def xview_moveto(self, fraction: float) -> None:
        bar = self.horizontalScrollBar()
        bar.setValue(int(bar.maximum() * fraction))


class Spinbox(TkGeometry, QLineEdit):
    """ttk.Spinbox bound to a text variable; arrow keys and the wheel step within from_/to."""

    def __init__(self, textvariable: Var | None = None, from_: float = 0.0, to: float = 100.0, increment: float = 1.0, parent=None) -> None:
        super().__init__(parent)
        self._variable, self._low, self._high, self._step = textvariable, from_, to, increment
        if textvariable is not None:
            self.setText(str(textvariable.get()))
            textvariable.changed.connect(lambda value: self.text() != str(value) and self.setText(str(value)))
            self.textEdited.connect(textvariable.set)

    def _bump(self, direction: int) -> None:
        try:
            value = float(self.text() or 0) + direction * self._step
        except ValueError:
            return
        value = min(self._high, max(self._low, value))
        text = f"{value:g}"
        self.setText(text)
        if self._variable is not None:
            self._variable.set(text)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._bump(1 if event.key() == Qt.Key.Key_Up else -1)
            return
        super().keyPressEvent(event)

    def wheelEvent(self, event) -> None:
        self._bump(1 if event.angleDelta().y() > 0 else -1)

    def configure(self, **kwargs: Any) -> None:
        if "state" in kwargs:
            self.setEnabled(str(kwargs["state"]) != "disabled")

    config = configure

    def get(self) -> str:
        return self.text()


class PhotoImage:
    """PIL.ImageTk.PhotoImage replacement that keeps a QPixmap (no Tk root required)."""

    def __init__(self, image=None, **_kwargs) -> None:
        rgba = image.convert("RGBA")
        data = rgba.tobytes("raw", "RGBA")
        self.pixmap = QPixmap.fromImage(QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy())

    def width(self) -> int:
        return self.pixmap.width()

    def height(self) -> int:
        return self.pixmap.height()


def _event(**values) -> SimpleNamespace:
    values.setdefault("delta", 0)
    values.setdefault("state", 0)
    return SimpleNamespace(**values)


class Canvas(TkGeometry, QGraphicsView):
    """tk.Canvas subset used by the live preview: one image item, ROI rectangles, scrolling and mouse bindings."""

    def __init__(self, background: str = "#1C2430", parent=None) -> None:
        self._scene = QGraphicsScene()
        super().__init__(self._scene, parent)
        self.setBackgroundBrush(QColor(background))
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._items: dict[int, object] = {}
        self._ids = itertools.count(1)
        self._handlers: dict[str, list] = {}

    def bind(self, sequence: str, callback, add: str | None = None) -> None:
        self._handlers.setdefault(sequence, []).append(callback)

    def _emit(self, sequence: str, event) -> bool:
        broke = False
        for callback in self._handlers.get(sequence, []):
            broke = callback(event) == "break" or broke
        return broke

    def _mouse(self, qt_event) -> SimpleNamespace:
        pos = qt_event.position()
        global_pos = qt_event.globalPosition()
        return _event(x=int(pos.x()), y=int(pos.y()), x_root=int(global_pos.x()), y_root=int(global_pos.y()), widget=self)

    def mousePressEvent(self, qt_event) -> None:
        if qt_event.button() == Qt.MouseButton.LeftButton:
            self._emit("<ButtonPress-1>", self._mouse(qt_event))
        super().mousePressEvent(qt_event)

    def mouseMoveEvent(self, qt_event) -> None:
        if qt_event.buttons() & Qt.MouseButton.LeftButton:
            self._emit("<B1-Motion>", self._mouse(qt_event))
        super().mouseMoveEvent(qt_event)

    def mouseReleaseEvent(self, qt_event) -> None:
        if qt_event.button() == Qt.MouseButton.LeftButton:
            self._emit("<ButtonRelease-1>", self._mouse(qt_event))
        super().mouseReleaseEvent(qt_event)

    def mouseDoubleClickEvent(self, qt_event) -> None:
        if qt_event.button() == Qt.MouseButton.LeftButton:
            self._emit("<Double-Button-1>", self._mouse(qt_event))

    def wheelEvent(self, qt_event) -> None:
        if not self._emit("<MouseWheel>", _event(delta=qt_event.angleDelta().y(), widget=self)):
            super().wheelEvent(qt_event)

    def resizeEvent(self, qt_event) -> None:
        super().resizeEvent(qt_event)
        self._emit("<Configure>", _event(width=self.viewport().width(), height=self.viewport().height(), widget=self))

    def _add(self, item) -> int:
        item_id = next(self._ids)
        self._items[item_id] = item
        return item_id

    def create_image(self, x: float, y: float, image: PhotoImage | None = None, anchor: str = "nw", **_kwargs) -> int:
        item = self._scene.addPixmap(image.pixmap if image is not None else QPixmap())
        item.setPos(float(x), float(y))
        return self._add(item)

    def create_rectangle(self, x1, y1, x2, y2, outline: str = "#000000", width: float = 1, fill: str = "", **_kwargs) -> int:
        pen = QPen(QColor(outline))
        pen.setWidthF(float(width))
        item = self._scene.addRect(QRectF(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)), pen)
        if fill:
            item.setBrush(QColor(fill))
        item.setZValue(1)
        return self._add(item)

    def coords(self, item_id: int, *values):
        item = self._items.get(item_id)
        if item is None:
            return []
        if len(values) == 1 and isinstance(values[0], (list, tuple)):
            values = tuple(values[0])
        if len(values) == 2:
            item.setPos(float(values[0]), float(values[1]))
        elif len(values) == 4:
            x1, y1, x2, y2 = (float(value) for value in values)
            item.setRect(QRectF(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)))
        if hasattr(item, "rect"):
            rect = item.rect()
            return [rect.left(), rect.top(), rect.right(), rect.bottom()]
        return [item.pos().x(), item.pos().y()]

    def itemconfigure(self, item_id: int, image: PhotoImage | None = None, **_kwargs) -> None:
        item = self._items.get(item_id)
        if item is not None and image is not None:
            item.setPixmap(image.pixmap)

    def tag_lower(self, item_id: int, *_args) -> None:
        item = self._items.get(item_id)
        if item is not None:
            item.setZValue(-1)

    def delete(self, *item_ids) -> None:
        for item_id in item_ids:
            if item_id == "all":
                self._scene.clear()
                self._items.clear()
                return
            item = self._items.pop(item_id, None)
            if item is not None:
                self._scene.removeItem(item)

    def canvasx(self, x: float, *_args) -> float:
        return self.mapToScene(int(x), 0).x()

    def canvasy(self, y: float, *_args) -> float:
        return self.mapToScene(0, int(y)).y()

    def configure(self, scrollregion=None, cursor=None, **_kwargs) -> None:
        if scrollregion is not None:
            x1, y1, x2, y2 = (float(value) for value in scrollregion)
            self._scene.setSceneRect(QRectF(x1, y1, x2 - x1, y2 - y1))

    config = configure

    def _fraction(self, bar) -> tuple[float, float]:
        total = bar.maximum() - bar.minimum() + bar.pageStep()
        if total <= 0:
            return (0.0, 1.0)
        first = (bar.value() - bar.minimum()) / total
        return (first, first + bar.pageStep() / total)

    def xview(self, *_args):
        return self._fraction(self.horizontalScrollBar())

    def yview(self, *_args):
        return self._fraction(self.verticalScrollBar())

    def xview_moveto(self, fraction: float) -> None:
        bar = self.horizontalScrollBar()
        bar.setValue(int(bar.minimum() + (bar.maximum() - bar.minimum() + bar.pageStep()) * float(fraction)))

    def yview_moveto(self, fraction: float) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(int(bar.minimum() + (bar.maximum() - bar.minimum() + bar.pageStep()) * float(fraction)))

    def yview_scroll(self, amount: int, what: str = "units") -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() + int(amount) * (bar.pageStep() if what == "pages" else bar.singleStep()))

    def winfo_width(self) -> int:
        return self.viewport().width()

    def winfo_height(self) -> int:
        return self.viewport().height()


class Checkbutton(TkGeometry, QCheckBox):
    def __init__(self, text: str = "", variable: Var | None = None, command=None, parent=None) -> None:
        super().__init__(text, parent)
        self._variable, self._command = variable, command
        if variable is not None:
            self.setChecked(bool(variable.get()))
            variable.changed.connect(lambda value: self.isChecked() != bool(value) and self.setChecked(bool(value)))
        self.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool) -> None:
        if self._variable is not None and bool(self._variable.get()) != checked:
            self._variable.set(checked)
        if self._command is not None:
            self._command()

    def configure(self, **kwargs: Any) -> None:
        if "state" in kwargs:
            self.setEnabled(str(kwargs["state"]) != "disabled")
        if "text" in kwargs:
            self.setText(str(kwargs["text"]))

    config = configure


class Text(TkGeometry, QPlainTextEdit):
    """tk.Text subset: whole-buffer insert/delete/get with Tk index strings."""

    def __init__(self, height: int = 4, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(18 * height + 12)

    def insert(self, index, text: str, *_tags) -> None:
        cursor = self.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(str(text))
        self.setTextCursor(cursor)

    def delete(self, first, last=None) -> None:
        self.clear()

    def get(self, first="1.0", last="end") -> str:
        return self.toPlainText() + ("\n" if str(last).startswith("end") else "")

    def see(self, _index) -> None:
        self.ensureCursorVisible()

    def yview_moveto(self, fraction: float) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(int(bar.minimum() + (bar.maximum() - bar.minimum()) * float(fraction)))

    def configure(self, **kwargs: Any) -> None:
        if "state" in kwargs:
            self.setReadOnly(str(kwargs["state"]) == "disabled")

    config = configure


class Listbox(TkGeometry, QListWidget):
    """tk.Listbox subset: insert/delete/get/size/curselection/selection_set/see with Tk-style bindings."""

    def __init__(self, height: int = 5, parent=None) -> None:
        super().__init__(parent)
        self.setMaximumHeight(24 * height + 8)
        self._handlers: dict[str, list[Callable]] = {}
        self.itemDoubleClicked.connect(lambda *_: self._emit("<Double-Button-1>"))
        self.itemActivated.connect(lambda *_: self._emit("<Return>"))
        self.itemSelectionChanged.connect(lambda: self._emit("<<ListboxSelect>>"))

    def bind(self, sequence: str, callback: Callable, add: str | None = None) -> None:
        self._handlers.setdefault(sequence, []).append(callback)

    def _emit(self, sequence: str) -> None:
        for callback in self._handlers.get(sequence, []):
            callback(None)

    def insert(self, index, *values) -> None:
        for value in values:
            if str(index) == "end":
                self.addItem(str(value))
            else:
                self.insertItem(int(index), str(value))

    def delete(self, first, last=None) -> None:
        if str(first) == "0" and (last is None or str(last) == "end"):
            self.clear()
            return
        last_index = self.count() - 1 if str(last) == "end" else int(last if last is not None else first)
        for row in range(last_index, int(first) - 1, -1):
            self.takeItem(row)

    def get(self, first, last=None):
        if last is None:
            item = self.item(int(first))
            return item.text() if item else ""
        last_index = self.count() - 1 if str(last) == "end" else int(last)
        return tuple(self.item(row).text() for row in range(int(first), last_index + 1))

    def size(self) -> int:
        return self.count()

    def curselection(self) -> tuple[int, ...]:
        return tuple(sorted(index.row() for index in self.selectedIndexes()))

    def selection_set(self, first, last=None) -> None:
        item = self.item(int(first))
        if item is not None:
            item.setSelected(True)
            self.setCurrentItem(item)

    def selection_clear(self, first=0, last=None) -> None:
        self.clearSelection()

    def activate(self, index) -> None:
        item = self.item(int(index))
        if item is not None:
            self.setCurrentItem(item)

    def see(self, index) -> None:
        item = self.item(int(index))
        if item is not None:
            self.scrollToItem(item)

    def configure(self, **kwargs: Any) -> None:
        if "height" in kwargs:
            self.setMaximumHeight(24 * int(kwargs["height"]) + 8)

    config = configure


class Progressbar(TkGeometry, QProgressBar):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setRange(0, 0)
        self.setTextVisible(False)
        self.setFixedWidth(92)

    def start(self, _interval: int = 10) -> None:
        self.setRange(0, 0)

    def stop(self) -> None:
        self.setRange(0, 1)

    def configure(self, **_kwargs) -> None:
        return None

    config = configure


class Notebook(TkGeometry, QTabWidget):
    """ttk.Notebook subset: add/select/bind(<<NotebookTabChanged>>) on top of QTabWidget."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._handlers: dict[str, list[Callable]] = {}
        self.currentChanged.connect(lambda _index: self._emit("<<NotebookTabChanged>>"))

    def add(self, widget: QWidget, text: str = "", **_kwargs) -> None:
        self.addTab(widget, text)

    def select(self, tab=None):
        if tab is None:
            current = self.currentWidget()
            return str(current) if current is not None else ""
        if isinstance(tab, int):
            self.setCurrentIndex(tab)
        elif isinstance(tab, QWidget):
            self.setCurrentWidget(tab)
        else:
            for index in range(self.count()):
                if str(self.widget(index)) == str(tab):
                    self.setCurrentIndex(index)
                    break
        return str(self.currentWidget()) if self.currentWidget() is not None else ""

    def bind(self, sequence: str, callback: Callable, add: str | None = None) -> None:
        self._handlers.setdefault(sequence, []).append(callback)

    def _emit(self, sequence: str) -> None:
        for callback in list(self._handlers.get(sequence, ())):
            callback(None)
