"""Qt hosts for GuideWorkspace: Hordes, Pokedex, and EV Spots (reuses guide_views.py)."""
from __future__ import annotations

import queue
import threading

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSplitter, QStackedWidget, QTabWidget, QVBoxLayout, QWidget

from . import tk_shim

tk_shim.install()

import guide_views  # noqa: E402
from guide_data import PERIOD_KEYS, REGIONS, SEASONS, STAT_LABELS, TYPE_LABELS, GuideDatabase  # noqa: E402
from guide_views import PAGE_TITLES  # noqa: E402

from .compat import StringVar  # noqa: E402
from .portrait import QtPokedexPortrait  # noqa: E402
from .route_views import _StopInit, _TkHost  # noqa: E402
from .tk_widgets import Button, Combobox, Entry, Frame, Label, Text, Treeview  # noqa: E402
from .widgets import window_frame  # noqa: E402


def _readonly_text(height: int = 6) -> Text:
    widget = Text(height=height)
    widget.setReadOnly(True)
    return widget


class QtResultTable(_TkHost, _StopInit, guide_views.ResultTable):
    render = guide_views.ResultTable.render

    def __init__(self, parent, columns: list[tuple[str, str, int]], selected, *, paginated: bool = True) -> None:
        _TkHost.__init__(self, parent)
        self.paginated = paginated
        self.column_keys = [key for key, _label, _width in columns]
        self.rows = []
        self.page = 0
        self.sort_key = ""
        self.descending = False
        self.selected = selected

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.tree = Treeview(self.column_keys, selectmode="browse")
        self.tree.setStyleSheet("QTreeView::item { padding: 3px 6px; }")
        for key, label, width in columns:
            self.tree.heading(key, text=label, command=lambda column=key: self.sort(column))
            self.tree.column(key, width=width, anchor="w" if key in {"name", "region", "groups", "types", "ev"} else "center")
        self.tree.bind("<<TreeviewSelect>>", self._select)
        layout.addWidget(self.tree, 1)

        controls = QHBoxLayout()
        self.count = StringVar(value="")
        controls.addWidget(Label(textvariable=self.count, style="Muted.TLabel"), 1)
        self.previous_button = Button("上一页", lambda: self.change_page(-1))
        self.next_button = Button("下一页", lambda: self.change_page(1))
        controls.addWidget(self.previous_button)
        controls.addWidget(self.next_button)
        if not paginated:
            self.previous_button.hide()
            self.next_button.hide()
        layout.addLayout(controls)


