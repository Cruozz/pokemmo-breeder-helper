"""Qt hosts for GTL market views and historical price chart (reuses market_views.py)."""
from __future__ import annotations

import queue
import webbrowser

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSplitter, QVBoxLayout, QWidget

from . import tk_shim

tk_shim.install()

import market_views  # noqa: E402
from market_data import EGG_GROUPS, SOURCE_URLS, MarketClient, load_cache, load_catalog  # noqa: E402
from storage import data_dir  # noqa: E402

from .compat import BooleanVar, StringVar  # noqa: E402
from .route_views import _StopInit, _TkHost  # noqa: E402
from .tk_canvas import Canvas  # noqa: E402
from .tk_widgets import Button, Checkbutton, Combobox, Entry, Frame, Label, Notebook, Treeview  # noqa: E402
from .widgets import window_frame  # noqa: E402


class QtPriceChart(Canvas, _StopInit, market_views.PriceChart):
    show = market_views.PriceChart.show  # QWidget.show would shadow PriceChart.show(points, message)

    def __init__(self, parent=None) -> None:
        Canvas.__init__(self, parent, background="#FFFFFF")
        self.setMinimumHeight(145)
        self.points = ()
        self.period = 30
        self.kind = "价格折线"
        self.interval = 86400
        self.message = "选择一项查看历史走势"
        self.positions = []
        self.bind("<Configure>", lambda _event: self.redraw())
        self.bind("<Motion>", self.hover)
        self.bind("<Leave>", lambda _event: self.delete("hover"))


class QtMarketPage(_TkHost, _StopInit, market_views.MarketPage):
    render = market_views.MarketPage.render

    def __init__(self, parent, owner, kind: str) -> None:
        _TkHost.__init__(self, parent)
        self.setObjectName("TabPage")
        self.owner, self.kind = owner, kind
        self.rows = {}
        self.sort_column, self.descending = "price", False
        self.search = StringVar(value="")
        self.category = StringVar(value="全部分类")
        self.mode = StringVar(value="进化族群")
        self.variant = StringVar(value="全部")
        self.gender = StringVar(value="不限性别")
        self.group = StringVar(value="全部蛋组")
        self.tier = StringVar(value="全部分级")
        self.count = StringVar(value="尚未加载")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        controls.addWidget(Label("搜索", style="Field.TLabel"))
        search_entry = Entry(self.search)
        search_entry.setPlaceholderText("搜索名称或关键词…")
        controls.addWidget(search_entry, 1)
        if kind == "items":
            controls.addWidget(Label("分类", style="Field.TLabel"))
            controls.addWidget(Combobox(self.category, ("全部分类", "培育道具", "捕捉球", "树果", "时装", "礼盒", "其他")))
        else:
            controls.addWidget(Label("查询", style="Field.TLabel"))
            self.mode_combo = Combobox(self.mode, ("进化族群", "单种宝可梦", "蛋组1V", "粒子"))
            self.mode_combo.bind("<<ComboboxSelected>>", self._mode_changed)
            controls.addWidget(self.mode_combo)
        layout.addLayout(controls)

        if kind != "items":
            filters = QGridLayout()
            filters.setHorizontalSpacing(6)
            self.filter_combos = {}
            for col, (label, var, values, key) in enumerate((
                ("蛋组", self.group, ("全部蛋组", *EGG_GROUPS.values()), "group"),
                ("种类", self.variant, ("全部", "头目", "闪光", "头目闪光"), "variant"),
                ("性别", self.gender, ("不限性别", "雄性", "雌性"), "gender"),
                ("分级", self.tier, ("全部分级", "OU", "UU", "NU", "Uber", "LC", "Untiered"), "tier"),
            )):
                filters.addWidget(Label(label, style="Field.TLabel"), 0, col * 2)
                combo = Combobox(var, values)
                filters.addWidget(combo, 0, col * 2 + 1)
                filters.setColumnStretch(col * 2 + 1, 1)
                self.filter_combos[key] = combo
            layout.addLayout(filters)

        for var in (self.search, self.category, self.mode, self.variant, self.gender, self.group, self.tier):
            var.trace_add("write", lambda *_args: owner.schedule_render())

        columns = ("name", "category", "price", "quantity", "at", "state")
        self.tree = Treeview(columns, selectmode="browse")
        self.tree.setStyleSheet("QTreeView::item { padding: 3px 6px; }")
        for key, label, width in zip(
            columns,
            ("名称", "分类／蛋组", "最低挂牌价", "上架数量", "采集时间", "状态"),
            (215, 130, 115, 95, 125, 95),
        ):
            self.tree.heading(key, text=label, command=lambda col=key: self.sort(col))
            self.tree.column(key, width=width, anchor="e" if key in ("price", "quantity") else "w")
        self.tree.tag_configure("old", foreground="#9A6500")
        self.tree.bind("<<TreeviewSelect>>", lambda _event: owner.select_row(self))
        layout.addWidget(self.tree, 1)
        layout.addWidget(Label(textvariable=self.count, style="Muted.TLabel"))


