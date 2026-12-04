"""Qt desktop entry point (preview). The Tk app (app.py) stays the shipped UI until the Qt pages reach parity."""
from __future__ import annotations

import ctypes
import json
import os
import sys
import tempfile
import traceback
from ctypes import wintypes
from pathlib import Path

BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
for extra in (BASE_DIR / "vendor-qt", BASE_DIR / "vendor"):
    if extra.exists():
        sys.path.insert(0, str(extra))

if __name__ == "__main__" and "--plan-worker" in sys.argv:
    from planner_worker import run_worker

    worker_index = sys.argv.index("--plan-worker")
    raise SystemExit(run_worker(sys.argv[worker_index + 1], sys.argv[worker_index + 2]))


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


def run_self_test(report_path: Path) -> int:
    """Headless offscreen smoke check for frozen Qt EXE packages (never touches real user inventory)."""
    sandbox = Path(tempfile.mkdtemp(prefix="qt-selftest-"))
    os.environ["LOCALAPPDATA"] = str(sandbox)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    report: dict[str, object] = {"ok": False, "frozen": bool(getattr(sys, "frozen", False))}
    try:
        from PIL import Image
        from PySide6.QtWidgets import QApplication

        from qt_ui import compat
        from qt_ui.theme import ASSET_DIR, FONT_FILE, PIXEL_UI_COLORS, apply_theme

        qapp = QApplication(["qt_app", "--self-test"])
        font_family = apply_theme(qapp)
        for name in ("showinfo", "showwarning", "showerror"):
            setattr(compat.messagebox, name, classmethod(lambda cls, *_a, **_k: "ok"))
        compat.messagebox.askyesno = classmethod(lambda cls, *_a, **_k: False)
        compat.messagebox.askyesnocancel = classmethod(lambda cls, *_a, **_k: None)

        from qt_ui.qt_app_window import QtApp, QtMainWindow, legacy
        import parallel_guide

        report["version"] = legacy.APP_VERSION
        report["font_family"] = font_family
        report["font_file_exists"] = FONT_FILE.is_file()
        report["asset_icon_exists"] = (ASSET_DIR / "app-icon.png").is_file()
        report["palette_parity"] = set(PIXEL_UI_COLORS) == set(legacy.UI_COLORS)
        report["parallel_guide_host_exists"] = (parallel_guide.guide_runtime() / "ParallelGuideHost.exe").is_file()
        report["parallel_guide_site_exists"] = (parallel_guide.guide_site() / "index.html").is_file()

        window = QtMainWindow()
        window.resize(1100, 860)
        app = QtApp(window)
        window.show()
        qapp.processEvents()

        # Exercise main workspaces & key dialogs offscreen.
        app.set_image(Image.new("RGB", (640, 480), (30, 40, 56)), "self-test.png")
        app.open_preview_zoom()
        qapp.processEvents()
        assert app.preview_zoom_window is not None
        app.preview_zoom_window.close()

        app.open_cost_dialog()
        qapp.processEvents()
        assert app.cost_dialog is not None
        app.cost_dialog.close()

        app._set_scan_method("bulk")
        qapp.processEvents()
        assert app.bulk_workspace is not None
        app._set_scan_method("continuous")
        qapp.processEvents()

        for mode in ("inventory", "planner", "author"):
            app._select_workspace_mode(mode)
            qapp.processEvents()

        # Game export import: a tiny dump.zip must parse and open the preview window when frozen.
        import zipfile
        from qt_ui.app_dialogs import ChildWindow

        dump_path = sandbox / "dump.zip"
        with zipfile.ZipFile(dump_path, "w") as archive:
            archive.writestr("data/monsters.json", json.dumps({"pc": [{
                "object_id": "1", "slot": 61, "species_id": 25, "species_name": "皮卡丘'电", "gender": 1,
                "nature_name": "◆爽朗◆(Jolly)", "ivs": "31/0/31/0/31/31", "moves": [{"move_name": "十万伏特", "move_id": 85}],
            }]}, ensure_ascii=False))
        compat.filedialog.askopenfilename = classmethod(lambda cls, *_a, **_k: str(dump_path))
        app.import_game_dump()
        qapp.processEvents()
        previews = [widget for widget in qapp.topLevelWidgets()
                    if isinstance(widget, ChildWindow) and widget.windowTitle() == "导入ZIP" and widget.isVisible()]
        report["game_import_preview"] = bool(previews)
        assert previews
        previews[0].destroy()

        # Verify planner_worker --plan-worker dispatch works when frozen.
        if getattr(sys, "frozen", False):
            import subprocess

            in_file = sandbox / "worker_in.json"
            out_file = sandbox / "worker_out.json"
            in_file.write_text("{}", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "--plan-worker", str(in_file), str(out_file)],
                timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            report["plan_worker_exit"] = proc.returncode
            report["plan_worker_output"] = out_file.is_file()
            assert proc.returncode == 0 and out_file.is_file()

        # Route views: a synthetic route must draw in the map and in the text steps when frozen.
        from chain_planner import find_chain_candidates
        from models import Monster

        stock = [Monster(id=f"self-test-{index}", species=("飞天螳螂", "凯罗斯")[index % 2], gender="FM"[index % 2],
                         ivs=[31 if stat == index % 3 else None for stat in range(6)], egg_groups=["虫"])
                 for index in range(6)]
        candidates, _missing = find_chain_candidates(stock, "飞天螳螂", "", "", [31, 31, 31, None, None, None], ["虫"], max_results=1)
        assert candidates, "self-test route not found"
        app._select_workspace_mode("planner")
        app.inventory = stock
        app.current_candidates = candidates
        app._render_plan_tree(candidates[0])
        qapp.processEvents()
        app.plan_map.set_mode("text")
        for _ in range(5):
            qapp.processEvents()
        text_view = app.plan_map.text
        report["route_map_items"] = len(app.plan_map.map.canvas._items)
        report["route_text_steps"] = len(text_view.steps)
        report["route_text_items"] = len(text_view.canvas._items)
        assert text_view.steps and report["route_text_items"] > 20, report
        app.plan_map.set_mode("map")

        report["species_count"] = len(app.species_db.records)
        report["shortcuts"] = len(app.batch_shortcuts)
        report["ok"] = True
        if app.bulk_workspace is not None:
            app.bulk_workspace.shutdown()
        return 0
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()
        return 1
    finally:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    if "--self-test" in sys.argv:
        idx = sys.argv.index("--self-test")
        target = Path(sys.argv[idx + 1]) if idx + 1 < len(sys.argv) else Path("qt-self-test.json")
        return run_self_test(target)

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from qt_ui.theme import ASSET_DIR, apply_theme, configure_high_dpi

    from qt_ui.diagnostics import install_excepthook

    install_excepthook()
    configure_high_dpi()
    backup_user_data()
    qapp = QApplication(sys.argv)
    # The .ico carries crisp pre-drawn sizes; Qt would blur the 1024 px PNG down to 16/32 px.
    icon = QIcon(str(ASSET_DIR / "app-icon.ico"))
    qapp.setWindowIcon(icon if not icon.isNull() else QIcon(str(ASSET_DIR / "app-icon.png")))
    apply_theme(qapp)
    from qt_ui.qt_app_window import QtApp, QtMainWindow, legacy

    window = QtMainWindow()
    window.resize(1180, 900)
    QtApp(window)
    window.setWindowTitle(f"{legacy.APP_TITLE}（V{legacy.APP_VERSION}）")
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
