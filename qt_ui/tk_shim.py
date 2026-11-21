"""Install the Qt-backed Tk shims before importing any module that does ``from tkinter import ...``.

The Qt process never creates a Tk root, so the variable classes and dialogs that the shared
business logic imports from tkinter are replaced with the Qt implementations in ``compat``.
"""
from __future__ import annotations

import sys


def install() -> None:
    import tkinter

    from . import compat

    if getattr(tkinter, "_pokemmo_qt_shim", False):
        return
    tkinter.StringVar = compat.StringVar
    tkinter.BooleanVar = compat.BooleanVar
    tkinter.IntVar = compat.IntVar
    tkinter.messagebox = compat.messagebox
    tkinter.filedialog = compat.filedialog
    sys.modules["tkinter.messagebox"] = compat.messagebox
    sys.modules["tkinter.filedialog"] = compat.filedialog
    from PIL import ImageTk

    from .tk_widgets import PhotoImage

    ImageTk.PhotoImage = PhotoImage
    tkinter._pokemmo_qt_shim = True
