"""Tk-compatible shims so the existing App logic runs unchanged on Qt widgets.

The original App keeps its business logic (OCR batches, planning, consumption) in methods that read
and write Tk variables, schedule callbacks with ``root.after`` and show ``messagebox`` dialogs. These
shims provide the same small API on top of Qt, so only the widget layout has to be rewritten.
"""
from __future__ import annotations

import itertools
from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget


class Var(QObject):
    """Drop-in for tkinter StringVar/BooleanVar/IntVar: get/set/trace_add plus a Qt signal."""

    changed = Signal(object)

    def __init__(self, master=None, value: Any = "", name: str | None = None) -> None:
        super().__init__()
        self._value = value
        self._traces: dict[str, Callable] = {}
        self._ids = itertools.count(1)

    def get(self) -> Any:
        return self._value

    def set(self, value: Any) -> None:
        self._value = value
        self.changed.emit(value)
        for callback in list(self._traces.values()):
            callback("", "", "write")

    def trace_add(self, mode, callback: Callable) -> str:
        token = f"trace{next(self._ids)}"
        self._traces[token] = callback
        return token

    def trace_remove(self, mode, token: str) -> None:
        self._traces.pop(token, None)


def StringVar(master=None, value: str = "", name: str | None = None) -> Var:
    return Var(master, value, name)


def BooleanVar(master=None, value: bool = False, name: str | None = None) -> Var:
    return Var(master, bool(value), name)


def IntVar(master=None, value: int = 0, name: str | None = None) -> Var:
    return Var(master, int(value), name)


class Scheduler(QObject):
    """root.after / after_idle / after_cancel on top of single-shot QTimers."""

    def __init__(self) -> None:
        super().__init__()
        self._timers: dict[str, QTimer] = {}
        self._ids = itertools.count(1)

    def after(self, delay_ms: int, callback: Callable | None = None, *args) -> str:
        token = f"after#{next(self._ids)}"
        if callback is None:
            return token
        timer = QTimer(self)
        timer.setSingleShot(True)

        def fire() -> None:
            self._timers.pop(token, None)
            timer.deleteLater()
            callback(*args)

        timer.timeout.connect(fire)
        self._timers[token] = timer
        timer.start(max(0, int(delay_ms)))
        return token

    def after_idle(self, callback: Callable, *args) -> str:
        return self.after(0, callback, *args)

    def after_cancel(self, token: str | None) -> None:
        timer = self._timers.pop(token, None) if token else None
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def cancel_all(self) -> None:
        for token in list(self._timers):
            self.after_cancel(token)


class RootAdapter(Scheduler):
    """The subset of the Tk root API used by App, mapped onto the Qt main window."""

    def __init__(self, window: QWidget) -> None:
        super().__init__()
        self.window = window
        self._bindings: dict[str, list[Callable]] = {}

    def title(self, text: str | None = None):
        if text is None:
            return self.window.windowTitle()
        self.window.setWindowTitle(text)

    def geometry(self, spec: str | None = None):
        if spec is None:
            return f"{self.window.width()}x{self.window.height()}"
        import re

        match = re.fullmatch(r"(?:(\d+)x(\d+))?(?:([+-]-?\d+)([+-]-?\d+))?", spec.strip())
        if not match:
            return
        if match.group(1):
            self.window.resize(int(match.group(1)), int(match.group(2)))
        if match.group(3):
            self.window.move(int(match.group(3).replace("+", "")), int(match.group(4).replace("+", "")))

    def minsize(self, width: int, height: int) -> None:
        self.window.setMinimumSize(width, height)

    def iconphoto(self, *_args) -> None:
        return None

    def configure(self, **_kwargs) -> None:
        return None

    def bind(self, sequence: str, callback: Callable, add: str | None = None) -> None:
        self._bindings.setdefault(sequence, []).append(callback)

    def fire(self, sequence: str, event=None):
        result = None
        for callback in self._bindings.get(sequence, []):
            result = callback(event)
        return result

    def protocol(self, name: str, callback: Callable) -> None:
        if name == "WM_DELETE_WINDOW":
            self.window.close_handler = callback

    def winfo_id(self) -> int:
        return int(self.window.winId())

    def winfo_x(self) -> int:
        return self.window.x()

    def winfo_y(self) -> int:
        return self.window.y()

    def winfo_rootx(self) -> int:
        return self.window.geometry().x()

    def winfo_rooty(self) -> int:
        return self.window.geometry().y()

    def winfo_exists(self) -> bool:
        return True

    def winfo_ismapped(self) -> bool:
        return self.window.isVisible()

    def state(self, value: str | None = None) -> str:
        if value == "zoomed":
            self.window.showMaximized()
        elif value == "normal":
            self.window.showNormal()
        return "zoomed" if self.window.isMaximized() else "iconic" if self.window.isMinimized() else "normal"

    def winfo_width(self) -> int:
        return self.window.width()

    def winfo_height(self) -> int:
        return self.window.height()

    def winfo_screenwidth(self) -> int:
        return self.window.screen().availableGeometry().width()

    def winfo_screenheight(self) -> int:
        return self.window.screen().availableGeometry().height()

    def update_idletasks(self) -> None:
        return None

    def update(self) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.processEvents()

    def lift(self) -> None:
        self.window.raise_()
        self.window.activateWindow()

    def focus_set(self) -> None:
        self.window.setFocus()

    focus = focus_set

    def withdraw(self) -> None:
        self.window.hide()

    def destroy(self) -> None:
        from PySide6.QtWidgets import QApplication

        self.window.close_handler = None
        self.window.close()
        QApplication.quit()