class QtQueryPage(_TkHost, _StopInit, guide_views.QueryPage):
    def __init__(self, parent, database: GuideDatabase, mode: str, navigate) -> None:
        _TkHost.__init__(self, parent)
        self.database = database
        self.mode = mode
        self.navigate = navigate
        self.pending = None
        self.selected_record = None
        self.variables = {}
        self.defaults = {}
        self.filter_cells = []
        self.filter_columns = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        heading = Label(PAGE_TITLES[mode])
        heading.setObjectName("PageHeading")
        layout.addWidget(heading)

        controls_box = Frame()
        controls_col = QVBoxLayout(controls_box)
        controls_col.setContentsMargins(0, 0, 0, 0)
        controls_col.setSpacing(6)

        search = QHBoxLayout()
        search.setSpacing(8)
        search.addWidget(Label("搜索", style="Field.TLabel"))
        self.query = StringVar(value="")
        self.entry = Entry(self.query)
        self.entry.setPlaceholderText("输入精灵中文名、英文名、图鉴编号或地点…")
        self.entry.bind("<Return>", self._query_now)
        search.addWidget(self.entry, 1)
        search.addWidget(Button("清空筛选", self.reset))
        controls_col.addLayout(search)
        self.query.trace_add("write", self.schedule)

        self.filter_grid = QGridLayout()
        self.filter_grid.setHorizontalSpacing(8)
        self.filter_grid.setVerticalSpacing(4)
        controls_col.addLayout(self.filter_grid)

        if mode == "pokedex":
            self._add_filter("type", "属性", ("全部属性", *TYPE_LABELS.values()))
            groups = sorted({value for record in database.species for value in record["egg_groups"]})
            self._add_filter("egg_group", "蛋组", ("全部蛋组", *groups))
            self._add_filter("ability", "特性关键词", ("",), editable=True)
        else:
            self._add_filter("region", "地区", REGIONS)
            self._add_filter("season", "游戏季节", SEASONS)
            self._add_filter("period", "游戏时段", ("全部时段", *PERIOD_KEYS))
            self._add_filter("quantity", "群怪数量", ("全部群怪", "3只", "5只"))
            if mode == "effort":
                self._add_filter("stat", "努力项", tuple(STAT_LABELS.values()))
            else:
                methods = sorted({row.method for row in database.hordes})
                self._add_filter("method", "遭遇方式", ("全部方式", *methods))

        hint_text = (
            "支持中文名、英文名与编号；选择精灵查看种族值、特性、招式和野外分布。"
            if mode == "pokedex"
            else "选择精灵查看各地群怪分布。"
            if mode == "hordes"
            else "仅显示对应季节、时段下只提供一项努力值的群怪地点。"
        )
        self.hint = Label(hint_text, style="Muted.TLabel", wrap=True)
        if mode != "hordes":
            controls_col.addWidget(self.hint)
        layout.addWidget(window_frame("筛选条件", controls_box))

        if mode == "pokedex":
            columns = [("id", "编号", 65), ("name", "精灵", 130), ("types", "属性", 110), ("total", "种族值合计", 95), ("groups", "蛋组", 160)]
        elif mode == "hordes":
            columns = [("id", "编号", 65), ("name", "精灵", 130), ("region", "分布地区", 230), ("locations", "地点数", 70), ("quantity", "群怪数量", 100)]
        else:
            columns = [("name", "精灵", 130), ("pure", "类型", 70), ("ev", "单只基础值", 120), ("region", "分布地区", 150), ("locations", "地点数", 70), ("quantity", "群怪数量", 100)]

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        self.table = QtResultTable(splitter, columns, self.show_details, paginated=mode == "hordes")
        splitter.addWidget(window_frame("查询结果", self.table))

        detail_body = Frame()
        detail_col = QVBoxLayout(detail_body)
        detail_col.setContentsMargins(0, 0, 0, 0)
        detail_col.setSpacing(6)
        actions = QHBoxLayout()
        self.detail_title = StringVar(value="选择一条记录查看详情")
        actions.addWidget(Label(textvariable=self.detail_title, style="Field.TLabel"), 1)
        self.jump = Button("查看群怪分布" if mode == "pokedex" else "查看精灵图鉴", self.jump_to_related, "Teal.TButton")
        actions.addWidget(self.jump)
        detail_col.addLayout(actions)

        if mode == "pokedex":
            content = QHBoxLayout()
            content.setSpacing(8)
            self.portrait = QtPokedexPortrait(detail_body)
            content.addWidget(self.portrait, 0, Qt.AlignmentFlag.AlignTop)
            self.detail_tabs = QTabWidget()
            self.details = {}
            for key, title in (("base", "基本资料"), ("moves", "招式"), ("locations", "野外分布")):
                tab = QWidget(objectName="TabPage")
                tab_layout = QVBoxLayout(tab)
                tab_layout.setContentsMargins(6, 6, 6, 6)
                text_widget = _readonly_text(6)
                tab_layout.addWidget(text_widget, 1)
                self.detail_tabs.addTab(tab, title)
                self.details[key] = text_widget
            content.addWidget(self.detail_tabs, 1)
            detail_col.addLayout(content, 1)
        else:
            self.details = {"base": _readonly_text(5)}
            detail_col.addWidget(self.details["base"], 1)

        splitter.addWidget(window_frame("详情", detail_body))
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)
        self.refresh()

    def _add_filter(self, key: str, label: str, values, editable: bool = False) -> None:
        index = len(self.filter_cells)
        row, col = divmod(index, 3)
        cell = Frame()
        box = QVBoxLayout(cell)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        box.addWidget(Label(label, style="Field.TLabel"))
        variable = StringVar(value=values[0])
        self.variables[key] = variable
        self.defaults[key] = values[0]
        combo = Combobox(variable, values, editable=editable)
        if editable and combo.lineEdit() is not None:
            combo.lineEdit().returnPressed.connect(self._query_now)
        variable.trace_add("write", self.schedule)
        box.addWidget(combo)
        self.filter_grid.addWidget(cell, row, col)
        self.filter_grid.setColumnStretch(col, 1)
        self.filter_cells.append(cell)

    def destroy(self) -> None:
        if self.pending is not None:
            self.after_cancel(self.pending)
            self.pending = None
        portrait = getattr(self, "portrait", None)
        if portrait is not None:
            portrait.destroy()


class QtGuideWorkspace(_TkHost, _StopInit, guide_views.GuideWorkspace):
    def __init__(self, parent, navigate) -> None:
        _TkHost.__init__(self, parent)
        self.navigate = navigate
        self.pages = {}
        self.database = None
        self.mode = "hordes"
        self.pending_species = None
        self.result_queue = queue.Queue()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 12)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)

        self.loading = Label("正在读取本地查询资料…", style="InfoBanner.TLabel", wrap=True)
        self.loading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.loading)
        threading.Thread(target=self._load, daemon=True).start()
        self.poll_after = self.after(60, self._poll)

    def _poll(self) -> None:
        self.poll_after = None
        try:
            self.database, error = self.result_queue.get_nowait()
        except queue.Empty:
            self.poll_after = self.after(60, self._poll)
            return
        if error:
            self.loading.configure(text=f"本地资料读取失败：{error}\n请使用完整发行包。库存与孵蛋功能不受影响。")
            return
        self.show(self.mode, self.pending_species)

    def show(self, mode: str | None = None, species_id: int | None = None) -> None:
        if mode is None:
            super().show()
            return
        self.mode = mode
        self.pending_species = species_id
        if self.database is None:
            return
        if mode not in self.pages:
            page = QtQueryPage(self, self.database, mode, self.navigate)
            self.pages[mode] = page
            self.stack.addWidget(page)
        page = self.pages[mode]
        self.stack.setCurrentWidget(page)
        if species_id is not None:
            page.reset()
            page.query.set(self.database.by_id[species_id]["name"])
            page.refresh()
        page.entry.focus_set()

    def destroy(self) -> None:
        if self.poll_after is not None:
            self.after_cancel(self.poll_after)
            self.poll_after = None
        for page in self.pages.values():
            page.destroy()
