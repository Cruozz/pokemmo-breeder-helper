"""Local UI error log. The windowed EXE has no console, so exceptions raised inside Qt callbacks
would otherwise vanish; they are appended to ui-errors.log in the local data folder (never uploaded)."""
from __future__ import annotations

import sys
import traceback
from datetime import datetime

MAX_BYTES = 256 * 1024


def log_path():
    from storage import data_dir
    return data_dir() / "ui-errors.log"


def log_ui_error(context: str, exc: BaseException) -> str:
    """Append one traceback and return the log path for display; never raises."""
    try:
        path = log_path()
        text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        old = path.read_text(encoding="utf-8")[-MAX_BYTES:] if path.exists() else ""
        version = getattr(sys.modules.get("app"), "APP_VERSION", "")
        path.write_text(f"{old}[{datetime.now():%Y-%m-%d %H:%M:%S}] V{version} {context}\n{text}\n", encoding="utf-8")
        return str(path)
    except Exception:
        return "ui-errors.log"


def install_excepthook() -> None:
    previous = sys.excepthook

    def hook(kind, value, tb):
        log_ui_error("未捕获异常", value.with_traceback(tb))
        previous(kind, value, tb)

    sys.excepthook = hook
