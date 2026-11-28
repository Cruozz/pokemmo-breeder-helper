"""Qt host for LiveWorkspace: Current Alpha, Altering Cave, and GTL Market (reuses live_views.py)."""
from __future__ import annotations

from pathlib import Path
import queue
import time
import webbrowser

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from . import tk_shim

tk_shim.install()

import live_views  # noqa: E402
from live_data import INTERVALS, SOURCE_URLS, LiveClient, load_cache, next_cave_refresh  # noqa: E402
from live_views import FeedState  # noqa: E402
from pokedex_portrait import PortraitAtlas  # noqa: E402
from species_data import get_species_database  # noqa: E402
from storage import data_dir  # noqa: E402

from .compat import BooleanVar, StringVar  # noqa: E402
from .market_workspace import QtMarketWorkspace  # noqa: E402
from .portrait import QtPokedexPortrait  # noqa: E402
from .route_views import _StopInit, _TkHost  # noqa: E402
from .tk_widgets import Button, Checkbutton, Combobox, Frame, Label, Notebook, PhotoImage  # noqa: E402
from .widgets import window_frame  # noqa: E402


class QtEncounterSlot(QFrame):
    def __init__(self, parent, atlas: PortraitAtlas, database) -> None:
        super().__init__(parent)
        self.setObjectName("SlotCard")
        self.atlas, self.database = atlas, database
        self.photo = None
        self.name = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)
        self.image_label = Label("", parent=self)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumSize(64, 64)
        self.name_label = Label("未上报", wrap=True, parent=self)
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.image_label)
        layout.addWidget(self.name_label)
        self.set_name("")

    def set_name(self, name: str) -> None:
        if self.name == name:
            return
        self.name = name
        record = self.database.get(name) if name else None
        self.name_label.configure(text=record.display_name if record else name or "未上报")
        self.photo = None
        if record:
            try:
                picture = self.atlas.crop(record.id).resize((64, 64), Image.Resampling.NEAREST)
                self.photo = PhotoImage(picture)
            except (OSError, ValueError):
                pass
        if self.photo is None:
            self.photo = PhotoImage(Image.new("RGBA", (64, 64)))
        self.image_label.configure(image=self.photo)


