"""Qt desktop entry point (preview). The Tk app (app.py) stays the shipped UI until the Qt pages reach parity."""
from __future__ import annotations

import ctypes
import sys
import traceback
from ctypes import wintypes
from pathlib import Path

BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
for extra in (BASE_DIR / "vendor-qt", BASE_DIR / "vendor"):
    if extra.exists():
        sys.path.insert(0, str(extra))


def end_process(code: int) -> None:
    """Leave without DLL teardown.

    With PySide6 + the OCR stack loaded, the normal interpreter/DLL shutdown can spin forever on one
    thread at 100% CPU. All state is saved explicitly by App.close() before this point, so the process
    is ended directly once the event loop has returned.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)
    raise SystemExit(code)


def backup_user_data(keep: int = 5) -> Path | None:
    """The preview edits the real inventory, so snapshot the data folder's own files before each start."""
    import shutil
    from datetime import datetime

    from storage import data_dir

    source = data_dir()
    files = [path for path in source.iterdir() if path.is_file()]
    if not files:
        return None
    root = source / "qt-preview-backups"
    target = root / datetime.now().strftime("%Y%m%d-%H%M%S")
    target.mkdir(parents=True, exist_ok=True)
    for path in files:
        shutil.copy2(path, target / path.name)
    for old in sorted(root.iterdir())[:-keep]:
        shutil.rmtree(old, ignore_errors=True)
    return target


def main() -> int:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from qt_ui.theme import ASSET_DIR, apply_theme, configure_high_dpi

    configure_high_dpi()
    backup_user_data()
    qapp = QApplication(sys.argv)
    qapp.setWindowIcon(QIcon(str(ASSET_DIR / "app-icon.png")))
    apply_theme(qapp)
    from qt_ui.qt_app_window import QtApp, QtMainWindow, legacy

    window = QtMainWindow()
    window.resize(1180, 900)
    QtApp(window)
    window.setWindowTitle(f"{legacy.APP_TITLE}（新界面预览 {legacy.APP_VERSION}）")
    window.show()
    return qapp.exec()


if __name__ == "__main__":
    exit_code = 1
    try:
        exit_code = main()
    except BaseException:
        traceback.print_exc()
    finally:
        end_process(exit_code)
