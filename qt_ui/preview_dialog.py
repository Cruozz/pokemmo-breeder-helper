"""Qt host for the detached zoom preview and OCR ROI selector (reuses preview_dialog.PreviewZoomWindow logic)."""
from __future__ import annotations

from collections.abc import Callable

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from . import tk_shim

tk_shim.install()

from preview_dialog import PreviewZoomWindow  # noqa: E402

from .app_dialogs import ChildWindow  # noqa: E402
from .compat import BooleanVar, StringVar  # noqa: E402
from .tk_canvas import Canvas  # noqa: E402
from .tk_widgets import Button, Checkbutton, Entry, Frame, Label  # noqa: E402
from .widgets import window_frame  # noqa: E402


class QtPreviewZoomWindow(PreviewZoomWindow):
    """Live frames and the user's uncommitted selection have separate ownership."""

    def __init__(
        self,
        parent: QWidget | None,
        image: Image.Image,
        roi,
        on_apply: Callable,
        *,
        on_close=None,
        background: str = "#0F172A",
    ) -> None:
        self.root = parent
        self.image = image.copy()
        self.roi = roi
        self.on_apply = on_apply
        self.on_close = on_close
        self.scale = 1.0
        self.fit_mode = True
        self.closed = False
        self.dirty = False
        self.photo = None
        self.image_item = None
        self.roi_item = None
        self.drag_start = None
        self.draft_roi = None
        self.pending_frame = None
        self.resize_after_id = None
        self.offset = (0, 0)
        self.rendered_size = image.size
        self.fields_pending = False
        self.syncing_fields = False

        self.window = ChildWindow(parent)
        self.window.title("放大预览与 OCR 框选")
        screen = parent.screen().availableGeometry() if parent is not None and parent.screen() is not None else None
        sw, sh = (screen.width(), screen.height()) if screen is not None else (1280, 800)
        self.window.resize(min(1000, max(600, sw - 60)), min(720, max(420, sh - 100)))
        self.window.minsize(600, 420)

        self.always_on_top_var = BooleanVar(value=False)
        self.status_var = StringVar(value="")
        self.view_var = StringVar(value="")

        controls_box = Frame()
        controls_col = QVBoxLayout(controls_box)
        controls_col.setContentsMargins(0, 0, 0, 0)
        controls_col.setSpacing(6)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)
        toolbar.addWidget(Button("适合窗口", self.fit_to_window))
        toolbar.addWidget(Button("1:1", self.actual_size))
        zoom_out = Button("－", lambda: self.zoom_by(1 / 1.2))
        zoom_in = Button("+", lambda: self.zoom_by(1.2))
        zoom_out.setFixedWidth(36)
        zoom_in.setFixedWidth(36)
        toolbar.addWidget(zoom_out)
        toolbar.addWidget(zoom_in)
        toolbar.addWidget(Label(textvariable=self.view_var, style="InfoBanner.TLabel"))
        toolbar.addStretch(1)
        toolbar.addWidget(Checkbutton("始终置顶", self.always_on_top_var, self._toggle_always_on_top))
        controls_col.addLayout(toolbar)

        selection = QHBoxLayout()
        selection.setSpacing(6)
        selection.addWidget(Button("默认左侧", self.default_roi))
        selection.addWidget(Button("清除框选", self.clear_roi))
        selection.addWidget(Label("左键自由框选 · 滚轮缩放 · 中键平移", style="Muted.TLabel"))
        selection.addStretch(1)
        controls_col.addLayout(selection)

        coords = QHBoxLayout()
        coords.setSpacing(6)
        self.coord_vars = []
        for label in ("X", "Y", "宽", "高"):
            coords.addWidget(Label(label, style="Field.TLabel"))
            variable = StringVar(value="")
            variable.trace_add("write", self._fields_changed)
            self.coord_vars.append(variable)
            entry = Entry(variable)
            entry.setFixedWidth(64)
            entry.setAlignment(Qt.AlignmentFlag.AlignCenter)
            entry.bind("<Return>", self._commit_coordinates)
            coords.addWidget(entry)
        coords.addWidget(Button("更新选框", self._commit_coordinates))
        coords.addWidget(Label("原图像素", style="Muted.TLabel"))
        coords.addStretch(1)
        controls_col.addLayout(coords)
        self.window.body.addWidget(window_frame("预览控制与选区", controls_box))

        self.canvas = Canvas(background=background)
        self.canvas.setMinimumSize(320, 220)
        for sequence, callback in (
            ("<MouseWheel>", self._zoom),
            ("<ButtonPress-2>", self._pan_start),
            ("<B2-Motion>", self._pan_move),
            ("<ButtonPress-1>", self._roi_start),
            ("<B1-Motion>", self._roi_drag),
            ("<ButtonRelease-1>", self._roi_finish),
            ("<Configure>", self._schedule_resize),
        ):
            self.canvas.bind(sequence, callback)
        self.window.body.addWidget(window_frame("", self.canvas), 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addWidget(Label(textvariable=self.status_var, style="StatusInfo.TLabel", wrap=True), 1)
        footer.addWidget(Button("应用框选并收回", self.apply, "Primary.TButton"))
        self.close_button = Button("收回主窗口", self.close)
        footer.addWidget(self.close_button)
        self.window.body.addLayout(footer)

        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self._sync_fields()
        self._update_status()
        self.window.show()
        self.resize_after_id = self.window.after_idle(self._resize)

    def close(self) -> None:
        if self.closed:
            return
        self.window._close_callback = None
        super().close()