class QtLiveWorkspace(_TkHost, _StopInit, live_views.LiveWorkspace):
    render = live_views.LiveWorkspace.render

    def __init__(self, parent=None, *, client=None, cache_path: Path | None = None, autostart: bool = True) -> None:
        _TkHost.__init__(self, parent)
        self.client = client if client is not None else LiveClient()
        self.cache_path = cache_path if cache_path is not None else data_dir() / "live_events_cache.json"
        self.feeds = {"alpha": FeedState(), "cave": FeedState()}
        self.result_queue = queue.Queue()
        self.in_flight = False
        self.closed = False
        self.network_enabled = autostart
        self.cave_due_at = next_cave_refresh(time.time())
        self.active_kinds = set()
        self.catch_up = {"alpha", "cave"}
        self.poll_after = None
        self.database = get_species_database()
        self.atlas = PortraitAtlas()
        cached = load_cache(self.cache_path)
        for kind, (record, verified) in cached.get("feeds", {}).items():
            self.feeds[kind].data = record
            self.feeds[kind].verified_at = verified
        interval = cached.get("interval", 60)
        self.interval_var = StringVar(value=next((name for name, seconds in INTERVALS.items() if seconds == interval), "1 分钟"))
        self.auto_var = BooleanVar(value=cached.get("auto", True) is not False)
        self.status_vars = {kind: StringVar(value="尚未刷新") for kind in self.feeds}
        self.clock_vars = {kind: StringVar(value="") for kind in self.feeds}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 12)
        outer.setSpacing(8)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        heading = Label("实时情报")
        heading.setObjectName("PageHeading")
        controls.addWidget(heading)
        controls.addStretch(1)
        self.fixed_hint = Label("北京时间 02 / 08 / 14 / 20 点", style="Muted.TLabel")
        self.fixed_hint.hide()
        self.auto_check = Checkbutton("自动刷新", self.auto_var, self.settings_changed)
        self.interval_combo = Combobox(self.interval_var, list(INTERVALS))
        self.interval_combo.bind("<<ComboboxSelected>>", self.settings_changed)
        self.refresh_button = Button("立即刷新", lambda: self.refresh(manual=True), "Primary.TButton")
        for widget in (self.fixed_hint, self.auto_check, self.interval_combo, self.refresh_button):
            controls.addWidget(widget)
        outer.addLayout(controls)

        self.tabs = Notebook()
        self.alpha_page = Frame()
        self.alpha_page.setObjectName("TabPage")
        self.cave_page = Frame()
        self.cave_page.setObjectName("TabPage")
        self.market_page = Frame()
        self.market_page.setObjectName("TabPage")
        self.market_layout = QVBoxLayout(self.market_page)
        self.market_layout.setContentsMargins(0, 0, 0, 0)
        self.market_workspace = None
        self.tabs.add(self.alpha_page, text="当前头目")
        self.tabs.add(self.cave_page, text="变化洞窟")
        self.tabs.add(self.market_page, text="市场行情")
        outer.addWidget(self.tabs, 1)

        self._build_alpha_page()
        self._build_cave_page()

        for kind in self.feeds:
            self.render(kind)
        self.tabs.bind("<<NotebookTabChanged>>", self._tab_changed)
        self.poll_after = self.after(100, self._tick)

    def _build_alpha_page(self) -> None:
        layout = QVBoxLayout(self.alpha_page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self.alpha_status = StringVar(value="正在等待头目资料")
        layout.addWidget(Label(textvariable=self.alpha_status, style="StatusInfo.TLabel", wrap=True))

        body = QHBoxLayout()
        body.setSpacing(18)
        self.alpha_portrait = QtPokedexPortrait(self.alpha_page, atlas=self.atlas)
        body.addWidget(self.alpha_portrait, 0, Qt.AlignmentFlag.AlignTop)

        info = QVBoxLayout()
        info.setSpacing(10)
        self.alpha_name = StringVar(value="—")
        self.alpha_location = StringVar(value="")
        self.alpha_time = StringVar(value="")
        name_label = Label(textvariable=self.alpha_name, wrap=True)
        name_label.setObjectName("AlphaName")
        self.location_label = Label(textvariable=self.alpha_location, style="Field.TLabel", wrap=True)
        info.addWidget(name_label)
        info.addWidget(self.location_label)
        info.addWidget(Label(textvariable=self.alpha_time, wrap=True))
        info.addStretch(1)
        body.addLayout(info, 1)
        layout.addLayout(body, 1)
        layout.addWidget(self._build_footer("alpha"))

    def _build_cave_page(self) -> None:
        layout = QVBoxLayout(self.cave_page)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        self.cave_status = StringVar(value="正在等待洞窟资料")
        self.gem_type = StringVar(value="宝石属性：—")
        layout.addWidget(Label(textvariable=self.cave_status, style="StatusInfo.TLabel", wrap=True))
        layout.addWidget(Label(textvariable=self.gem_type, style="Field.TLabel"))

        self.cave_slots = {}
        layout.addWidget(self._build_slot_group("普通单遇", "singles", 5))
        lower = QHBoxLayout()
        lower.setSpacing(10)
        lower.addWidget(self._build_slot_group("稀有单遇", "rare_singles", 2), 1)
        lower.addWidget(self._build_slot_group("三只群怪", "hordes", 2), 1)
        layout.addLayout(lower)
        layout.addStretch(1)
        layout.addWidget(self._build_footer("cave"))

    def _build_slot_group(self, title: str, key: str, count: int) -> QWidget:
        row = QHBoxLayout()
        row.setSpacing(8)
        self.cave_slots[key] = []
        for _ in range(count):
            slot = QtEncounterSlot(self, self.atlas, self.database)
            row.addWidget(slot, 1)
            self.cave_slots[key].append(slot)
        return window_frame(title, row)

    def _build_footer(self, kind: str) -> Frame:
        footer = Frame()
        col = QVBoxLayout(footer)
        col.setContentsMargins(0, 6, 0, 0)
        col.setSpacing(4)
        col.addWidget(Label(textvariable=self.status_vars[kind], wrap=True))
        line = QHBoxLayout()
        line.addWidget(Label(textvariable=self.clock_vars[kind], style="Muted.TLabel"), 1)
        line.addWidget(Button("来源网页", lambda k=kind: webbrowser.open(SOURCE_URLS[k])))
        col.addLayout(line)
        return footer

    def _tab_changed(self, _event=None) -> None:
        kind = self.current_kind()
        if kind is None and self.market_workspace is None:
            self.market_workspace = QtMarketWorkspace(
                self.market_page,
                autostart=self.network_enabled,
                cache_path=self.cache_path.with_name("market_cache.json"),
            )
            self.market_layout.addWidget(self.market_workspace, 1)
        for control in (self.refresh_button, self.interval_combo, self.auto_check, self.fixed_hint):
            control.hide()
        if kind is not None:
            self.refresh_button.show()
        if kind == "alpha":
            self.interval_combo.show()
            self.auto_check.show()
        elif kind == "cave":
            self.fixed_hint.show()
        self._update_refresh_button()

    def destroy(self) -> None:
        self.closed = True
        if self.poll_after is not None:
            self.after_cancel(self.poll_after)
            self.poll_after = None
        if self.market_workspace is not None:
            self.market_workspace.destroy()
        self.atlas.close()
