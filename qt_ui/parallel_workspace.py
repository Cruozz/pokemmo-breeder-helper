"""Qt host for the offline HTML Parallel Five-Region Guide (WebView2 hosted via QWidget.winId())."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import uuid

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import tk_shim

tk_shim.install()

import parallel_guide  # noqa: E402
from parallel_guide import guide_profile, guide_runtime, guide_site  # noqa: E402

from .route_views import _StopInit, _TkHost  # noqa: E402
from .tk_widgets import Button, Frame, Label  # noqa: E402
from .widgets import window_frame  # noqa: E402


class QtParallelGuideWorkspace(_TkHost, _StopInit, parallel_guide.ParallelGuideWorkspace):
    def __init__(self, parent=None, *, autostart: bool = True, profile: Path | None = None) -> None:
        _TkHost.__init__(self, parent)
        self.profile = profile or guide_profile()
        self.autostart = autostart
        self.process = None
        self.poll_id = None
        self.status_path = None

        self.message = Label("正在打开平行五通攻略…", style="InfoBanner.TLabel", wrap=True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.retry_button = Button("重新打开攻略", self.start, "Primary.TButton")
        self.retry_button.hide()

        self.host = QWidget(self)
        self.host.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.host.setStyleSheet("background: #FFFFFF;")

        container = Frame()
        inner = QVBoxLayout(container)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(6)
        inner.addWidget(self.message)
        inner.addWidget(self.retry_button, 0, Qt.AlignmentFlag.AlignHCenter)
        inner.addWidget(self.host, 1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 12)
        outer.addWidget(window_frame("平行五通攻略", container), 1)

    def winfo_id(self) -> int:
        return int(self.host.winId())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.autostart and self.process is None:
            self.after_idle(self.start)

    def start(self) -> None:
        if self.process is not None and self.process.poll() is None:
            return
        self.retry_button.hide()
        self.message.configure(text="正在打开平行五通攻略…")
        self.message.show()
        self.host.show()
        try:
            if os.name != "nt":
                raise RuntimeError("攻略内嵌页面需要 Windows 10／11。")
            executable = guide_runtime() / "ParallelGuideHost.exe"
            if not executable.is_file():
                raise RuntimeError("缺少攻略阅读组件，请重新下载完整版本。\n源码运行请先执行 scripts/build-parallel-guide-host.ps1。")
            if not (guide_site() / "index.html").is_file():
                raise RuntimeError("攻略资源缺失，请重新下载完整版本。")
            self.profile.parent.mkdir(parents=True, exist_ok=True)
            self.status_path = self.profile.parent / ("session-" + uuid.uuid4().hex + ".json")
            self.process = subprocess.Popen(
                [
                    str(executable),
                    "--parent",
                    str(self.winfo_id()),
                    "--owner-pid",
                    str(os.getpid()),
                    "--site",
                    str(guide_site()),
                    "--profile",
                    str(self.profile),
                    "--status",
                    str(self.status_path),
                ],
                cwd=str(guide_runtime()),
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            self._poll()
        except (OSError, RuntimeError) as error:
            self.process = None
            self._show_error(str(error))

    def _show_error(self, text: str) -> None:
        self.host.hide()
        self.message.configure(text=text)
        self.message.show()
        self.retry_button.show()

    def _poll(self) -> None:
        self.poll_id = None
        if self.process is None:
            return
        if self.status_path and self.status_path.is_file():
            try:
                status = json.loads(self.status_path.read_text(encoding="utf-8-sig"))
                if status.get("ready") or status.get("error"):
                    self.message.hide()
            except (OSError, ValueError):
                pass
        if self.process.poll() is not None:
            self.process = None
            self._show_error("攻略阅读组件已关闭，点击下方按钮重新打开。")
            self._remove_status()
            return
        self.poll_id = self.after(300, self._poll)

    def destroy(self) -> None:
        self.shutdown(wait=False)
