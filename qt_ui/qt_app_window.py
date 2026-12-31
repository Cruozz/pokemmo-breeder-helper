"""QtApp: the original App business logic with the widget layer rebuilt in Qt.

Import order matters: ``tk_shim.install()`` must run before ``app`` is imported so every
``from tkinter import StringVar/messagebox/...`` in the shared modules resolves to the Qt shims.
"""
from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import QEvent, QObject, QStringListModel, Qt
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QAbstractItemView, QApplication, QButtonGroup, QComboBox, QCompleter, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QMainWindow, QMenu, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QSplitter, QStackedWidget, QTextEdit, QVBoxLayout, QWidget

from . import tk_shim

tk_shim.install()

import app as legacy  # noqa: E402  (after the shim on purpose)

from . import compat  # noqa: E402
from .app_dialogs import QtDialogsMixin  # noqa: E402
from .theme import ASSET_DIR, PIXEL_UI_COLORS  # noqa: E402
from .tk_canvas import Canvas  # noqa: E402
from .route_views import QtBreedingRouteView  # noqa: E402
from .tk_widgets import Button, Checkbutton, Combobox, Entry, Frame, Label, Listbox, Progressbar, Spinbox, Text, Treeview  # noqa: E402
from .widgets import FlowLayout, ViewportHeight, window_frame  # noqa: E402

WORKSPACES = (("scan", "扫描素材"), ("inventory", "素材库存"), ("planner", "孵蛋规划"))


class _BatchShortcutGate(QObject):
    """Lets normal inputs keep Return/Space unless continuous batch capture should consume the key."""

    def __init__(self, app: "QtApp") -> None:
        super().__init__(app.window)
        self.app = app

    def eventFilter(self, watched, event) -> bool:
        if event.type() != QEvent.Type.ShortcutOverride or not isinstance(watched, QWidget):
            return False
        if watched.window() is not self.app.window:
            return False
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not self.app._should_consume_batch_enter(watched):
                event.accept()
                return True
        elif key == Qt.Key.Key_Space:
            if not self.app._should_consume_batch_space(watched):
                event.accept()
                return True
        elif key == Qt.Key.Key_F8:
            if not self.app.batch_running:
                event.accept()
                return True
        return False


class QtMainWindow(QMainWindow):
    close_handler = None
    withdraw = QMainWindow.hide
    deiconify = QMainWindow.showNormal

    def closeEvent(self, event) -> None:
        if self.close_handler is not None:
            event.ignore()
            self.close_handler()
        else:
            super().closeEvent(event)


