"""Qt versions of the App's child windows. Each method keeps the original name and behaviour."""
from __future__ import annotations

from PIL import Image
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QAbstractItemView, QButtonGroup, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QRadioButton, QSplitter, QTabWidget, QVBoxLayout, QWidget

import app as legacy

from .compat import Scheduler, StringVar, messagebox
from .theme import PIXEL_UI_COLORS
from .tk_widgets import Button, Checkbutton, Entry, Frame, Label, Listbox, PhotoImage, Text, Treeview
from .widgets import window_frame


class ChildWindow(QDialog):
    """Toplevel replacement: non-modal window with the Tk calls the App makes on its popups."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        # Closed popups are hidden and silenced, not deleted: deleting a dialog that holds nested layouts
        # while the App is alive makes Qt spin for ~20 s and allocate memory without bound.
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setObjectName("AppBackground")
        self._scheduler = Scheduler()
        self._close_callback = None
        self._closed = False
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self._request_close)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(12, 12, 12, 12)
        self.body.setSpacing(8)

    def title(self, text: str) -> None:
        self.setWindowTitle(text)

    def geometry(self, spec: str) -> None:
        size = spec.split("+")[0]
        if "x" in size:
            width, height = (int(part) for part in size.split("x"))
            self.resize(width, height)

    def minsize(self, width: int, height: int) -> None:
        self.setMinimumSize(width, height)

    def resizable(self, *_args) -> None:
        return None

    def transient(self, *_args) -> None:
        return None

    def grab_set(self) -> None:
        self.setWindowModality(Qt.WindowModality.ApplicationModal)

    def protocol(self, name: str, callback) -> None:
        if name == "WM_DELETE_WINDOW":
            self._close_callback = callback

    def _request_close(self) -> None:
        if self._close_callback is not None:
            self._close_callback()
        else:
            self.destroy()

    def closeEvent(self, event) -> None:
        if self._close_callback is not None and not self._closed:
            event.ignore()
            # Run after this close event: a nested close() inside closeEvent is ignored by Qt.
            QTimer.singleShot(0, self._close_callback)
            return
        self._silence()
        super().closeEvent(event)

    def _silence(self) -> None:
        """Stop child signals before deletion; tearing down a list must not call back into closed dialog code."""
        self._closed = True
        self._scheduler.cancel_all()
        for child in self.findChildren(QWidget):
            child.blockSignals(True)

    def destroy(self) -> None:
        self._silence()
        QDialog.close(self)

    def after(self, delay_ms: int, callback=None, *args) -> str:
        return self._scheduler.after(delay_ms, callback, *args)

    def after_idle(self, callback, *args) -> str:
        return self._scheduler.after_idle(callback, *args)

    def after_cancel(self, token: str | None) -> None:
        self._scheduler.after_cancel(token)

    def attributes(self, name: str, value=None):
        if name == "-topmost":
            if value is None:
                return bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(value))
            if was_visible:
                self.show()
        return None

    def __str__(self) -> str:
        return type(self).__name__

    def winfo_exists(self) -> bool:
        return not self._closed

    def deiconify(self) -> None:
        self.showNormal()

    def lift(self) -> None:
        self.raise_()

    def focus_force(self) -> None:
        self.activateWindow()

    def state(self, value: str | None = None) -> str:
        if value == "zoomed":
            self.showMaximized()
        return "zoomed" if self.isMaximized() else "normal"

    def iconphoto(self, *_args) -> None:
        return None

    def bind(self, *_args, **_kwargs) -> None:
        return None


def open_particle_picker(parent: QWidget, selected, callback) -> ChildWindow:
    """Qt version of cosmetic_views.choose_particles: searchable multi-select with icons."""
    import cosmetic_views

    window = ChildWindow(parent)
    window.title("选择粒子")
    window.resize(580, 570)
    window.minsize(420, 360)
    entries = [entry for entry in cosmetic_views.particle_catalog() if not entry["intrinsic"]]
    known = {entry["id"] for entry in entries}
    preserved = [value for value in selected if value not in known]
    search_var = StringVar()
    search = Entry(search_var)
    search.setPlaceholderText("搜索粒子中文或英文名")
    listing = QListWidget()
    listing.setIconSize(QPixmap(32, 32).size())
    data_dir = legacy.BASE_DIR / "data"
    for entry in entries:
        item = QListWidgetItem(QIcon(str(data_dir / entry["icon"])), f"{entry['name']}  /  {entry['english_name']}")
        item.setData(Qt.ItemDataRole.UserRole, entry["id"])
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if entry["id"] in selected else Qt.CheckState.Unchecked)
        listing.addItem(item)

    def filter_rows(*_args) -> None:
        query = search_var.get().casefold().strip()
        for row in range(listing.count()):
            item = listing.item(row)
            item.setHidden(bool(query) and query not in item.text().casefold())
    search_var.trace_add("write", filter_rows)

    def save() -> None:
        chosen = [listing.item(row).data(Qt.ItemDataRole.UserRole) for row in range(listing.count())
                  if listing.item(row).checkState() == Qt.CheckState.Checked]
        callback(preserved + chosen)
        window.destroy()

    buttons = QHBoxLayout()
    buttons.addStretch(1)
    buttons.addWidget(Button("取消", window.destroy))
    buttons.addWidget(Button("保存", save, "Primary.TButton"))
    window.body.addWidget(search)
    window.body.addWidget(listing, 1)
    window.body.addLayout(buttons)
    window.show()
    return window


class QtDialogsMixin:
    window: QWidget

    def _new_child_window(self) -> ChildWindow:
        window = ChildWindow(self.window)
        window.show()
        return window

    def _bind_popup_escape(self, window, close=None) -> None:
        if isinstance(window, ChildWindow) and close is not None:
            window.protocol("WM_DELETE_WINDOW", close)

    def open_donation_qr(self, asset_name: str, title: str) -> None:
        asset_path = legacy.BASE_DIR / "assets" / asset_name
        try:
            with Image.open(asset_path) as source:
                image = source.convert("RGB")
                image.thumbnail((560, max(420, min(720, self.window.screen().availableGeometry().height() - 160))), Image.Resampling.LANCZOS)
        except (FileNotFoundError, OSError):
            messagebox.showerror("收款码缺失", "收款码资源未找到，请重新下载完整发布包。")
            return
        window = self._new_child_window()
        window.title(f"{title}收款码")
        picture = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        picture.setPixmap(PhotoImage(image).pixmap)
        window.body.addWidget(picture)
        window.body.addWidget(Button("关闭", window.destroy), 0, Qt.AlignmentFlag.AlignHCenter)
        window.adjustSize()

    def open_add_account_dialog(self) -> None:
        window = self._new_child_window()
        window.title("新建小号")
        window.resize(360, 150)
        window.grab_set()
        value_var = StringVar()
        entry = Entry(value_var)

        def confirm() -> None:
            value = value_var.get().strip()
            if not value:
                messagebox.showwarning("名称为空", "请输入小号或角色名称。")
                entry.setFocus()
                return
            self._remember_account(value)
            self.status_var.set(f"已新建账号“{value}”；扫描与库存记录可按账号分别筛选。")
            window.destroy()

        entry.returnPressed.connect(confirm)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(Button("新建并切换", confirm, "Primary.TButton"))
        buttons.addWidget(Button("取消", window.destroy))
        window.body.addWidget(window_frame("账号/角色名称", entry, buttons))
        entry.setFocus()

    def open_species_reference(self) -> None:
        record = self.lookup_target_species(silent=False)
        if record is None:
            return
        locations = self.reference_db.locations_for_species(record.id)
        egg_moves = self.reference_db.egg_moves_for_species(record.id)
        window = self._new_child_window()
        window.title(f"#{record.id} {record.display_name}｜分布与遗传技能")
        window.resize(980, 650)
        window.minsize(780, 520)
        window.body.addWidget(Label(f"#{record.id} {record.display_name}｜{len(locations)} 条分布记录｜{len(egg_moves)} 种可遗传技能", style="Field.TLabel"))
        tabs = QTabWidget()
        location_columns = ("region", "route", "encounter", "rarity", "notes", "held")
        location_tree = Treeview(location_columns)
        for column, heading, width in zip(location_columns, ("地区", "路线", "出现方式", "稀有度", "备注", "可能携带"), (60, 130, 105, 80, 320, 180)):
            location_tree.heading(column, text=heading)
            location_tree.column(column, width=width)
        for location in locations:
            location_tree.insert("", "end", values=(location.region, location.route, location.encounter, location.rarity, location.notes, location.held_items))
        move_tree = Treeview(("move", "chain"))
        move_tree.heading("move", text="遗传技能")
        move_tree.heading("chain", text="可行遗传链路")
        move_tree.column("move", width=130)
        move_tree.column("chain", width=760)
        for move, routes in egg_moves.items():
            for route in routes:
                move_tree.insert("", "end", values=(move, route))
        tabs.addTab(location_tree, f"出现地点（{len(locations)}）")
        tabs.addTab(move_tree, f"遗传技能（{len(egg_moves)}）")
        window.body.addWidget(tabs, 1)

    def open_detached_plan_map(self) -> None:
        from .route_views import QtBreedingRouteView

        existing = self.plan_map_window
        if existing is not None and existing.winfo_exists():
            existing.showNormal()
            existing.raise_()
            existing.activateWindow()
            return
        window = self._new_child_window()
        self.plan_map_window = window
        window.title("孵蛋路线")
        window.resize(1400, 900)
        window.minsize(820, 560)
        detached = QtBreedingRouteView(
            colors=PIXEL_UI_COLORS,
            font_family=self.ui_font[0],
            on_step_activate=self._activate_plan_step_number,
            on_step_select=self._select_plan_step_number,
            on_step_progress_toggle=self._toggle_plan_step_in_progress,
            on_completed_sources_toggle=self._toggle_completed_step_sources,
            on_material_exclude=self.exclude_plan_material,
        )
        self.detached_plan_map = detached
        window.body.addWidget(detached, 1)
        detached.set_root(self.plan_map.root_node, "暂无可执行路线｜请先在主窗口生成规划", text_root=self.plan_map.text_root)
        detached.set_mode(self.plan_map.mode.get())

        def close_window() -> None:
            self.detached_plan_map = None
            self.plan_map_window = None
            window._close_callback = None
            window.destroy()

        window.protocol("WM_DELETE_WINDOW", close_window)
        window.showMaximized()

    def open_egg_move_picker(self) -> None:
        record = self.lookup_target_species(silent=False)
        if record is None:
            return
        offspring = self.species_db.breeding_offspring(record) or record
        egg_moves = self.reference_db.egg_moves_for_species(offspring.id)
        if not egg_moves:
            messagebox.showinfo("没有遗传技能资料", f"#{offspring.id} {offspring.display_name} 暂无内置遗传技能链。")
            return
        window = self._new_child_window()
        window.title(f"选择遗传技能｜{offspring.display_name}")
        window.resize(860, 560)
        window.minsize(680, 430)
        window.body.addWidget(Label("最多选择 4 个。只有已携带的技能才计入库存；等级学习、BP 教学和写生不会自动完成。右侧是资料候选链，实际采用的父本与步骤以生成的路线为准。",
                                    style="Muted.TLabel", wrap=True))
        move_list = Listbox(height=30)
        move_list.setMaximumHeight(16777215)
        move_list.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        move_names = sorted(egg_moves)
        for index, move in enumerate(move_names):
            move_list.insert("end", move)
            if move in self.selected_egg_moves:
                move_list.item(index).setSelected(True)
        route_text = Text(height=10)
        route_text.setReadOnly(True)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(window_frame("可遗传技能", move_list))
        splitter.addWidget(window_frame("资料候选链（右端为源头）", route_text))
        splitter.setStretchFactor(1, 3)
        window.body.addWidget(splitter, 1)
        selection_status = StringVar(value="")
        status_label = Label(textvariable=selection_status, style="Muted.TLabel")

        def selected_moves() -> list[str]:
            return [move_names[index] for index in move_list.curselection()]

        def refresh_routes(_event=None) -> None:
            selected = selected_moves()
            selection_status.set(f"已选 {len(selected)}/4 个" + (" · 请减少选择" if len(selected) > 4 else ""))
            status_label.configure(style="Warning.TLabel" if len(selected) > 4 else "Muted.TLabel")
            confirm_button.configure(state="disabled" if len(selected) > 4 else "normal")
            lines = ["选择一个或多个技能后，这里显示资料中的候选传递链。"] if not selected else []
            for move in selected:
                lines.append(f"【{move}】")
                lines.extend(f"  {index}. {route}" for index, route in enumerate(egg_moves.get(move, ()), 1))
                lines.append("")
            if selected:
                lines.append("说明：(蛋) 表示需要先孵化获得；幼年形态参与下一次孵化前须进化。采购父本必须已经携带所选技能，不能只购买同名精灵。")
            route_text.setPlainText("\n".join(lines).strip())

        def confirm() -> None:
            selected = selected_moves()
            if len(selected) > 4:
                messagebox.showwarning("技能过多", "一只精灵最多保留 4 个技能，请减少选择。")
                return
            self.selected_egg_moves = selected
            self.target_egg_moves_var.set("、".join(selected) if selected else "不需要遗传技能")
            window.destroy()

        def clear() -> None:
            move_list.clearSelection()
            refresh_routes()

        confirm_button = Button("确认选择", confirm, "Primary.TButton")
        buttons = QHBoxLayout()
        buttons.addWidget(status_label)
        buttons.addStretch(1)
        buttons.addWidget(Button("清空选择", clear))
        buttons.addWidget(Button("取消", window.destroy))
        buttons.addWidget(confirm_button)
        window.body.addLayout(buttons)
        move_list.bind("<<ListboxSelect>>", refresh_routes)
        QShortcut(QKeySequence("Ctrl+Return"), window, activated=confirm)
        refresh_routes()
        move_list.setFocus()

    def open_nature_picker(self) -> None:
        if self.nature_picker_window is not None and self.nature_picker_window.winfo_exists():
            self.nature_picker_window.raise_()
            self.nature_picker_window.activateWindow()
            return
        window = self._new_child_window()
        self.nature_picker_window = window
        window.title("选择目标性格")
        window.resize(720, 520)
        window.minsize(620, 400)
        window.body.addWidget(Label("输入中文或英文会立即筛选；双击或按 Enter 确认。5 种无修正性格合并为一项。"))
        nature_query_var = StringVar()
        search_entry = Entry(nature_query_var)
        search = QHBoxLayout()
        search.addWidget(Label("快速查找", style="Field.TLabel"))
        search.addWidget(search_entry, 1)
        search.addWidget(Label("例：输入“固”即可找到固执", style="Muted.TLabel"))
        window.body.addLayout(search)
        columns = ("chinese", "english", "increased", "decreased", "effect")
        tree = Treeview(columns)
        for column, heading, width in zip(columns, ("中文性格", "英文", "提升属性", "降低属性", "说明"), (95, 105, 85, 85, 220)):
            tree.heading(column, text=heading)
            tree.column(column, width=width)
        window.body.addWidget(tree, 1)

        def populate(query: str = "") -> None:
            previous = tree.selection()[0] if tree.selection() else ""
            tree.delete(*tree.get_children())
            needle = "".join(query.strip().lower().split())
            if not needle or needle in "不指定noneany":
                tree.insert("", "end", iid="__none__", values=("不指定", "—", "—", "—", "不要求遗传性格"))
            for nature in legacy.filter_planner_natures(query):
                tree.insert("", "end", iid=nature.english.lower(), values=(legacy.planner_nature_display_name(nature), nature.english,
                                                                         nature.increased or "—", nature.decreased or "—", nature.effect))
            if not needle or needle in "无修正任一勤奋坦率认真害羞浮躁neutral":
                tree.insert("", "end", iid="__neutral__", values=(legacy.NEUTRAL_TARGET_NAME, "5 种合并", "—", "—", "勤奋/坦率/认真/害羞/浮躁任一即可"))
            children = tree.get_children()
            selected = previous if previous in children else (children[0] if children else "")
            if selected:
                tree.selection_set(selected)
                tree.see(selected)

        def close() -> None:
            self.nature_picker_window = None
            window._close_callback = None
            window.destroy()

        def confirm(_event=None) -> None:
            selected = tree.selection()
            if not selected:
                return
            key = selected[0]
            if key == "__none__":
                self.target_nature_var.set("")
                self.target_nature_info_var.set("不指定性格")
                self.target_lock_nature_var.set(False)
            elif key == "__neutral__":
                self.target_nature_var.set(legacy.NEUTRAL_TARGET_NAME)
                self._on_nature_lock_changed()
            else:
                nature = legacy.find_nature(key)
                if nature is None:
                    return
                self.target_nature_var.set(nature.chinese)
                self._on_nature_lock_changed()
            close()

        populate()
        nature_query_var.trace_add("write", lambda *_args: populate(nature_query_var.get()))
        search_entry.returnPressed.connect(confirm)
        tree.bind("<Double-Button-1>", confirm)
        QShortcut(QKeySequence(Qt.Key.Key_Return), tree, activated=confirm)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(Button("取消", close))
        buttons.addWidget(Button("确认选择", confirm, "Primary.TButton"))
        window.body.addLayout(buttons)
        window.protocol("WM_DELETE_WINDOW", close)
        current = legacy.find_nature(self.target_nature_var.get())
        initial = "__neutral__" if legacy.is_neutral_nature(self.target_nature_var.get()) else (current.english.lower() if current else "__none__")
        tree.selection_set(initial)
        tree.see(initial)
        search_entry.setFocus()

    def check_inventory_duplicates(self) -> None:
        """Review high-confidence visible-field matches without changing inventory."""
        groups = legacy.find_high_confidence_duplicate_groups(self.inventory)
        if not groups:
            self.status_var.set("重复检查完成：素材库里面没有重复素材。")
            messagebox.showinfo("重复检查", "素材库里面没有重复素材。")
            return
        pairs = [
            (group_index, group[left], group[right])
            for group_index, group in enumerate(groups, start=1)
            for left in range(len(group) - 1)
            for right in range(left + 1, len(group))
            if legacy.are_high_confidence_duplicates(group[left], group[right])
        ]
        window = self._new_child_window()
        window.title("重复素材检查")
        window.resize(1180, 620)
        window.minsize(820, 460)
        window.body.addWidget(Label(f"发现 {len(groups)} 组高度重复素材 · {len(pairs)} 对记录", style="Section.TLabel"))
        window.body.addWidget(Label("判定条件：名字、性别、性格和六项 IV 一致，技能相同；也会包含 OCR 恰好少识别 1 个技能的高度疑似项。只检查，不自动删除。",
                                    style="Muted.TLabel", wrap=True))
        columns = ("group", "species", "gender", "nature", "ivs", "moves", "record_a", "record_b")
        tree = Treeview(columns)
        for column, heading, width in zip(columns, ("重复组", "精灵", "性别", "性格", "个体值", "技能", "记录 A", "记录 B"), (62, 96, 52, 62, 126, 240, 190, 190)):
            tree.heading(column, text=heading)
            tree.column(column, width=width)
        tree.tag_configure("duplicate_odd", background=PIXEL_UI_COLORS["warning_soft"], foreground=PIXEL_UI_COLORS["warning_text"])
        tree.tag_configure("duplicate_even", background=PIXEL_UI_COLORS["accent_soft"], foreground=PIXEL_UI_COLORS["ink_blue"])
        gender_names = {"F": "母", "M": "公", "N": "无性别"}
        pair_records: dict[str, tuple[str, str]] = {}
        for pair_index, (group_index, left, right) in enumerate(pairs, start=1):
            item_id = f"pair-{pair_index}"
            pair_records[item_id] = (left.id, right.id)
            tree.insert("", "end", iid=item_id, values=(
                f"第 {group_index} 组", left.species, gender_names.get(left.gender, left.gender), left.nature, left.iv_string,
                "、".join(left.moves), self._duplicate_record_label(left), self._duplicate_record_label(right),
            ), tags=("duplicate_even" if group_index % 2 == 0 else "duplicate_odd",))
        window.body.addWidget(window_frame("", tree), 1)
        footer = QHBoxLayout()
        footer.addWidget(Label("选择一行后可回到库存定位其中一条记录。", style="Muted.TLabel"), 1)
        footer.addWidget(Button("定位记录 A", lambda: self._focus_duplicate_record(tree, pair_records, 0, window)))
        footer.addWidget(Button("定位记录 B", lambda: self._focus_duplicate_record(tree, pair_records, 1, window)))
        footer.addWidget(Button("关闭", window.destroy))
        window.body.addLayout(footer)
        first = tree.get_children()
        if first:
            tree.selection_set(first[0])
        tree.setFocus()
        self.status_var.set(f"重复检查完成：发现 {len(groups)} 组、{len(pairs)} 对高度重复素材。")

    def import_game_dump(self) -> None:
        from .game_import import open_game_import

        open_game_import(self)

    def open_account_order_dialog(self) -> None:
        from .account_order import QtAccountOrderDialog

        existing = getattr(self, "account_order_dialog", None)
        if existing is not None and existing.window.winfo_exists():
            existing.window.raise_()
            return
        accounts = list(dict.fromkeys([*self.accounts, *(item.account for item in self.inventory)]))
        self.account_order_dialog = QtAccountOrderDialog(self._new_child_window(), accounts, self.reorder_inventory, self._save_account_deletions)

    def _choose_particles(self, selected, callback):
        return open_particle_picker(self.window, selected, callback)

    def _edit_current_particles(self):
        def save(values):
            self.current_particles = values
            self.has_particles_var.set(bool(values))
            self.current_particle_label_var.set(legacy.particle_names(values))
        return self._choose_particles(self.current_particles, save)

    def _edit_cosmetic_planning(self):
        import cosmetic_views

        window = self._new_child_window()
        window.title("粒子与时装规划")
        group = QButtonGroup(window)
        for value, name in cosmetic_views.PARTICLE_MODES.items():
            radio = QRadioButton(name)
            radio.setChecked(self.target_particle_mode_var.get() == value)
            radio.toggled.connect(lambda checked, v=value: checked and (self.target_particle_mode_var.set(v), self._refresh_cosmetic_summary()))
            group.addButton(radio)
            window.body.addWidget(radio)

        def chosen(values):
            self.target_particles = values
            self._refresh_cosmetic_summary()

        window.body.addWidget(Button("多选成品粒子…", lambda: self._choose_particles(self.target_particles, chosen)), 0, Qt.AlignmentFlag.AlignLeft)
        window.body.addWidget(Label("指定粒子和同种限一次：双亲实际携带的全部粒子不得重复。", style="Muted.TLabel", wrap=True))
        costume_check = Checkbutton("时装成品：沿时装后代主线孵至目标", self.target_costume_var,
                                    lambda: (setattr(self, "target_costume_lineage", ""), self._refresh_cosmetic_summary()))
        if self.is_egg_group_mode():
            costume_check.configure(state="disabled")
            window.body.addWidget(costume_check)
            window.body.addWidget(Label("按蛋组模式下关闭目标时装；库存中已有时装素材仍默认保护。", style="Muted.TLabel", wrap=True))
        else:
            window.body.addWidget(costume_check)
            window.body.addWidget(Label("时装公体可使用百变怪转母；本次规划取消 X 位 31 素材保护。", style="Muted.TLabel", wrap=True))
        window.body.addWidget(Button("完成", window.destroy, "Primary.TButton"), 0, Qt.AlignmentFlag.AlignRight)
        window.resize(470, 330)
        return window

    def open_preview_zoom(self, _event=None) -> str:
        from .preview_dialog import QtPreviewZoomWindow

        if self.current_image is None:
            return "break"
        # Double-click contains a first press; do not leave a gesture running.
        self.drag_start = None
        self.draw_roi()
        existing = self.preview_zoom_window
        if existing is not None:
            try:
                if existing.window.winfo_exists():
                    existing.focus()
                    return "break"
            except Exception:
                pass
        self.preview_zoom_window = QtPreviewZoomWindow(
            self.window,
            self.current_image,
            self.roi,
            self._apply_zoom_roi,
            on_close=self._on_preview_zoom_closed,
            background=PIXEL_UI_COLORS["preview"],
        )
        return "break"

    def open_cost_dialog(self) -> None:
        from .cost_dialog import QtCostDialog

        if self.cost_dialog is not None and self.cost_dialog.winfo_exists():
            self.cost_dialog.deiconify()
            self.cost_dialog.lift()
            self.cost_dialog.focus_force()
            return
        candidates = list(self.current_candidates)
        active_snapshot = bool(self.plan_view_mode == "active" and self.active_plan and self.active_plan.candidate_snapshot)
        if active_snapshot:
            context = legacy.ChainCandidate.from_dict(self.active_plan.candidate_snapshot)
            candidates = [context, *candidates]

        def saved(book):
            self.cost_book = legacy.PriceBook(book.to_dict(), book.snapshot)
            self.plan_status_var.set("成本报价已保存；点“生成规划方案”按新价格比较路线。")

        self.cost_dialog = QtCostDialog(
            self.window,
            book=self._current_cost_book(),
            path=self.cost_price_path,
            inventory=self.inventory,
            candidates=candidates,
            on_saved=saved,
            active_snapshot=active_snapshot,
        )

    def _prompt_mother_species_choice(self, step_number: int, options: list[dict], *, for_completion: bool = False) -> str | None:
        dialog = QDialog(self.window)
        dialog.setWindowTitle(
            f"核销前确认实买母体物种｜步骤 {step_number}" if for_completion
            else f"提前选择补购母体物种｜步骤 {step_number}"
        )
        dialog.setObjectName("AppBackground")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        dialog.resize(520, 480)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        intro = (
            "本步使用补购的兼容母体。请选择实际购买的精灵名称，工具将同步更新后续路线与真实入库物种，绝不写入虚拟占位名："
            if for_completion
            else "下列均为符合当前蛋组与后续子代性别要求的合法母体（推荐 50/50 非宝宝物种在前）。选定后将立即重新校验后续路线与锁性费用："
        )
        layout.addWidget(Label(intro, style="Muted.TLabel", wrap=True))
        search_var = StringVar()
        search_entry = Entry(search_var)
        search_entry.setPlaceholderText("搜索精灵名或蛋组，如 小拉达、喵喵、伊布…")
        layout.addWidget(search_entry)

        species_list = QListWidget()
        species_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        layout.addWidget(species_list, 1)

        selected: list[str] = []

        def populate(query: str = "") -> None:
            needle = query.strip().lower()
            species_list.clear()
            for item in options:
                groups_text = "/".join(item["egg_groups"])
                text = f"#{item['id']:03d}  {item['species']}（{groups_text}）｜{item['hint']}"
                if needle and needle not in text.lower():
                    continue
                row = QListWidgetItem(text)
                row.setData(Qt.ItemDataRole.UserRole, item["species"])
                species_list.addItem(row)
            if species_list.count() > 0:
                species_list.setCurrentRow(0)

        def accept_choice() -> None:
            current = species_list.currentItem()
            if current is None:
                messagebox.showwarning("请选择物种", "请先从列表中选择一只合法母体精灵。", parent=dialog)
                return
            selected.append(str(current.data(Qt.ItemDataRole.UserRole)))
            dialog.accept()

        search_entry.textEdited.connect(populate)
        species_list.itemDoubleClicked.connect(lambda _item: accept_choice())
        populate()

        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(Button("取消", dialog.reject))
        actions.addWidget(Button("确认选择", accept_choice, "Primary.TButton"))
        layout.addLayout(actions)

        ok = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.hide()
        return selected[0] if ok and selected else None
