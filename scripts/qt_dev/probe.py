import faulthandler, sys as _sys
faulthandler.dump_traceback_later(25, exit=False, file=_sys.stdout)
"""Headless QtApp probe: offscreen Qt, sandboxed LOCALAPPDATA, auto-answered dialogs, 60 s / 1.2 GB watchdog.

Usage: python probe.py <steps.py>   (steps get `app`, `window`, `qapp`, `shot(name)`, `mem()` in scope)
"""
import ctypes, os, sys, tempfile, threading, time, traceback
from ctypes import wintypes
from pathlib import Path

SANDBOX = tempfile.mkdtemp(prefix="qt-probe-data-")
os.environ["LOCALAPPDATA"] = SANDBOX
os.environ["QT_QPA_PLATFORM"] = "offscreen"

class PMC(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("a", ctypes.c_size_t), ("b", ctypes.c_size_t), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

kernel32 = ctypes.windll.kernel32
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]

def hard_exit(code: int) -> None:
    sys.stdout.flush()
    kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)

def mem() -> int:
    counters = PMC(); counters.cb = ctypes.sizeof(PMC)
    ctypes.windll.psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return counters.WorkingSetSize // (1024 * 1024)

def watchdog():
    start = time.time()
    while True:
        time.sleep(0.5)
        if mem() > 1200 or time.time() - start > 60:
            print(f"WATCHDOG: stopping probe (memory {mem()} MB, {time.time() - start:.0f} s)", flush=True)
            hard_exit(3)
threading.Thread(target=watchdog, daemon=True).start()

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get("TEMP", ".")) / "qt-probe"
OUT.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(ROOT), str(ROOT / "vendor-qt"), str(ROOT / "vendor"), str(ROOT / "tests"), str(ROOT / "scripts")]
from PySide6.QtWidgets import QApplication
qapp = QApplication([])
from qt_ui.theme import apply_theme
apply_theme(qapp)
from qt_ui import compat
for name in ("showinfo", "showwarning", "showerror"):
    setattr(compat.messagebox, name, classmethod(lambda cls, title="", message="", _n=name, **k: print(f"[dialog {_n}] {title}: {message}", flush=True) or "ok"))
compat.messagebox.askyesno = classmethod(lambda cls, title="", message="", **k: print(f"[ask] {title}: {message} -> no", flush=True) or False)
compat.messagebox.askyesnocancel = classmethod(lambda cls, title="", message="", **k: print(f"[ask3] {title} -> cancel", flush=True))
print(f"[mem] after Qt+theme: {mem()} MB", flush=True)
from qt_ui.qt_app_window import QtApp, QtMainWindow
import app as legacy_app
from capture import WindowInfo
legacy_app.list_windows = lambda: [WindowInfo(1, "PokeMMO", 0, 0, 1280, 720), WindowInfo(2, "测试窗口", 0, 0, 800, 600)]
print(f"[mem] after importing app: {mem()} MB", flush=True)

def shot(name):
    for _ in range(3):
        qapp.processEvents()
    window.grab().save(str(OUT / f"{name}.png"))
    print("shot", name, flush=True)

code = 0
try:
    window = QtMainWindow()
    window.resize(1100, 860)
    app = QtApp(window)
    print(f"[mem] after QtApp(): {mem()} MB", flush=True)
    window.show()
    window.setFixedSize(1100, 860)
    qapp.processEvents()
    exec(Path(sys.argv[1]).read_text(encoding="utf-8-sig"), {"app": app, "window": window, "qapp": qapp, "shot": shot, "mem": mem, "Path": Path, "OUT": OUT})
    print(f"PROBE OK ({mem()} MB)", flush=True)
except Exception as exc:
    code = 1
    print("PROBE ERROR:", type(exc).__name__, exc, flush=True)
    for frame in traceback.extract_tb(exc.__traceback__)[-5:]:
        print("   ", Path(frame.filename).name, frame.name, frame.lineno, frame.line, flush=True)
hard_exit(code)
