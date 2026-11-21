"""Qt host for BulkCaptureWorkspace: 1-20 batch recognition and optional review (reuses bulk_views.py)."""
from __future__ import annotations

from dataclasses import asdict
import queue
import uuid

from PIL import ImageOps
from PySide6.QtCore import QStringListModel, Qt
from PySide6.QtWidgets import QCompleter, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from . import tk_shim

tk_shim.install()

import bulk_views  # noqa: E402
from bulk_ocr import BulkResult, validate_roi  # noqa: E402
from bulk_session import BulkSessionStore  # noqa: E402
from capture import capture_window  # noqa: E402
from cosmetics import particle_names  # noqa: E402
from nature_data import NATURES  # noqa: E402
from species_data import get_species_database  # noqa: E402

from .app_dialogs import ChildWindow, open_particle_picker  # noqa: E402
from .compat import BooleanVar, StringVar, messagebox  # noqa: E402
from .preview_dialog import QtPreviewZoomWindow  # noqa: E402
from .route_views import _StopInit, _TkHost  # noqa: E402
from .tk_widgets import Button, Checkbutton, Combobox, Entry, Frame, Label, Notebook, PhotoImage, Treeview  # noqa: E402
from .widgets import window_frame  # noqa: E402


class QtBulkCaptureWorkspace(_TkHost, _StopInit, bulk_views.BulkCaptureWorkspace):
    def __init__(
        self,
        parent,
        *,
        directory,
        accounts,
        get_processor,
        inference_lock,
        on_import,
        get_inventory=None,
        on_update=None,
        on_refresh=None,
    ) -> None:
        _TkHost.__init__(self, parent)
        self.store = BulkSessionStore(directory)
        self.get_processor, self.inference_lock, self.on_import = get_processor, inference_lock, on_import
        self.get_inventory, self.on_update = get_inventory, on_update
        self.on_refresh = on_refresh
        self.recognition_previous = None
        self.session_id = str(uuid.uuid4())
        self.images = {}
        self.rois = {}
        self.roi_sizes = {}
        self.result = BulkResult()
        self.stale = False
        self.busy = False
        self.request = 0
        self.messages = queue.Queue()
        self.poll_id = None
        self.preview = None
        self.editor = None
        self.photos = {}
        self.windows = []
        self.loading = True
        self.preferred_count = 20

        self.account = StringVar(value=accounts[0] if accounts else "主账号")
        self.page = StringVar(value="1")
        self.start = StringVar(value="1")
        self.count = StringVar(value="20")
        self.order_confirmed = BooleanVar(value=False)
        self.auto_import = BooleanVar(value=True)
        self.status = StringVar(value="先读取仓库网格，再读取放生确认列表。")
        self.range_text = StringVar(value="")
        self.summary = StringVar(value="识别后直接入库，其他资料可随时补充。")
        self.source_text = {kind: StringVar(value="未载入") for kind in ("warehouse", "release")}

        self._build(accounts)
        try:
            state = self.store.load()
            if state:
                self._restore(state)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.session_id = str(uuid.uuid4())
            self.images, self.rois = {}, {}
            self.result = BulkResult()
            self.stale = False
            self.status.set(f"旧草稿读取失败，原文件保留：{error}")
        self.loading = False
        for variable in (self.account, self.page, self.start, self.count):
            variable.trace_add("write", self._parameters_changed)
        self.count.trace_add("write", self._count_changed)
        self.order_confirmed.trace_add("write", lambda *_: self._save())
        self.auto_import.trace_add("write", lambda *_: self._save())
        self._range()
        self._refresh()
        self.poll_id = self.after(100, self._poll)

    def _build(self, accounts) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        self.tabs = Notebook()
        outer.addWidget(self.tabs, 1)

        self.input_page = Frame()
        self.input_page.setObjectName("TabPage")
        self.review_page = Frame()
        self.review_page.setObjectName("TabPage")
        self.tabs.add(self.input_page, text="1 位置与截图")
        self.tabs.add(self.review_page, text="2 结果与补充资料")

        # ---- Tab 1: parameters & screenshots ----
        input_col = QVBoxLayout(self.input_page)
        input_col.setContentsMargins(10, 10, 10, 10)
        input_col.setSpacing(8)

        params_grid = QGridLayout()
        params_grid.setHorizontalSpacing(8)
        params_grid.setVerticalSpacing(6)
        self.account_combo = Combobox(self.account, accounts or ["主账号"], editable=True)
        entries = (
            ("账号", self.account_combo),
            ("仓库页", Entry(self.page)),
            ("起始格", Entry(self.start)),
            ("数量", Entry(self.count)),
        )
        for index, (label, widget) in enumerate(entries):
            row, col = index // 2, (index % 2) * 2
            params_grid.addWidget(Label(label, style="Field.TLabel"), row, col)
            params_grid.addWidget(widget, row, col + 1)
            params_grid.setColumnStretch(col + 1, 1)
        input_col.addLayout(params_grid)

        input_col.addWidget(Label(textvariable=self.range_text, style="InfoBanner.TLabel", wrap=True))
        input_col.addWidget(Checkbutton("识别后直接入库（未审核，也可作素材）", self.auto_import))

        window_bar = QHBoxLayout()
        window_bar.setSpacing(6)
        window_bar.addWidget(Button("刷新窗口", self.refresh_windows))
        self.window_combo = Combobox()
        window_bar.addWidget(self.window_combo, 1)
        input_col.addLayout(window_bar)

        sources_row = QHBoxLayout()
        sources_row.setSpacing(10)
        self.source_labels = {}
        for kind, title, hint in (
            ("warehouse", "仓库网格", "框选完整 10 列×6 行网格"),
            ("release", "放生确认列表", "只框名单，排除左侧详情和背景"),
        ):
            panel_body = Frame()
            panel_col = QVBoxLayout(panel_body)
            panel_col.setContentsMargins(0, 0, 0, 0)
            panel_col.setSpacing(6)
            panel_col.addWidget(Label(hint, style="Muted.TLabel", wrap=True))
            thumb = Label("载入图片后，点击“框选范围”", wrap=True)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setMinimumSize(240, 140)
            self.source_labels[kind] = thumb
            panel_col.addWidget(thumb, 1)
            panel_col.addWidget(Label(textvariable=self.source_text[kind], style="Muted.TLabel", wrap=True))
            btn_grid = QGridLayout()
            btn_grid.setSpacing(4)
            for idx, (text, command) in enumerate((
                ("截取窗口", lambda k=kind: self.capture(k)),
                ("加载图片", lambda k=kind: self.load_file(k)),
                ("剪贴板", lambda k=kind: self.load_clipboard(k)),
                ("框选范围", lambda k=kind: self.select_roi(k)),
            )):
                btn_grid.addWidget(Button(text, command), idx // 2, idx % 2)
            panel_col.addLayout(btn_grid)
            sources_row.addWidget(window_frame(title, panel_body), 1)
        input_col.addLayout(sources_row, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.recognize_button = Button("识别这一批", self.recognize, "Primary.TButton")
        actions.addWidget(self.recognize_button)
        actions.addWidget(Button("新批次", self.new_batch))
        actions.addWidget(Button("恢复上批", self.restore_previous))
        actions.addStretch(1)
        input_col.addLayout(actions)

        # ---- Tab 2: results & optional review ----
        review_col = QVBoxLayout(self.review_page)
        review_col.setContentsMargins(10, 10, 10, 10)
        review_col.setSpacing(8)

        self.summary_label = Label(textvariable=self.summary, style="InfoBanner.TLabel", wrap=True)
        review_col.addWidget(self.summary_label)

        columns = ("position", "species", "gender", "ivs", "ha", "nature", "extra", "status")
        self.tree = Treeview(columns, selectmode="extended")
        self.tree.setStyleSheet("QTreeView::item { padding: 3px 6px; }")
        for name, title, width in zip(
            columns,
            ("仓位", "名字", "性别", "六项 IV", "梦特", "性格", "头目 / 粒子 / 时装", "核对状态"),
            (84, 105, 50, 155, 72, 74, 175, 115),
        ):
            self.tree.heading(name, text=title)
            self.tree.column(name, width=width, anchor="w" if name in {"species", "extra"} else "center")
        self.tree.bind("<Double-Button-1>", lambda _event: self.edit_selected())
        self.tree.bind("<Control-a>", self.select_all)
        review_col.addWidget(self.tree, 1)

        edit_row = QHBoxLayout()
        edit_row.setSpacing(6)
        edit_row.addWidget(Button("全选", self.select_all))
        edit_row.addWidget(Button("补充资料…", self.edit_selected, "Teal.TButton"))
        edit_row.addWidget(Button("标记已审核", self.confirm_selected))
        edit_row.addStretch(1)
        review_col.addLayout(edit_row)

        bulk_row = QHBoxLayout()
        bulk_row.setSpacing(6)
        bulk_row.addWidget(Label("将所选标为：", style="Field.TLabel"))
        for label, field in (("普通", "is_alpha"), ("无粒子", "has_particles"), ("非时装", "is_costume")):
            bulk_row.addWidget(Button(label, lambda f=field: self.apply_to_selected(f, False)))
        bulk_row.addWidget(Button("性格不登记", lambda: self.apply_to_selected("nature", "")))
        bulk_row.addStretch(1)
        review_col.addLayout(bulk_row)

        review_col.addWidget(Checkbutton("已查看列表与仓库的顺序（可选）", self.order_confirmed))

        final_actions = QHBoxLayout()
        final_actions.setSpacing(8)
        self.retry_button = Button("重新识别这一批", self.recognize)
        self.import_button = Button("直接入库（无需补填）", self.import_selected, "Primary.TButton")
        final_actions.addWidget(self.retry_button)
        final_actions.addStretch(1)
        final_actions.addWidget(self.import_button)
        review_col.addLayout(final_actions)

        outer.addWidget(Label(textvariable=self.status, style="StatusInfo.TLabel", wrap=True))

    def capture(self, kind: str) -> None:
        if self.busy:
            return
        index = self.window_combo.current()
        if not 0 <= index < len(self.windows):
            self.refresh_windows()
            index = self.window_combo.current()
        if not 0 <= index < len(self.windows):
            messagebox.showwarning("没有选择窗口", "请刷新并选择 PokeMMO 窗口。")
            return
        target = self.windows[index]
        root = self.window()
        root.hide()

        def finish() -> None:
            image, error = None, None
            try:
                image = capture_window(target)
            except Exception as exception:
                error = exception
            finally:
                root.showNormal()
            if error:
                messagebox.showerror("截取失败", str(error))
            else:
                try:
                    self.set_source(kind, image)
                    self.select_roi(kind)
                except (OSError, ValueError) as exception:
                    messagebox.showerror("截图保存失败", str(exception))

        self.after(180, finish)

    def select_roi(self, kind: str) -> None:
        if self.busy:
            return
        image = self.images.get(kind)
        if image is None:
            self.status.set("请先载入图片。")
            return
        if self.preview is not None:
            self.preview.close()

        def apply(bounds) -> None:
            try:
                if bounds is None:
                    raise ValueError("请框选完整的识别区域。")
                self.rois[kind] = validate_roi(image, bounds)
                self.stale = bool(self.result.rows)
                self.order_confirmed.set(False)
                self._thumbnail(kind)
                self._refresh()
                self._save()
            except ValueError as error:
                self.status.set(str(error))

        self.preview = QtPreviewZoomWindow(self.window(), image, self.rois.get(kind), apply)
        self.preview.window.title("框选仓库完整网格（10列×6行）" if kind == "warehouse" else "框选放生确认名单（排除背景）")

    def _edit_row(self, row, following) -> None:
        if self.editor is not None and self.editor.winfo_exists():
            self.editor.deiconify()
            self.editor.lift()
            self.editor.focus_force()
            return
        if row.imported:
            self.sync_inventory()

        window = ChildWindow(self.window())
        self.editor = window
        window.title(f"核对第 {row.index} 只 · 第 {self.page.get()} 页第 {row.slot or '?'} 格")
        window.resize(660, 560)
        window.minsize(580, 460)
        window.grab_set()

        evidence_row = QHBoxLayout()
        photos = []
        for kind in ("warehouse", "release"):
            image = self.images.get(kind)
            if image is None or not self.rois.get(kind):
                continue
            cropped = image.crop(self.rois[kind])
            if kind == "release" and row.source_box:
                cropped = cropped.crop(row.source_box)
            elif kind == "warehouse" and row.slot:
                y, x = divmod(row.slot - 1, 10)
                w, h = cropped.width / 10, cropped.height / 6
                cropped = cropped.crop((round(x * w), round(y * h), round((x + 1) * w), round((y + 1) * h)))
            else:
                continue
            photo = PhotoImage(ImageOps.contain(cropped, (280, 70)))
            photos.append(photo)
            pic = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
            pic.setPixmap(photo.pixmap)
            evidence_row.addWidget(pic)
        window.evidence_photos = photos
        if photos:
            evidence_row.addStretch(1)
            window.body.addLayout(evidence_row)

        species = StringVar(value=row.species)
        gender = StringVar(value={"M": "公", "F": "母", "N": "无性别"}.get(row.gender, "未识别"))
        ivs = StringVar(value="/".join("x" if value is None else str(value) for value in row.ivs))
        level = StringVar(value=str(row.level or ""))
        ha = StringVar(value="未识别" if row.hidden_ability is None else "有蓝钻" if row.hidden_ability else "未见蓝钻")
        nature = StringVar(value="未填写" if row.nature is None else row.nature or "未登记（仅作IV素材）")
        alpha = StringVar(value="未填写" if row.is_alpha is None else "头目" if row.is_alpha else "普通")
        costume = StringVar(value="未填写" if row.is_costume is None else "时装" if row.is_costume else "非时装")
        particle = StringVar(value="未填写" if row.has_particles is None else "有粒子" if row.has_particles else "无粒子")
        position = BooleanVar(value=row.position_reviewed)
        selected_particles = list(row.particles)
        particle_text = StringVar(value=particle_names(selected_particles))

        form_grid = QGridLayout()
        form_grid.setHorizontalSpacing(8)
        form_grid.setVerticalSpacing(6)
        definitions = (
            ("名字", species, row.candidates, False),
            ("性别", gender, ("未识别", "公", "母", "无性别"), True),
            ("六项个体值", ivs, None, False),
            ("等级", level, None, False),
            ("梦特", ha, ("未识别", "有蓝钻", "未见蓝钻"), True),
            ("性格", nature, ("未填写", "未登记（仅作IV素材）", *[item.chinese for item in NATURES]), True),
            ("类别", alpha, ("未填写", "普通", "头目"), True),
            ("外观", costume, ("未填写", "非时装", "时装"), True),
            ("粒子", particle, ("未填写", "无粒子", "有粒子"), True),
        )
        species_combo = None
        for index, (label, variable, values, readonly) in enumerate(definitions):
            r, c = index // 2, (index % 2) * 2
            form_grid.addWidget(Label(label, style="Field.TLabel"), r, c)
            if values is None:
                widget = Entry(variable)
            else:
                widget = Combobox(variable, values, editable=not readonly)
            form_grid.addWidget(widget, r, c + 1)
            form_grid.setColumnStretch(c + 1, 1)
            if index == 0:
                species_combo = widget

        database = get_species_database()
        if species_combo is not None and species_combo.lineEdit() is not None:
            model = QStringListModel(species_combo)
            completer = QCompleter(model, species_combo)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            species_combo.lineEdit().setCompleter(completer)
            species_combo.lineEdit().textEdited.connect(
                lambda text: model.setStringList([item.display_name for item in database.search(text, limit=20)] if text.strip() else [])
            )

        def pick_particles() -> None:
            def chosen(values) -> None:
                selected_particles[:] = values
                particle.set("有粒子" if values else "无粒子")
                particle_text.set(particle_names(values))

            open_particle_picker(window, selected_particles, chosen)

        form_grid.addWidget(Button("选择粒子…", pick_particles), 4, 2, 1, 2, Qt.AlignmentFlag.AlignLeft)
        form_box = Frame()
        form_col = QVBoxLayout(form_box)
        form_col.setContentsMargins(0, 0, 0, 0)
        form_col.setSpacing(6)
        form_col.addLayout(form_grid)
        form_col.addWidget(Label(textvariable=particle_text, style="Muted.TLabel", wrap=True))
        form_col.addWidget(Checkbutton("已核对当前仓位与等级（可选）", position))
        form_col.addWidget(
            Label(f"原名字：{row.raw_name or '未读出'}\n仓库等级：{row.warehouse_level or '未读出'}；所有补充项目均可留空。",
                  style="Muted.TLabel", wrap=True)
        )
        window.body.addWidget(window_frame("补充资料", form_box), 1)

        def close() -> None:
            self.editor = None
            window._close_callback = None
            window.destroy()

        def save(complete: bool = False) -> None:
            before = asdict(row)
            parts = ivs.get().replace("／", "/").split("/")
            try:
                parsed_ivs = [None if part.strip().lower() in {"", "x", "?"} else int(part.strip()) for part in parts]
                parsed_level = int(level.get()) if level.get().strip() else None
                if len(parsed_ivs) != 6 or any(value is not None and not 0 <= value <= 31 for value in parsed_ivs):
                    raise ValueError
                if parsed_level is not None and not 1 <= parsed_level <= 100:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("格式不正确", "请填写六项 0～31 的个体值（未知用 x）和 1～100 的等级。")
                return
            record = database.get(species.get().strip())
            row.species = record.display_name if record else species.get().strip()
            row.gender = {"公": "M", "母": "F", "无性别": "N"}.get(gender.get(), "")
            row.ivs, row.level = parsed_ivs, parsed_level
            row.hidden_ability = None if ha.get() == "未识别" else ha.get() == "有蓝钻"
            row.nature = None if nature.get() == "未填写" else "" if nature.get().startswith("未登记") else nature.get()
            row.is_alpha = None if alpha.get() == "未填写" else alpha.get() == "头目"
            row.is_costume = None if costume.get() == "未填写" else costume.get() == "时装"
            row.has_particles = None if particle.get() == "未填写" else particle.get() == "有粒子"
            row.particles = list(selected_particles) if row.has_particles else []
            row.position_reviewed = position.get()
            row.reviewed = bool(complete)
            after = asdict(row)
            changes = {
                name: after[name]
                for name in ("species", "gender", "ivs", "level", "hidden_ability", "nature",
                             "is_alpha", "is_costume", "has_particles", "particles", "position_reviewed", "reviewed")
                if after[name] != before[name]
            }
            try:
                if changes:
                    self._update_imported([row], changes)
            except Exception as error:
                row.__dict__.update(before)
                messagebox.showwarning("资料未保存", str(error))
                return
            self._refresh()
            self._save()
            close()
            if complete and following:
                self.tree.selection_set(str(following[0].index))
                self.tree.see(str(following[0].index))
                self._edit_row(following[0], following[1:])

        footer = QHBoxLayout()
        footer.setSpacing(6)
        footer.addStretch(1)
        footer.addWidget(Button("标为已审核 / 下一只", lambda: save(True), "Primary.TButton"))
        footer.addWidget(Button("保存资料", lambda: save(False)))
        footer.addWidget(Button("取消", close))
        window.body.addLayout(footer)
        window.protocol("WM_DELETE_WINDOW", close)
        window.show()

    def destroy(self) -> None:
        self.shutdown()