class QtMarketWorkspace(_TkHost, _StopInit, market_views.MarketWorkspace):
    render = market_views.MarketWorkspace.render

    def __init__(self, parent=None, *, client=None, cache_path=None, autostart: bool = True) -> None:
        _TkHost.__init__(self, parent)
        self.setObjectName("TabPage")
        self.client = client if client is not None else MarketClient()
        self.cache_path = cache_path or data_dir() / "market_cache.json"
        self.catalog = load_catalog()
        self.network_enabled = autostart
        self.closed = False
        self.activated = False
        self.snapshot = None
        self.fetched_at = 0
        self.in_flight = False
        self.last_request = -10000
        self.minimum_interval = 15
        self.next_due = 0
        self.retry_until = 0
        self.queue = queue.Queue()
        self.history_in_flight = False
        self.history_target = None
        self.history_pending = None
        self.history_pending_at = 0
        self.history_cache = {}
        self.selected_row = None
        self.render_id = None
        self.poll_id = None

        self.auto_var = BooleanVar(value=True)
        self.status = StringVar(value="尚未读取行情 · 数据来自 PokeMMO 工具站")
        self.selection_title = StringVar(value="选择一项查看历史走势")
        self.history_status = StringVar(value="行情来自 GTL 挂牌快照，价格及数量以游戏内当前市场为准。")
        self.series_var = StringVar(value="")
        self.chart_kind = StringVar(value="价格折线")
        self.period_var = StringVar(value="30天")
        self.candle_interval = StringVar(value="日")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(Label("■ GTL 行情查询", style="Field.TLabel"))
        bar.addStretch(1)
        self.auto_check = Checkbutton("自动刷新（10分钟）", self.auto_var)
        bar.addWidget(self.auto_check)
        self.refresh_button = Button("刷新行情", self.refresh, "Teal.TButton")
        bar.addWidget(self.refresh_button)
        layout.addLayout(bar)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        self.tabs = Notebook()
        self.pages = {kind: QtMarketPage(self.tabs, self, kind) for kind in ("items", "pokemon")}
        for kind, label in (("items", "道具市场"), ("pokemon", "宝可梦市场")):
            self.tabs.add(self.pages[kind], text=label)
        self.tabs.bind("<<NotebookTabChanged>>", self._tab_changed)
        splitter.addWidget(self.tabs)

        details_body = Frame()
        details_col = QVBoxLayout(details_body)
        details_col.setContentsMargins(0, 0, 0, 0)
        details_col.setSpacing(6)
        self.title_label = Label(textvariable=self.selection_title, style="Field.TLabel", wrap=True)
        details_col.addWidget(self.title_label)

        options = QHBoxLayout()
        options.setSpacing(6)
        options.addWidget(Label("走势条件", style="Field.TLabel"))
        self.series_combo = Combobox(self.series_var)
        self.series_combo.setMinimumWidth(160)
        self.series_combo.bind("<<ComboboxSelected>>", lambda _event: self.request_history())
        options.addWidget(self.series_combo)
        for var, values in (
            (self.chart_kind, ("价格折线", "K线")),
            (self.period_var, ("30天", "90天", "全部")),
            (self.candle_interval, ("4小时", "日", "周")),
        ):
            combo = Combobox(var, values)
            combo.bind("<<ComboboxSelected>>", lambda _event: self.redraw_chart())
            options.addWidget(combo)
        options.addStretch(1)
        details_col.addLayout(options)

        self.chart = QtPriceChart(details_body)
        details_col.addWidget(self.chart, 1)
        details_col.addWidget(Label(textvariable=self.history_status, style="Muted.TLabel", wrap=True))
        splitter.addWidget(window_frame("历史走势", details_body))
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

        footer = QHBoxLayout()
        self.status_label = Label(textvariable=self.status, style="Muted.TLabel", wrap=True)
        footer.addWidget(self.status_label, 1)
        footer.addWidget(Button("来源网页", lambda: webbrowser.open(SOURCE_URLS[self.current_kind()])))
        layout.addLayout(footer)

        cached = load_cache(self.cache_path)
        if cached:
            self.snapshot, self.fetched_at = cached
            self.apply_snapshot(self.snapshot, cached=True)
        self.poll_id = self.after(150, self._tick)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.network_enabled and not self.activated:
            self.activated = True
            self.refresh()

    def destroy(self) -> None:
        self.closed = True
        for callback in (self.poll_id, self.render_id):
            if callback is not None:
                self.after_cancel(callback)
        self.poll_id = self.render_id = None