class messagebox:
    """tkinter.messagebox signatures backed by QMessageBox."""

    parent: QWidget | None = None

    @classmethod
    def _box(cls, icon, title: str, message: str, buttons, default) -> QMessageBox.StandardButton:
        box = QMessageBox(icon, title or "", message or "", buttons, cls.parent)
        box.setDefaultButton(default)
        return box.exec()

    @classmethod
    def showinfo(cls, title: str = "", message: str = "", **_kw) -> str:
        cls._box(QMessageBox.Icon.Information, title, message, QMessageBox.StandardButton.Ok, QMessageBox.StandardButton.Ok)
        return "ok"

    @classmethod
    def showwarning(cls, title: str = "", message: str = "", **_kw) -> str:
        cls._box(QMessageBox.Icon.Warning, title, message, QMessageBox.StandardButton.Ok, QMessageBox.StandardButton.Ok)
        return "ok"

    @classmethod
    def showerror(cls, title: str = "", message: str = "", **_kw) -> str:
        cls._box(QMessageBox.Icon.Critical, title, message, QMessageBox.StandardButton.Ok, QMessageBox.StandardButton.Ok)
        return "ok"

    @classmethod
    def askyesno(cls, title: str = "", message: str = "", **_kw) -> bool:
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        return cls._box(QMessageBox.Icon.Question, title, message, yes | no, no) == yes

    @classmethod
    def askyesnocancel(cls, title: str = "", message: str = "", **_kw) -> bool | None:
        yes, no, cancel = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No, QMessageBox.StandardButton.Cancel
        answer = cls._box(QMessageBox.Icon.Question, title, message, yes | no | cancel, cancel)
        return None if answer == cancel else answer == yes


def _filter_string(filetypes) -> str:
    parts = [f"{label} ({' '.join(patterns) if isinstance(patterns, (list, tuple)) else patterns})" for label, patterns in (filetypes or [])]
    return ";;".join(parts) or "所有文件 (*.*)"


class filedialog:
    """tkinter.filedialog signatures backed by QFileDialog."""

    parent: QWidget | None = None

    @classmethod
    def askopenfilename(cls, title: str = "", filetypes=None, initialdir: str = "", **_kw) -> str:
        path, _selected = QFileDialog.getOpenFileName(cls.parent, title or "打开", initialdir, _filter_string(filetypes))
        return path

    @classmethod
    def asksaveasfilename(cls, title: str = "", filetypes=None, defaultextension: str = "", initialfile: str = "", initialdir: str = "", **_kw) -> str:
        start = initialfile if not initialdir else f"{initialdir}/{initialfile}"
        path, _selected = QFileDialog.getSaveFileName(cls.parent, title or "保存", start, _filter_string(filetypes))
        if path and defaultextension and "." not in path.rsplit("/", 1)[-1]:
            path += defaultextension
        return path
