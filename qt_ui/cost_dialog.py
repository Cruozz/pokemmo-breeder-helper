"""Qt host for route cost details, local valuations and editable breeding fees (reuses cost_views.CostDialog)."""
from __future__ import annotations

import queue

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QTabWidget, QVBoxLayout, QWidget

from . import tk_shim

tk_shim.install()

import cost_views  # noqa: E402
from breeding_cost import PriceBook, material_record  # noqa: E402
from market_data import MarketClient, load_cache  # noqa: E402

from .app_dialogs import ChildWindow  # noqa: E402
from .compat import BooleanVar, StringVar  # noqa: E402
from .route_views import _StopInit  # noqa: E402
from .tk_widgets import Button, Checkbutton, Combobox, Entry, Label, Treeview  # noqa: E402


class QtCostDialog(ChildWindow, _StopInit, cost_views.CostDialog):
    def __init__(
        self,
        parent: QWidget | None,
        *,
        book,
        path,
        inventory,
        candidates=(),
        on_saved=None,
        client=None,
        active_snapshot: bool = False,
    ) -> None:
        ChildWindow.__init__(self, parent)
        self.title("孵蛋成本与报价")
        self.geometry("980x680")
        self.minsize(660, 480)
        self.path, self.on_saved = path, on_saved
        self.book = PriceBook(book.to_dict(), book.snapshot)
        self.candidates = list(candidates)
        self.active_snapshot = active_snapshot
        self.client = client or MarketClient()
        self.cache_path = path.with_name("market_cache.json")
        self.in_flight = False
        self.last_refresh = -1000
        self.retry_until = 0
        self.result_queue = queue.Queue()
        self.poll_id = None
        self.closed = False
        self.protocol("WM_DELETE_WINDOW", self.close)
        for monster in inventory:
            row = material_record(monster)
            self.book.materials[row["key"]] = row
        for candidate in candidates:
            self.book.materials.update({row["key"]: row for row in candidate.cost_materials})
        cached = load_cache(self.cache_path)
        if self.book.snapshot is None and cached:
            self.book = PriceBook(self.book.to_dict(), cached[0])

        top = QHBoxLayout()
        heading = Label("孵蛋成本")
        heading.setObjectName("CostHeading")
        top.addWidget(heading)
        top.addStretch(1)
        self.refresh_button = Button("刷新行情", self.refresh_market, "Teal.TButton")
        top.addWidget(self.refresh_button)
        self.body.addLayout(top)

        self.status_var = StringVar(value="")
        self.status_label = Label(textvariable=self.status_var, style="StatusInfo.TLabel", wrap=True)
        self.status_label.hide()
        self.body.addWidget(self.status_label)
        self.status_var.trace_add("write", lambda *_: self._show_status())

        self.tabs = QTabWidget()
        self.body.addWidget(self.tabs, 1)

        detail = self._build_detail_tab(candidates, active_snapshot)
        materials = self._build_materials_tab()
        fees = self._build_fees_tab()
        self.tabs.addTab(detail, "路线成本")
        self.tabs.addTab(materials, "素材估值")
        self.tabs.addTab(fees, "费用设置")

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addStretch(1)
        bottom.addWidget(Button("保存报价", self.save, "Primary.TButton"))
        bottom.addWidget(Button("关闭", self.close))
        self.body.addLayout(bottom)

        self.render_materials()
        self.render_report()
        self.show()

    @staticmethod
    def _make_tree(columns, labels, widths, anchors) -> Treeview:
        tree = Treeview(columns, selectmode="browse")
        tree.setStyleSheet("QTreeView::item { padding: 3px 6px; }")
        for column, label, width, anchor in zip(columns, labels, widths, anchors):
            tree.heading(column, text=label)
            tree.column(column, width=width, anchor=anchor)
        return tree

    def _build_detail_tab(self, candidates, active_snapshot: bool) -> QWidget:
        tab = QWidget(objectName="TabPage")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.summary_var = StringVar(value="")
        self.total_var = StringVar(value="")
        self.cash_var = StringVar(value="")
        self.pending_var = StringVar(value="")

        amount_card = QFrame(objectName="CostCard")
        card_layout = QVBoxLayout(amount_card)
        card_layout.setContentsMargins(12, 8, 12, 8)
        card_layout.setSpacing(4)
        self.amount_title = Label("", parent=amount_card)
        self.amount_title.setObjectName("CostTitle")
        self.total_label = Label(textvariable=self.total_var, wrap=True, parent=amount_card)
        self.total_label.setObjectName("CostTotal")
        cash_label = Label(textvariable=self.cash_var, wrap=True, parent=amount_card)
        cash_label.setObjectName("CostCash")
        self.pending_label = Label(textvariable=self.pending_var, wrap=True, parent=amount_card)
        self.pending_label.setObjectName("CostPending")
        self.pending_label.hide()
        for widget in (self.amount_title, self.total_label, cash_label, self.pending_label):
            card_layout.addWidget(widget)
        layout.addWidget(amount_card)

        choices = [
            ("正在执行（原报价）" if active_snapshot and index == 0 else f"建议 {index if active_snapshot else index + 1}")
            for index in range(len(candidates))
        ]
        self.candidate_var = StringVar(value=choices[0] if choices else "暂无路线")
        self.candidate_combo = Combobox(self.candidate_var, choices or ("暂无路线",))
        self.candidate_combo.setMinimumWidth(200)
        self.candidate_combo.bind("<<ComboboxSelected>>", lambda _e: self.render_report())
        selector_row = QHBoxLayout()
        selector_row.addWidget(self.candidate_combo)
        selector_row.addStretch(1)
        layout.addLayout(selector_row)

        self.details_tree = self._make_tree(
            ("item", "kind", "qty", "unit", "sum", "source"),
            ("项目", "类别", "数量", "单价", "金额", "报价来源"),
            (320, 65, 55, 95, 130, 170),
            ("w", "center", "center", "e", "e", "w"),
        )
        layout.addWidget(self.details_tree, 1)
        return tab

    def _build_materials_tab(self) -> QWidget:
        tab = QWidget(objectName="TabPage")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        filters = QHBoxLayout()
        filters.setSpacing(8)
        filters.addWidget(Label("搜索素材", style="Field.TLabel"))
        self.search_var = StringVar(value="")
        search_entry = Entry(self.search_var)
        search_entry.setPlaceholderText("搜索素材条件或来源位置…")
        filters.addWidget(search_entry, 1)
        self.filter_var = StringVar(value="全部")
        filter_combo = Combobox(self.filter_var, ("全部", "库存", "采购", "待报价"))
        filter_combo.setMinimumWidth(92)
        filters.addWidget(filter_combo)
        layout.addLayout(filters)

        self.material_tree = self._make_tree(
            ("label", "value", "reference", "location"),
            ("素材条件", "当前估值", "行情价", "来源 / 位置"),
            (480, 100, 100, 180),
            ("w", "e", "e", "w"),
        )
        self.material_tree.bind("<<TreeviewSelect>>", self.select_material)
        layout.addWidget(self.material_tree, 1)

        editor = QHBoxLayout()
        editor.setSpacing(8)
        editor.addWidget(Label("所选素材估值", style="Field.TLabel"))
        self.price_var = StringVar(value="")
        self.price_entry = Entry(self.price_var)
        self.price_entry.setFixedWidth(136)
        self.price_entry.bind("<FocusOut>", lambda _e: self.validate_price())
        self.price_entry.bind("<Return>", lambda _e: self.set_material_price())
        editor.addWidget(self.price_entry)
        editor.addWidget(Button("设置估值", self.set_material_price, "Primary.TButton"))
        editor.addWidget(Button("填入行情价", self.fill_reference))
        editor.addWidget(Button("恢复行情", self.clear_material_price))
        editor.addStretch(1)
        layout.addLayout(editor)

        self.edit_error = StringVar(value="")
        self.edit_error_label = Label(textvariable=self.edit_error, style="Danger.TLabel", wrap=True)
        self.edit_error_label.hide()
        self.edit_error.trace_add("write", lambda *_: self.edit_error_label.setVisible(bool(self.edit_error.get())))
        layout.addWidget(self.edit_error_label)

        self.search_var.trace_add("write", lambda *_: self.render_materials())
        self.filter_var.trace_add("write", lambda *_: self.render_materials())
        return tab

    def _build_fees_tab(self) -> QWidget:
        tab = QWidget(objectName="TabPage")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.include_inventory_var = BooleanVar(value=self.book.include_inventory_value)
        layout.addWidget(Checkbutton("将库存素材估值计入成本", self.include_inventory_var, self.change_cost_basis))

        fields = QGridLayout()
        fields.setHorizontalSpacing(12)
        fields.setVerticalSpacing(6)
        self.fee_vars = {}
        for row, (key, label, value) in enumerate((
            ("brace", "护腕单价", self.book.brace),
            ("everstone", "不变之石单价（留空使用行情）", self.book.everstone),
            ("gender", "默认指定性别费", self.book.gender),
        )):
            fields.addWidget(Label(label, style="Field.TLabel"), row, 0, Qt.AlignmentFlag.AlignLeft)
            var = self.fee_vars[key] = StringVar(value="" if value is None else str(value))
            entry = Entry(var)
            entry.setFixedWidth(160)
            fields.addWidget(entry, row, 1, Qt.AlignmentFlag.AlignLeft)
        fields.setColumnStretch(2, 1)
        layout.addLayout(fields)

        self.gender_tree = self._make_tree(
            ("label", "price"),
            ("路线中的指定性别项目", "特殊费用"),
            (570, 140),
            ("w", "e"),
        )
        self.gender_tree.bind("<<TreeviewSelect>>", self.select_gender)
        layout.addWidget(self.gender_tree, 1)

        gender_editor = QHBoxLayout()
        gender_editor.setSpacing(8)
        gender_editor.addWidget(Label("特殊指定费用", style="Field.TLabel"))
        self.gender_price_var = StringVar(value="")
        gender_entry = Entry(self.gender_price_var)
        gender_entry.setFixedWidth(136)
        gender_entry.bind("<Return>", lambda _e: self.set_gender_price())
        gender_editor.addWidget(gender_entry)
        gender_editor.addWidget(Button("设置（空白恢复默认）", self.set_gender_price))
        gender_editor.addStretch(1)
        layout.addLayout(gender_editor)
        return tab

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        if self.poll_id:
            self.after_cancel(self.poll_id)
            self.poll_id = None
        self._close_callback = None
        self.destroy()