class QtApp(QtDialogsMixin, legacy.App):
    """Business state and handlers come from App; build_* methods create Qt widgets with Tk-style adapters."""

    def __init__(self, window: QtMainWindow) -> None:
        self.window = window
        compat.messagebox.parent = window
        compat.filedialog.parent = window
        super().__init__(compat.RootAdapter(window))

    # ---- layout is owned by Qt; the Tk responsive-layout machinery becomes a no-op ----
    def _configure_styles(self) -> None:
        font = self.window.font()
        self.ui_font = (font.family(), -12)
        self.ui_font_small = self.ui_font_semibold = self.ui_font_section = self.ui_font

    def _schedule_responsive_layout(self, event=None, *, immediate: bool = False) -> None:
        return None

    def _apply_responsive_layout(self) -> None:
        return None

    def _layout_workspace_nav(self, _event=None) -> None:
        return None

    def _set_compact_scan_view(self, view: str) -> None:
        self.compact_scan_view = "preview" if view == "preview" else "result"
        self._update_compact_view_buttons()
        pane = getattr(self, "main_pane", None)
        if pane is not None and pane.count() == 2:
            total = max(200, sum(pane.sizes()) or pane.width())
            pane.setSizes([int(total * 0.65), int(total * 0.35)] if self.compact_scan_view == "preview"
                          else [int(total * 0.42), int(total * 0.58)])

    def build_ui(self) -> None:
        self._configure_styles()
        root = QWidget(objectName="AppBackground")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_title_bar())
        self.workspace_stack = QStackedWidget()
        layout.addWidget(self.workspace_stack, 1)
        self.window.setCentralWidget(root)
        self.workspace_pages: dict[str, int] = {}
        self.guide_workspace = None
        self.live_workspace = None
        self.parallel_workspace = None
        self._build_scan_workspace()
        self._build_inventory_workspace()
        self._build_planner_workspace()
        self._build_author_workspace()
        self._install_batch_shortcuts()
        self.workspace_mode_var.trace_add("write", lambda *_: self._sync_workspace())
        self._sync_workspace()

    def _install_batch_shortcuts(self) -> None:
        self._shortcut_gate = _BatchShortcutGate(self)
        qapp = QApplication.instance()
        if qapp is not None:
            qapp.installEventFilter(self._shortcut_gate)
        self.batch_shortcuts = [
            self._bind_window_shortcut(Qt.Key.Key_Return, self._on_qt_batch_enter),
            self._bind_window_shortcut(Qt.Key.Key_Enter, self._on_qt_batch_enter),
            self._bind_window_shortcut(Qt.Key.Key_Space, self._on_qt_batch_space),
            self._bind_window_shortcut(Qt.Key.Key_F8, self._handle_batch_retry_hotkey),
        ]

    def _bind_window_shortcut(self, key, callback) -> QShortcut:
        shortcut = QShortcut(QKeySequence(key), self.window)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(callback)
        return shortcut

    @staticmethod
    def _is_widget_inside(widget: QWidget | None, container: QWidget | None) -> bool:
        if widget is None or container is None:
            return False
        current = widget
        while current is not None:
            if current is container:
                return True
            current = current.parentWidget()
        return False

    @staticmethod
    def _is_editable_focus(widget: QWidget | None) -> bool:
        if widget is None:
            return False
        return isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QAbstractItemView))

    def _should_consume_batch_enter(self, focus: QWidget | None) -> bool:
        if getattr(self, "scan_method", "continuous") == "bulk":
            return False
        if self.workspace_mode_var.get() in {*legacy.PAGE_TITLES.values(), legacy.GUIDE_TITLE}:
            return False
        if not self.batch_running:
            return False
        combo = getattr(self, "ocr_species_combo", None)
        if combo is not None and (self._is_widget_inside(focus, combo) or combo.view().isVisible()):
            return False
        return True

    def _should_consume_batch_space(self, focus: QWidget | None) -> bool:
        if not self._can_skip_batch_location():
            return False
        return not self._is_editable_focus(focus)

    def _on_qt_batch_enter(self) -> None:
        focus = QApplication.focusWidget()
        if self._should_consume_batch_enter(focus):
            self._handle_batch_enter(SimpleNamespace(widget=focus))

    def _on_qt_batch_space(self) -> None:
        focus = QApplication.focusWidget()
        if self._should_consume_batch_space(focus):
            self._handle_batch_space(SimpleNamespace(widget=focus))

    def close(self) -> None:
        qapp = QApplication.instance()
        gate = getattr(self, "_shortcut_gate", None)
        if qapp is not None and gate is not None:
            qapp.removeEventFilter(gate)
        for name in ("live_workspace", "guide_workspace"):
            workspace = getattr(self, name, None)
            if workspace is not None:
                workspace.destroy()
        super().close()

    def _build_title_bar(self) -> QWidget:
        bar = QWidget(objectName="TitleBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 6, 12, 8)
        row.setSpacing(4)
        icon = Label()
        pixmap = QPixmap(str(ASSET_DIR / "app-icon.png"))
        if not pixmap.isNull():
            # Pixel art: nearest-neighbour down to the 32 px grid it was drawn on.
            icon.setPixmap(pixmap.scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation))
        row.addWidget(icon)
        title = Label("孵蛋助手")
        title.setObjectName("TitleText")
        row.addWidget(title)
        row.addSpacing(14)
        self.nav_group = QButtonGroup(self.window)
        self.nav_buttons: dict[str, QPushButton] = {}
        self.reference_labels = {**legacy.PAGE_TITLES, "parallel": legacy.GUIDE_TITLE}
        for key, label in (*WORKSPACES, ("reference", "资料"), ("live", "实时情报"), ("author", "作者的话")):
            button = QPushButton(label, objectName="NavTab", checkable=True)
            if key == "reference":
                menu = QMenu(button)
                for mode, title in self.reference_labels.items():
                    menu.addAction(title, lambda m=mode: self._select_workspace_mode(m))
                button.setMenu(menu)
            else:
                button.clicked.connect(lambda _checked=False, mode=key: self._select_workspace_mode(mode))
            self.nav_group.addButton(button)
            self.nav_buttons[key] = button
            if key == "author":
                row.addStretch(1)
            row.addWidget(button)
        return bar

    @staticmethod
    def _scrollable(widget: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidget(widget)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        return area

    def _add_workspace(self, key: str, widget: QWidget) -> None:
        self.workspace_pages[key] = self.workspace_stack.addWidget(widget)

    def _sync_workspace(self) -> None:
        label = self.workspace_mode_var.get()
        key = next((k for k, b in self.nav_buttons.items() if b.text() == label), None)
        key = key or next((mode for mode, title in self.reference_labels.items() if title == label), "scan")
        for mode, button in self.nav_buttons.items():
            button.setChecked(mode == key or (mode == "reference" and key in self.reference_labels))

        if key == "scan":
            if getattr(self, "scan_method", "continuous") == "bulk":
                if self.bulk_workspace is None:
                    from .bulk_workspace import QtBulkCaptureWorkspace

                    self.bulk_workspace = QtBulkCaptureWorkspace(
                        self.scan_method_stack,
                        directory=legacy.data_dir() / "bulk-capture",
                        accounts=self.accounts,
                        get_processor=self._get_bulk_processor,
                        inference_lock=self.ocr_inference_lock,
                        on_import=self._import_bulk_result,
                        get_inventory=lambda: self.inventory,
                        on_update=self._patch_bulk_inventory,
                        on_refresh=self._refresh_bulk_inventory,
                    )
                    self.scan_method_stack.addWidget(self.bulk_workspace)
                if getattr(self, "applied_workspace_mode", "") != "bulk":
                    self.bulk_workspace.account_combo.configure(values=self.accounts or ["主账号"])
                    self.bulk_workspace.sync_inventory()
                self.scan_method_stack.setCurrentWidget(self.bulk_workspace)
                self.applied_workspace_mode = "bulk"
            else:
                self.scan_method_stack.setCurrentWidget(self.continuous_scan_view)
                self.applied_workspace_mode = "scan"
            self.workspace_stack.setCurrentIndex(self.workspace_pages["scan"])
            return

        if key == "live":
            if self.live_workspace is None:
                from .live_workspace import QtLiveWorkspace

                self.live_workspace = QtLiveWorkspace(self.window)
                self._add_workspace("live", self.live_workspace)
            self.workspace_stack.setCurrentIndex(self.workspace_pages["live"])
            self.applied_workspace_mode = "live"
            return

        if key == "parallel":
            if self.parallel_workspace is None:
                from .parallel_workspace import QtParallelGuideWorkspace

                self.parallel_workspace = QtParallelGuideWorkspace(self.window)
                self._add_workspace("parallel", self.parallel_workspace)
            self.workspace_stack.setCurrentIndex(self.workspace_pages["parallel"])
            self.applied_workspace_mode = "parallel"
            return

        if key in legacy.PAGE_TITLES:
            if self.guide_workspace is None:
                from .guide_workspace import QtGuideWorkspace

                self.guide_workspace = QtGuideWorkspace(self.window, self._navigate_guide)
                self._add_workspace("guide", self.guide_workspace)
            self.workspace_stack.setCurrentIndex(self.workspace_pages["guide"])
            if getattr(self, "applied_workspace_mode", "") != key:
                self.guide_workspace.show(key)
            self.applied_workspace_mode = key
            return

        if key in self.workspace_pages:
            self.workspace_stack.setCurrentIndex(self.workspace_pages[key])
            self.applied_workspace_mode = key

    # ---- scan workspace ----
    def _build_scan_workspace(self) -> None:
        shell = QWidget()
        shell_col = QVBoxLayout(shell)
        shell_col.setContentsMargins(12, 8, 12, 8)
        shell_col.setSpacing(8)
        methods = QHBoxLayout()
        self.continuous_method_button = Button("连续识别（逐只）", lambda: self._set_scan_method("continuous"), "Primary.TButton")
        self.bulk_method_button = Button("批量识别（整批）", lambda: self._set_scan_method("bulk"))
        methods.addWidget(self.continuous_method_button)
        methods.addWidget(self.bulk_method_button)
        methods.addStretch(1)
        shell_col.addLayout(methods)

        self.scan_method_stack = QStackedWidget()
        shell_col.addWidget(self.scan_method_stack, 1)

        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 4)
        column.setSpacing(8)
        column.addWidget(self._build_scan_status())
        column.addWidget(self._build_scan_controls())
        self.main_pane = QSplitter(Qt.Orientation.Horizontal)
        self.main_pane.setChildrenCollapsible(False)
        self.main_pane.addWidget(self._build_capture_panel())
        self.main_pane.addWidget(self._scrollable(self._build_current_tab()))
        self.main_pane.setStretchFactor(0, 5)
        self.main_pane.setStretchFactor(1, 4)
        column.addWidget(self.main_pane, 1)
        page.setMinimumHeight(700)
        self.continuous_scan_view = self._scrollable(page)
        self.scan_method_stack.addWidget(self.continuous_scan_view)
        self._add_workspace("scan", shell)

    def _build_scan_status(self) -> QWidget:
        self.status_label = Label(textvariable=self.status_var, style="StatusInfo.TLabel", wrap=True)
        confidence = Label(textvariable=self.ocr_confidence_var)
        self.scan_recent_label = Label(textvariable=self.recent_scan_var, wrap=True)
        self.scan_recent_label.setObjectName("Banner")
        self.preview_view_button = Button("实时预览", lambda: self._set_compact_scan_view("preview"))
        self.result_view_button = Button("识别结果", lambda: self._set_compact_scan_view("result"), "Primary.TButton")
        first = QHBoxLayout()
        first.addWidget(self.status_label, 1)
        first.addWidget(confidence)
        second = QHBoxLayout()
        second.addWidget(self.scan_recent_label, 1)
        second.addWidget(self.preview_view_button)
        second.addWidget(self.result_view_button)
        box = Frame()
        rows = QVBoxLayout(box)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.addLayout(first)
        rows.addLayout(second)
        return window_frame("", box)

    def _apply_batch_responsive_layout(self, narrow: bool) -> None:
        return None

    def _build_scan_controls(self) -> QWidget:
        holder = Frame()
        rows = QVBoxLayout(holder)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(8)

        header = QHBoxLayout()
        header.addWidget(Label(textvariable=self.source_summary_var, style="Field.TLabel"), 1)
        self.source_toggle_button = Button("收起", self.toggle_source_controls)
        header.addWidget(self.source_toggle_button)
        self.source_details = Frame()
        grid = QGridLayout(self.source_details)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        self.window_combo = Combobox()
        for row, col, widget in (
            (0, 0, Button("刷新窗口", self.refresh_windows)),
            (0, 3, Button("连接实时预览", self.capture_selected_window)),
            (1, 0, Button("加载截图", self.load_image)),
            (1, 1, Button("读取剪贴板", self.load_clipboard)),
            (1, 2, Button("默认左侧信息区", self.set_default_roi)),
            (1, 3, Button("清除框选", self.clear_roi)),
        ):
            grid.addWidget(widget, row, col)
        grid.addWidget(self.window_combo, 0, 1, 1, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        source_body = Frame()
        source_rows = QVBoxLayout(source_body)
        source_rows.setContentsMargins(0, 0, 0, 0)
        source_rows.addLayout(header)
        source_rows.addWidget(self.source_details)
        self.source_frame = window_frame("画面来源", source_body)
        rows.addWidget(self.source_frame)

        self.batch_page_label = Label("起始箱", style="Field.TLabel")
        self.batch_page_entry = Entry(self.batch_page_var)
        self.batch_slot_label = Label("起始格", style="Field.TLabel")
        self.batch_slot_entry = Entry(self.batch_slot_var)
        self.batch_count_label = Label("每箱格数", style="Field.TLabel")
        self.batch_count_entry = Entry(self.batch_slots_per_page_var)
        self.batch_delay_label = Label("切换等待", style="Field.TLabel")
        self.batch_delay_spinbox = Spinbox(self.batch_delay_var, 1.5, 8.0, 0.5)
        self.batch_seconds_label = Label("秒", style="Muted.TLabel")
        self.batch_load_label = Label("OCR 负载", style="Field.TLabel")
        self.ocr_performance_combo = Combobox(self.ocr_performance_var, ("省资源", "平衡", "快速"))
        self.ocr_performance_combo.bind("<<ComboboxSelected>>", self._on_ocr_performance_changed)
        self.batch_start_button = Button("开始连续扫描", self.start_batch_scan, "Primary.TButton")
        self.batch_stop_button = Button("停止", self.stop_batch_scan, "Danger.TButton")
        self.batch_stop_button.configure(state="disabled")
        self.batch_identify_button = Button("识别当前精灵", self.force_scan_current_slot)
        self.batch_account_label = Label("当前账号", style="Field.TLabel")
        self.batch_account_combo = Combobox(self.account_var, ("主账号",), editable=True)
        self.batch_add_account_button = Button("+", self.open_add_account_dialog)
        self.batch_parameters_button = Button("收起参数", self.toggle_batch_parameters)
        self.batch_help_label = Label(
            "首次画面稳定后自动 OCR；按回车保存。保存后的下一格为空时，可在录入节奏卡按 Space 跳过；到点强制 OCR，未切换时按 F8 重新计时。",
            style="Muted.TLabel", wrap=True,
        )
        self.batch_parameter_widgets = (
            self.batch_page_label, self.batch_page_entry, self.batch_slot_label, self.batch_slot_entry,
            self.batch_count_label, self.batch_count_entry, self.batch_delay_label, self.batch_delay_spinbox,
            self.batch_seconds_label, self.batch_load_label, self.ocr_performance_combo, self.batch_help_label,
        )
        self.batch_parameters_compact = False
        params = QGridLayout()
        params.setHorizontalSpacing(6)
        for index, widget in enumerate(self.batch_parameter_widgets[:-1]):
            params.addWidget(widget, 0, index)
        actions = QHBoxLayout()
        for widget in (self.batch_start_button, self.batch_stop_button, self.batch_identify_button, self.batch_account_label,
                       self.batch_account_combo, self.batch_add_account_button):
            actions.addWidget(widget)
        actions.addStretch(1)
        actions.addWidget(self.batch_parameters_button)
        batch_body = Frame()
        batch_rows = QVBoxLayout(batch_body)
        batch_rows.setContentsMargins(0, 0, 0, 0)
        batch_rows.addLayout(params)
        batch_rows.addLayout(actions)
        batch_rows.addWidget(self.batch_help_label)
        self.batch_frame = window_frame("连续识别（逐只）", batch_body)
        rows.addWidget(self.batch_frame)
        return holder

    def _build_capture_panel(self) -> QWidget:
        header = QHBoxLayout()
        for text, command in (
            ("适合窗口", self.fit_preview),
            ("1:1", lambda: self.fit_preview(actual_size=True)),
            ("+", lambda: self._adjust_preview_height(60)),
            ("－", lambda: self._adjust_preview_height(-60)),
        ):
            header.addWidget(Button(text, command))
        header.addStretch(1)
        header.addWidget(Button("弹出预览", self.open_preview_zoom))
        self.canvas = Canvas(background=PIXEL_UI_COLORS["preview"])
        self.canvas.setMinimumSize(220, 180)
        self.canvas.bind("<MouseWheel>", lambda e: (self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"), "break")[1])
        self.canvas.bind("<ButtonPress-1>", self.start_roi)
        self.canvas.bind("<B1-Motion>", self.drag_roi)
        self.canvas.bind("<ButtonRelease-1>", self.finish_roi)
        self.canvas.bind("<Double-Button-1>", self.open_preview_zoom)
        self.canvas.bind("<Configure>", self._schedule_preview_redraw)
        self.left_panel = window_frame("实时预览", header, self.canvas)
        return self.left_panel

    def _build_current_tab(self) -> QWidget:
        self.current_form_header = Frame()
        header_row = QHBoxLayout(self.current_form_header)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.addWidget(Label("识别字段已收起 · 摘要、保存状态和 OCR 置信度保持可见", style="Field.TLabel"), 1)
        self.current_form_toggle_button = Button("展开编辑字段", self.toggle_current_form)
        header_row.addWidget(self.current_form_toggle_button)
        self.current_form_header.hide()

        form_body = Frame()
        grid = QGridLayout(form_body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(4)
        self.account_combo = Combobox(self.account_var, ("主账号",), editable=True)
        self.current_species_entry = Entry(self.species_var)
        self.material_alpha_combo = Combobox(self.alpha_var, ("普通", "头目"))
        self.material_alpha_combo.bind("<<ComboboxSelected>>", self._on_material_alpha_changed)
        self.current_nature_entry = Entry(self.nature_var)
        self.current_ability_entry = Entry(self.ability_var)
        self.current_moves_entry = Entry(self.moves_var)
        cells = (
            (0, 0, Label("账号/角色", style="Field.TLabel")), (0, 1, self.account_combo),
            (0, 2, Label("仓库页", style="Field.TLabel")), (0, 3, Entry(self.page_var)),
            (0, 4, Label("格子", style="Field.TLabel")), (0, 5, Entry(self.slot_var)),
            (1, 0, Label("精灵名字", style="Field.TLabel")), (1, 3, Label("性别", style="Field.TLabel")),
            (1, 4, Combobox(self.gender_var, ("F", "M", "N"))),
            (2, 0, Label("个体值", style="Field.TLabel")), (2, 3, Label("素材类别", style="Field.TLabel")), (2, 4, self.material_alpha_combo),
            (3, 0, Label("性格", style="Field.TLabel")), (3, 3, Checkbutton("梦特潜力已解锁", self.hidden_ability_var)),
            (4, 0, Label("当前特性", style="Field.TLabel")), (4, 3, Label("技能", style="Field.TLabel")), (4, 4, self.current_moves_entry),
        )
        for row, col, widget in cells:
            grid.addWidget(widget, row, col, 1, 2 if col == 4 else 1)
        grid.addWidget(self.current_species_entry, 1, 1, 1, 2)
        grid.addWidget(Entry(self.iv_var), 2, 1, 1, 2)
        grid.addWidget(self.current_nature_entry, 3, 1, 1, 2)
        grid.addWidget(self.current_ability_entry, 4, 1, 1, 2)
        self.current_form_help_label = Label("F=母，M=公，N=无性别；蛋组会根据名字自动填写。", style="Muted.TLabel")
        grid.addWidget(self.current_form_help_label, 5, 0, 1, 6)
        cosmetic_row = QHBoxLayout()
        grid.addLayout(cosmetic_row, 6, 0, 1, 6)
        self._build_cosmetic_row(cosmetic_row)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(4, 1)
        self.current_form = window_frame("当前识别结果", form_body)
        self._install_inventory_autocomplete()

        self.current_actions = Frame()
        actions = QHBoxLayout(self.current_actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addWidget(Button("识别当前截图", self.ocr_current, "Primary.TButton"))
        self.save_monster_button = Button("保存/更新并标记已核对", self.save_current_monster, "Teal.TButton")
        actions.addWidget(self.save_monster_button)
        actions.addWidget(Button("清空结果", self.clear_current))
        actions.addStretch(1)
        self.ocr_confidence_label = Label(textvariable=self.ocr_confidence_var)
        actions.addWidget(self.ocr_confidence_label)

        self.ocr_species_panel = Frame()
        species_row = QHBoxLayout(self.ocr_species_panel)
        species_row.setContentsMargins(0, 0, 0, 0)
        species_row.addWidget(Label("名字待核对", style="Field.TLabel"))
        self.ocr_species_combo = Combobox(self.ocr_species_choice_var)
        self.ocr_species_combo.bind("<<ComboboxSelected>>", self._select_ocr_species_candidate)
        species_row.addWidget(self.ocr_species_combo, 1)
        species_row.addWidget(Button("手动填写", self._edit_ocr_species))
        self.ocr_species_panel.hide()
        self.raw_text_box = Text(height=4)
        self.batch_cycle_title_label = Label(textvariable=self.batch_cycle_title_var, style="Field.TLabel")
        self.batch_cycle_value_label = Label(textvariable=self.batch_cycle_value_var)
        self.batch_cycle_value_label.setObjectName("CycleValue")
        self.batch_cycle_hint_label = Label(textvariable=self.batch_cycle_hint_var, style="Muted.TLabel", wrap=True)
        self.batch_retry_button = Button("重新开始倒计时（F8）", self.restart_batch_countdown)
        self.batch_retry_button.configure(state="disabled")
        self.batch_skip_button = Button("下一格为空：跳过（Space）", self.skip_batch_location)
        self.batch_skip_button.configure(state="disabled")
        self.batch_cycle_panel = window_frame("", self.batch_cycle_title_label, self.batch_cycle_value_label, self.batch_cycle_hint_label,
                                              self.batch_retry_button, self.batch_skip_button, red=True)
        self.batch_cycle_panel.setMinimumWidth(220)
        self.current_summary_body = Frame()
        summary_row = QHBoxLayout(self.current_summary_body)
        summary_row.setContentsMargins(0, 0, 0, 0)
        summary_row.addWidget(self.raw_text_box, 3)
        summary_row.addWidget(self.batch_cycle_panel, 2)
        self.raw_text = window_frame("识别摘要", self.ocr_species_panel, self.current_summary_body)

        self.current_tab = Frame()
        column = QVBoxLayout(self.current_tab)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        for widget in (self.current_form_header, self.current_form, self.current_actions, self.raw_text):
            column.addWidget(widget)
        column.addStretch(1)
        self.right_panel = self.current_tab
        return self.current_tab

    def _build_cosmetic_row(self, row: QHBoxLayout) -> None:
        def toggle() -> None:
            if not self.has_particles_var.get():
                self.current_particles = []
                self.current_particle_label_var.set("")
        row.addWidget(Checkbutton("带粒子", self.has_particles_var, toggle))
        row.addWidget(Button("多粒子 / 选择粒子…", self._edit_current_particles))
        row.addWidget(Checkbutton("时装精灵", self.costume_var))
        row.addWidget(Label(textvariable=self.current_particle_label_var, style="Muted.TLabel", wrap=True), 1)

    def _install_inventory_autocomplete(self) -> None:
        """QCompleter fed by the same providers the Tk popup used, refreshed as the user types."""
        def species(query: str) -> list[str]:
            return [record.display_name for record in self.species_db.search(query, limit=30)]

        def natures(query: str) -> list[str]:
            key = query.strip().lower()
            return [nature.chinese for nature in legacy.NATURES if key in nature.chinese or key in nature.english.lower()]

        def abilities(query: str) -> list[str]:
            record = self.species_db.get(self.species_var.get(), fuzzy=True)
            if record is None:
                return []
            key = query.strip().lower()
            found = self.reference_db.abilities_for_species(record.id)
            values = [str(item.get("canonical", "")) for kind in ("normal", "hidden") for item in found.get(kind, ()) if str(item.get("canonical", ""))]
            return [value for value in dict.fromkeys(values) if key in value.lower()]

        for entry, provider in ((self.current_species_entry, species), (self.current_nature_entry, natures), (self.current_ability_entry, abilities)):
            model = QStringListModel(entry)
            completer = QCompleter(model, entry)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            entry.setCompleter(completer)
            entry.textEdited.connect(lambda text, m=model, p=provider: m.setStringList(p(text) if text.strip() else []))

    # ---- inventory workspace ----
    def _apply_inventory_action_layout(self, mode: str) -> None:
        return None

    def _resize_inventory_action_bar(self, event=None) -> None:
        return None

    def _build_inventory_workspace(self) -> None:
        filters = QGridLayout()
        filters.setHorizontalSpacing(6)
        filter_entry = Entry(self.inventory_filter_var)
        filter_entry.setPlaceholderText("搜索种类、性格、个体值、仓位、粒子…")
        filter_entry.textEdited.connect(lambda _text: self.refresh_inventory_tree())
        status_filter = Combobox(self.inventory_status_filter_var, ("全部状态", "已审核", "未审核"))
        type_filter = Combobox(self.inventory_type_filter_var, ("全部类别", "普通", "头目"))
        self.inventory_account_filter = Combobox(self.inventory_account_filter_var, ("全部账号",))
        for combo in (status_filter, type_filter, self.inventory_account_filter):
            combo.bind("<<ComboboxSelected>>", lambda _event: self.refresh_inventory_tree())
        for col, widget in enumerate((Label("搜索", style="Field.TLabel"), filter_entry, Label("核对状态", style="Field.TLabel"), status_filter,
                                      Label("类别", style="Field.TLabel"), type_filter, Label("账号", style="Field.TLabel"), self.inventory_account_filter)):
            filters.addWidget(widget, 0, col)
        filters.setColumnStretch(1, 1)
        ordering = QHBoxLayout()
        self.inventory_account_order_button = Button("账号排序", self.open_account_order_dialog)
        self.inventory_reorder_button = Button("重新排列", self.reorder_inventory)
        ordering.addWidget(self.inventory_account_order_button)
        ordering.addWidget(self.inventory_reorder_button)
        ordering.addWidget(Label("按账号、仓库页、行、列排列", style="Muted.TLabel"))
        ordering.addStretch(1)
        self.inventory_action_bar = Frame()
        bar = QHBoxLayout(self.inventory_action_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        self.inventory_refresh_button = Button("刷新列表", self.refresh_inventory_tree)
        self.inventory_select_all_button = Button("全选当前结果", self.select_all_inventory)
        self.inventory_duplicate_button = Button("重复检查", self.check_inventory_duplicates, "Primary.TButton")
        self.inventory_game_import_button = Button("导入ZIP", self.import_game_dump, "Primary.TButton")
        self.inventory_export_button = Button("导出 JSON", self.export_inventory)
        self.inventory_import_button = Button("导入 JSON", self.import_inventory)
        self.inventory_undo_button = Button("撤销删除", self.undo_last_inventory_delete)
        self.inventory_review_button = Button("标记已审核", self.mark_selected_inventory_reviewed)
        self.inventory_delete_button = Button("删除选中", self.delete_selected_inventory, "Danger.TButton")
        for button in (self.inventory_refresh_button, self.inventory_select_all_button, self.inventory_duplicate_button, self.inventory_game_import_button,
                       self.inventory_export_button, self.inventory_import_button, self.inventory_undo_button, self.inventory_review_button):
            bar.addWidget(button)
        bar.addStretch(1)
        bar.addWidget(self.inventory_delete_button)
        self.inventory_summary_label = Label(textvariable=self.inventory_summary_var, style="Muted.TLabel")
        self.inventory_selection_label = Label(textvariable=self.inventory_selection_var, style="InfoBanner.TLabel")
        info = QHBoxLayout()
        info.addWidget(self.inventory_summary_label, 1)
        info.addWidget(self.inventory_selection_label)
        controls = window_frame("库存检索与操作", filters, ordering, self.inventory_action_bar, info)

        columns = ("account", "position", "status", "species", "gender", "alpha", "hidden", "nature", "ivs", "groups", "moves", "confidence", "cosmetics")
        headings = ("账号", "位置（页-行,列）", "状态", "种类", "性别", "类别", "梦特", "性格", "个体值", "蛋组", "技能", "OCR", "粒子 / 时装")
        widths = (82, 112, 60, 96, 70, 56, 60, 60, 120, 100, 150, 52, 180)
        self.inventory_tree = Treeview(columns, selectmode="extended")
        for column, heading, width in zip(columns, headings, widths):
            self.inventory_tree.heading(column, text=heading)
            self.inventory_tree.column(column, width=width)
        self.inventory_tree.tag_configure("pending", background=PIXEL_UI_COLORS["warning_soft"], foreground=PIXEL_UI_COLORS["warning_text"])
        self.inventory_tree.tag_configure("verified", background=PIXEL_UI_COLORS["surface"], foreground=PIXEL_UI_COLORS["ink"])
        self.inventory_tree.bind("<Double-Button-1>", self.edit_inventory_selected)
        self.inventory_tree.bind("<<TreeviewSelect>>", self._on_inventory_selection_changed)
        table = window_frame("素材库存", self.inventory_tree)

        page = Frame()
        self.inventory_tab = page
        column = QVBoxLayout(page)
        column.setContentsMargins(12, 8, 12, 12)
        column.setSpacing(8)
        column.addWidget(controls)
        column.addWidget(table, 1)
        self._add_workspace("inventory", page)

    # ---- planner workspace ----
    def _bar(self, *widgets, stretch_index: int | None = None) -> Frame:
        frame = Frame()
        row = FlowLayout(frame)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        for index, widget in enumerate(widgets):
            if widget is None:
                row.addStretch()
            else:
                row.addWidget(widget, 1 if index == stretch_index else 0)
        return frame

    def _build_cosmetic_planning(self, form=None) -> Frame:
        return self._bar(Button("粒子 / 时装规则…", self._edit_cosmetic_planning),
                         Label(textvariable=self.target_cosmetic_summary_var, style="Muted.TLabel", wrap=True), stretch_index=1)

    def _build_planner_workspace(self) -> None:
        body = Frame()
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(5)
        self.target_mode_species_btn = Button("按精灵", lambda: self._set_target_mode("按精灵"), "Primary.TButton")
        self.target_mode_species_btn.setCheckable(True)
        self.target_mode_species_btn.setChecked(True)
        self.target_mode_group_btn = Button("按蛋组", lambda: self._set_target_mode("按蛋组"))
        self.target_mode_group_btn.setCheckable(True)

        self.target_species_entry = Entry(self.target_species_var)
        self.target_species_entry.setPlaceholderText("输入中文名、英文名或图鉴编号")
        self.target_species_entry.textEdited.connect(lambda _text: self.search_target_species())
        self.target_species_entry.returnPressed.connect(self.confirm_first_species_result)

        self.target_egg_group_combo = Combobox(self.target_egg_group_var, legacy.BREEDABLE_EGG_GROUPS)
        self.target_egg_group_combo.bind("<<ComboboxSelected>>", self._on_target_egg_group_changed)
        self.target_allow_cross_group_check = Checkbutton(
            "允许跨蛋组",
            self.target_allow_cross_group_var,
            self._update_egg_group_info,
        )
        self.target_egg_gender_combo = Combobox(self.target_egg_gender_var, ("不限", "雄性", "雌性"))
        self.target_egg_gender_combo.bind("<<ComboboxSelected>>", self._on_egg_gender_changed)
        self.egg_group_controls = self._bar(
            self.target_egg_group_combo,
            Label("成品性别", style="Field.TLabel"),
            self.target_egg_gender_combo,
            self.target_allow_cross_group_check,
        )
        self.egg_group_controls.hide()

        target_bar = self._bar(
            self.target_mode_species_btn,
            self.target_mode_group_btn,
            self.target_species_entry,
            self.egg_group_controls,
            stretch_index=2,
        )
        self.target_info_label = Label(textvariable=self.target_info_var, style="Muted.TLabel", wrap=True)
        grid.addWidget(Label("孵蛋目标", style="Field.TLabel"), 0, 0)
        grid.addWidget(target_bar, 0, 1, 1, 4)
        grid.addWidget(self.target_info_label, 0, 5, 1, 3)
        self.target_species_list = Listbox(height=5)
        self.target_species_list.bind("<Double-Button-1>", self.confirm_species_result)
        self.target_species_list.bind("<Return>", self.confirm_species_result)
        self.target_species_hint = Label("双击一项确认目标精灵", style="Warning.TLabel")
        grid.addWidget(self.target_species_hint, 1, 0)
        grid.addWidget(self.target_species_list, 1, 1, 1, 7)
        self.target_species_list.hide()
        self.target_species_hint.hide()

        nature_entry = Entry(self.target_nature_var)
        nature_entry.setReadOnly(True)
        grid.addWidget(Label("目标性格", style="Field.TLabel"), 2, 0)
        grid.addWidget(nature_entry, 2, 1)
        grid.addWidget(Button("选择性格…", self.open_nature_picker), 2, 2)
        grid.addWidget(Label(textvariable=self.target_nature_info_var, style="Muted.TLabel"), 2, 3, 1, 5)

        iv_row = QHBoxLayout()
        for stat, variable in zip(legacy.STATS, self.target_iv_vars):
            cell = QVBoxLayout()
            cell.addWidget(Label(stat, style="Field.TLabel"), 0, Qt.AlignmentFlag.AlignHCenter)
            entry = Entry(variable)
            entry.setFixedWidth(52)
            entry.setAlignment(Qt.AlignmentFlag.AlignCenter)
            entry.editingFinished.connect(lambda target=variable: target.set(self._clamp_target_iv_text(target.get())))
            cell.addWidget(entry)
            iv_row.addLayout(cell)
        iv_row.addWidget(Label("留空或 X = 任意", style="Muted.TLabel"), 0, Qt.AlignmentFlag.AlignBottom)
        iv_row.addStretch(1)
        grid.addWidget(Label("目标个体值", style="Field.TLabel"), 3, 0)
        grid.addLayout(iv_row, 3, 1, 1, 7)

        self.target_alpha_combo = Combobox(self.target_alpha_var, ("普通", "头目"))
        self.target_alpha_combo.bind("<<ComboboxSelected>>", self._on_target_alpha_changed)
        grid.addWidget(Label("目标类别", style="Field.TLabel"), 4, 0)
        grid.addWidget(self.target_alpha_combo, 4, 1)
        grid.addWidget(Label("自动蛋组", style="Field.TLabel"), 4, 2)
        grid.addWidget(Label(textvariable=self.target_groups_var, style="InfoBanner.TLabel"), 4, 3, 1, 3)
        self.species_ref_button = Button("查看分布与遗传技能", self.open_species_reference)
        grid.addWidget(self.species_ref_button, 4, 6, 1, 2)

        self.target_hidden_ability_check = Checkbutton("成品保留梦特", self.target_hidden_ability_var, self._on_target_hidden_ability_changed)
        self.egg_move_picker_button = Button("选择遗传技能…", self.open_egg_move_picker)
        grid.addWidget(self._bar(self.target_hidden_ability_check, Label(textvariable=self.target_hidden_ability_hint_var, style="Muted.TLabel"),
                                 self.egg_move_picker_button,
                                 Label(textvariable=self.target_egg_moves_var, style="InfoBanner.TLabel"), stretch_index=3), 5, 0, 1, 8)

        rules_body = Frame()
        rules = QGridLayout(rules_body)
        rules.setContentsMargins(0, 0, 0, 0)
        self.target_gender_lock_check = Checkbutton("锁定成品性别", self.target_lock_gender_var, self._on_gender_lock_changed)
        self.target_gender_combo = Combobox(self.target_gender_var, ("雌性", "雄性"))
        self.target_allow_alpha_materials_check = Checkbutton("普通目标允许使用头目素材", self.target_allow_alpha_materials_var)
        self.target_intermediate_gender_combo = Combobox(self.target_intermediate_gender_strategy_var, ("智能锁定", "全程锁定", "尽量不锁"))
        self.target_intermediate_gender_combo.bind("<<ComboboxSelected>>", self._on_intermediate_gender_strategy_changed)
        rules.addWidget(Checkbutton("全程锁性格（不变石链）", self.target_lock_nature_var, self._on_nature_lock_changed), 0, 0)
        rules.addWidget(self.target_gender_lock_check, 0, 1)
        rules.addWidget(self.target_gender_combo, 0, 2)
        rules.addWidget(Checkbutton("优先使用库存百变怪", self.target_allow_ditto_var), 0, 3)
        rules.addWidget(self.target_allow_alpha_materials_check, 1, 0, 1, 2)
        rules.addWidget(Label(textvariable=self.target_alpha_material_hint_var, style="Muted.TLabel", wrap=True), 1, 2, 1, 4)
        rules.addWidget(Checkbutton("允许百变怪转母", self.target_convert_mother_with_ditto_var), 2, 0)
        lower_check = Checkbutton("转母可用低一档百变怪", self.target_allow_lower_ditto_var)
        self._bind_lower_ditto_check(lower_check)
        rules.addWidget(lower_check, 2, 1, 1, 2)
        rules.addWidget(Label("仅限能保住原有目标个体值的配对，可低于下限 1V。", style="Muted.TLabel", wrap=True), 2, 3, 1, 3)
        rules.addWidget(Label("中间性别", style="Field.TLabel"), 3, 0)
        rules.addWidget(self.target_intermediate_gender_combo, 3, 1)
        rules.addWidget(Label(textvariable=self.target_gender_strategy_hint_var, style="Muted.TLabel", wrap=True), 3, 2, 1, 4)
        rules.addWidget(Label("库存优先＝少补素材；步骤优先＝少孵化次数。中间性别策略不会改变成品性别要求。", style="Muted.TLabel", wrap=True), 4, 0, 1, 6)
        rules.setColumnStretch(5, 1)
        self.planner_rules_frame = window_frame("高级规划规则", rules_body)
        grid.addWidget(self.planner_rules_frame, 6, 0, 1, 8)
        grid.addWidget(self._build_cosmetic_planning(), 7, 0, 1, 8)
        for column in (1, 3, 4):
            grid.setColumnStretch(column, 1)
        self.planner_form = window_frame("目标与约束", body)
        self._on_target_alpha_changed()
        self.planner_rules_frame.hide()

        self.planner_details_toggle_button = Button("收起目标与说明", self._toggle_planner_details)
        self.planner_collapsed_bar = self._bar(Label(textvariable=self.plan_compact_summary_var, style="InfoBanner.TLabel"),
                                               self.planner_details_toggle_button, stretch_index=0)

        self.generate_plan_button = Button("生成规划方案", self.generate_plan, "Primary.TButton")
        self.cancel_plan_button = Button("取消计算", self.cancel_plan_calculation)
        self.cancel_plan_button.hide()
        self.activate_plan_button = Button("启用最佳方案", self.activate_best_plan, "Teal.TButton")
        self.complete_step_button = Button("完成下一步并核销父母", self.complete_next_step, "Teal.TButton")
        self.undo_step_button = Button("撤销上一次核销", self.undo_last_step, "Danger.TButton")
        self.detach_plan_map_button = Button("独立查看路线", self.open_detached_plan_map)
        self.planner_rules_button = Button("高级规则", self._toggle_planner_rules)
        self.plan_progress = Progressbar()
        self.plan_progress.hide()
        self.planner_actions = self._bar(self.generate_plan_button, self.cancel_plan_button, self.activate_plan_button, self.complete_step_button,
                                         self.undo_step_button, None, self.plan_progress, self.planner_rules_button, self.detach_plan_map_button)
        self.plan_view_label = Label("", style="Warning.TLabel")
        self.assign_mother_button = Button("提前确认补购母体物种…", self.open_mother_species_picker, "Warning.TButton")
        self.assign_mother_button.hide()
        self.clear_current_plan_button = Button("清除当前规划与路线", self.clear_current_plan, "Danger.TButton")
        view_bar = self._bar(Button("查看正在执行", lambda: self._set_plan_view("active")), Button("预览新建议（只读）", lambda: self._set_plan_view("proposal")),
                             self.plan_view_label, self.assign_mother_button, None, self.clear_current_plan_button)
        def rule_field(text, variable, choices, hint):
            group = Frame()
            row = QHBoxLayout(group)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            row.addWidget(Label(text, style="Field.TLabel"))
            combo = Combobox(variable, choices)
            combo.setToolTip(hint)
            row.addWidget(combo)
            return group

        cost_bar = self._bar(
            Button("成本与报价", self.open_cost_dialog),
            rule_field("计算策略", self.target_strategy_var, ("库存优先", "步骤优先", "省钱规划"), "选择比较路线的方式"),
            rule_field("库存最低 V 数", self.target_inventory_min_v_var, legacy.V_MIN_CHOICES, "只数六项中的 31。低于此值的库存不参与常规配对。"),
            rule_field("补购最低 V 数", self.target_purchase_min_v_var, legacy.V_MIN_CHOICES, "独立于库存；不限时仍可补购 1V。"),
            rule_field("补购最高 V 数", self.target_purchase_max_v_var, legacy.V_MAX_CHOICES, "自动上限为成品减 2V，不低于补购最低值及普通 1V、头目 2V。"),
            None,
        )
        self.next_step_gender_combo = Combobox(self.next_step_gender_var, ("自动", "不锁", "锁母", "锁公"))
        self.next_step_gender_combo.bind("<<ComboboxSelected>>", self._on_next_step_gender_override)
        self.mark_step_progress_button = Button("标记孵化中", self._toggle_selected_plan_step_in_progress)
        self.early_nature_button = Button("提前爆出目标性格", lambda: self.complete_next_step(early_nature_hit=True))
        self.early_nature_button.hide()
        self.next_step_gender_frame = self._bar(Label("下一步性别", style="Field.TLabel"), self.next_step_gender_combo,
                                                Label(textvariable=self.next_step_gender_hint_var, style="Muted.TLabel", wrap=True),
                                                self.early_nature_button, self.mark_step_progress_button, stretch_index=2)
        self.next_step_gender_frame.hide()
        self.plan_status_label = Label(textvariable=self.plan_status_var, style="StatusInfo.TLabel", wrap=True)
        self.plan_summary_label = Label(textvariable=self.plan_summary_var, style="InfoBanner.TLabel", wrap=True)
        self.plan_purchase_label = Label(textvariable=self.plan_purchase_var, style="Muted.TLabel", wrap=True)
        self.undo_plan_exclusion_button = Button("撤销上一次本次禁用", self.undo_last_plan_exclusion)
        self.clear_plan_exclusions_button = Button("恢复全部并重算", self.clear_plan_exclusions)
        self.plan_exclusion_frame = self._bar(Label(textvariable=self.plan_exclusion_var, style="Warning.TLabel", wrap=True),
                                              self.undo_plan_exclusion_button, self.clear_plan_exclusions_button, stretch_index=0)
        self.plan_exclusion_frame.hide()
        self.plan_route_summary = window_frame("", self.plan_summary_label, self.plan_purchase_label, self.plan_exclusion_frame)

        self.plan_map = QtBreedingRouteView(
            colors=PIXEL_UI_COLORS,
            font_family=self.ui_font[0],
            on_step_activate=self._activate_plan_step_number,
            on_step_select=self._select_plan_step_number,
            on_step_progress_toggle=self._toggle_plan_step_in_progress,
            on_completed_sources_toggle=self._toggle_completed_step_sources,
            on_material_exclude=self.exclude_plan_material,
        )
        controls = window_frame("", self.planner_actions, view_bar, cost_bar, self.next_step_gender_frame)

        page = Frame()
        self.planner_tab = page
        column = QVBoxLayout(page)
        column.setContentsMargins(12, 8, 12, 12)
        column.setSpacing(8)
        for widget in (self.planner_collapsed_bar, self.planner_form, controls, self.plan_status_label, self.plan_route_summary):
            column.addWidget(widget)
        route_frame = window_frame("路线", self.plan_map)
        column.addWidget(route_frame)
        self._update_plan_action_states()
        area = self._scrollable(page)
        # One screen tall: scrolled down to it, the whole map/board and its scrollbars are visible,
        # however long the form and report above are (they used to squeeze the text steps away).
        self.plan_route_height = ViewportHeight(area, route_frame, margin=20, minimum=520)
        self._add_workspace("planner", area)

    # ---- author page ----
    def _build_author_workspace(self) -> None:
        from PIL import Image
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QIcon

        from .tk_widgets import PhotoImage

        row = QHBoxLayout()
        message = Label("制作不易，请作者喝杯咖啡\n量力而行，有问题请反馈。")
        message.setStyleSheet("font-size: 24px;")
        row.addWidget(message, 1)
        for title, asset_name in (("微信码", "donation-wechat.png"), ("支付宝码", "donation-alipay.jpg")):
            try:
                with Image.open(legacy.BASE_DIR / "assets" / asset_name) as source:
                    image = source.convert("RGB")
                    image.thumbnail((96, 120), Image.Resampling.LANCZOS)
            except (FileNotFoundError, OSError):
                row.addWidget(Label(f"{title}缺失", style="Warning.TLabel"))
                continue
            button = Button(title, lambda name=asset_name, label=title: self.open_donation_qr(name, label))
            pixmap = PhotoImage(image).pixmap
            button.setIcon(QIcon(pixmap))
            button.setIconSize(QSize(pixmap.width(), pixmap.height()))
            button.setStyleSheet("padding: 8px; text-align: center;")
            row.addWidget(button)
        page = Frame()
        self.author_page = page
        column = QVBoxLayout(page)
        column.setContentsMargins(12, 8, 12, 12)
        column.addWidget(window_frame("作者的话", row))
        column.addStretch(1)
        self._add_workspace("author", page)
