"""Qt hosts for the shared route mind map and text steps.

The drawing, layout, hit-testing and keyboard logic stay in ``mind_map.BreedingMindMap`` and
``route_view.BreedingTextSteps``; these subclasses only replace the Tk frames, toolbar and scrollbars,
and draw on the Tk-compatible ``tk_canvas.Canvas``.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QRadioButton, QVBoxLayout

import mind_map
import route_view
from mind_map import StringVar

from .compat import Scheduler
from .diagnostics import log_ui_error
from .route_map import PixelRouteMapMixin
from .route_steps import KanbanTextStepsMixin
from .tk_canvas import Canvas
from .tk_widgets import Button, Frame, Label
from .widgets import FlowLayout

_scheduler = Scheduler()


class _TkHost(Frame):
    """Frame that also answers the after/update calls the shared view classes make on themselves."""

    def after(self, delay_ms, callback=None, *args):
        return _scheduler.after(delay_ms, callback, *args)

    def after_idle(self, callback, *args):
        return _scheduler.after_idle(callback, *args)

    def after_cancel(self, token) -> None:
        _scheduler.after_cancel(token)

    def update_idletasks(self) -> None:
        return None

    def __str__(self) -> str:  # tkinter.Misc.__str__ would need a Tk path name
        return f"{type(self).__name__}#{id(self)}"


class _StopInit:
    """Ends Qt's cooperative __init__ chain before it reaches the Tk-based base class."""

    def __init__(self, *_args, **_kwargs) -> None:
        pass


class _NullScrollbar:
    def set(self, *_args) -> None:
        return None


class QtBreedingMindMap(_TkHost, PixelRouteMapMixin, _StopInit, mind_map.BreedingMindMap):
    render = PixelRouteMapMixin.render  # QWidget.render would shadow the map renderer

    def __init__(self, parent=None, *, colors, font_family, on_step_activate, on_step_select=None, on_step_progress_toggle=None,
                 on_completed_sources_toggle=None, on_material_exclude=None, asset_root: Path | None = None) -> None:
        _TkHost.__init__(self)
        self.colors = colors
        self.font_family = font_family
        self.on_step_activate = on_step_activate
        self.on_step_select = on_step_select
        self.on_step_progress_toggle = on_step_progress_toggle
        self.on_completed_sources_toggle = on_completed_sources_toggle
        self.on_material_exclude = on_material_exclude
        self.root_node = None
        self.nodes_by_key = {}
        self.positions = {}
        self.subtree_widths = {}
        self.zoom = 1.0
        self.selected_key = ""
        self._center_after_id = None
        self._panning = False
        self._content_w1 = 640.0
        self._content_h1 = 260.0
        resource_base = Path(getattr(sys, "_MEIPASS", Path(mind_map.__file__).resolve().parent))
        self.asset_root = asset_root or resource_base / "assets"
        self._pokemon_atlas = self._load_atlas(self.asset_root / "pokemon_atlas.png")
        self._item_atlas = self._load_atlas(self.asset_root / "item_atlas.png")
        self._photo_images = []
        self._pokemon_photo_cache = {}
        self._item_photo_cache = {}

        toolbar = FlowLayout()
        toolbar.setSpacing(6)
        toolbar.addWidget(Label("按住左键拖动平移 · 滚轮上下、Shift+滚轮左右 · Ctrl+滚轮缩放 · 单击看详情 · 勾选框核销 · 双击切换孵化中/展开来源",
                                style="Muted.TLabel", wrap=True), 1)
        self._layout_buttons = {}
        for mode, text in (("horizontal", "横向树"), ("pyramid", "金字塔")):
            button = Button(text, lambda m=mode: self._choose_layout(m))
            button.setObjectName("MapLayoutToggle")
            button.setCheckable(True)
            button.setChecked(self.layout_mode == mode)
            self._layout_buttons[mode] = button
            toolbar.addWidget(button)
        self.fit_button = Button("适应窗口", self.fit_view)
        toolbar.addWidget(self.fit_button)
        toolbar.addWidget(Button("+", lambda: self.set_zoom(self.zoom + 0.1)))
        toolbar.addWidget(Button("100%", lambda: self.set_zoom(1.0)))
        toolbar.addWidget(Button("－", lambda: self.set_zoom(self.zoom - 0.1)))
        legend = FlowLayout()
        legend.setSpacing(6)
        legend.addWidget(Label("左侧色条：", style="Muted.TLabel"))
        for text, color in (
            ("红＝母体主线", "#D84830"), ("紫＝性格手", "#8058C8"),
            ("橙＝遗传技能", "#E08018"), ("灰＝IV 素材", "#687088"),
        ):
            swatch = Label(text)
            swatch.setStyleSheet(f"color: {color};")
            legend.addWidget(swatch)
        legend.addWidget(Label("｜ 底色：蓝＝公 粉＝母 灰＝未定 ｜ 角标：绿勾＝已有/已完成 !＝可执行 …＝孵化中 ?＝待采购"
                               " ｜ 灰色 31＝目标为 X 的项，不计入 V 数", style="Muted.TLabel", wrap=True), 1)
        self.detail_var = StringVar(value="单击节点可在这里查看未截断的完整信息。")
        self.detail_label = Label(textvariable=self.detail_var, style="Muted.TLabel", wrap=True)
        self.canvas = Canvas(background="#ECF6F0")
        self.canvas.setMinimumHeight(460)

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addLayout(toolbar)
        column.addLayout(legend)
        column.addWidget(self.detail_label)
        column.addWidget(self.canvas, 1)

        for sequence, handler in (
            ("<Button-1>", self._on_left_press), ("<B1-Motion>", self._on_left_drag),
            ("<ButtonRelease-1>", self._on_left_release), ("<Double-Button-1>", self._on_double_click),
            ("<MouseWheel>", self._on_mousewheel), ("<Shift-MouseWheel>", self._on_shift_mousewheel),
            ("<Control-MouseWheel>", self._on_ctrl_mousewheel), ("<ButtonPress-2>", self._start_pan),
            ("<B2-Motion>", self._drag_pan), ("<ButtonRelease-2>", self._stop_pan),
            ("<Shift-ButtonPress-1>", self._start_pan), ("<Shift-B1-Motion>", self._drag_pan),
            ("<Shift-ButtonRelease-1>", self._stop_pan), ("<space>", self._activate_selected),
            ("<Return>", self._activate_selected), ("<e>", self._exclude_selected), ("<m>", self._toggle_progress_selected),
        ):
            self.canvas.bind(sequence, handler)

    def _choose_layout(self, mode: str) -> None:
        PixelRouteMapMixin.layout_mode = mode
        for name, button in self._layout_buttons.items():
            button.setChecked(name == mode)
        self.render(center=True)


class QtBreedingTextSteps(_TkHost, KanbanTextStepsMixin, _StopInit, route_view.BreedingTextSteps):
    def destroy(self) -> None:
        if self._draw_after is not None:
            self.after_cancel(self._draw_after)
            self._draw_after = None
        self.deleteLater()

    # A failure here used to leave the board silently on its empty message; show and log it instead.
    def set_root(self, root, empty_message="暂无可显示的路线"):
        self._guard(KanbanTextStepsMixin.set_root, root, empty_message)

    def _resize(self, event):
        self._guard(KanbanTextStepsMixin._resize, event)

    def _draw(self):
        self._guard(KanbanTextStepsMixin._draw)

    def _guard(self, method, *args) -> None:
        try:
            method(self, *args)
        except Exception as exc:
            path = log_ui_error("文字步骤", exc)
            self._draw_after = None
            self.canvas.delete("all")
            self.canvas.create_text(16, 16, anchor="nw", fill="#A02818", font=(self.font_family, -12),
                                    width=max(200, self.canvas.winfo_width() - 32),
                                    text=f"文字步骤绘制失败：{type(exc).__name__}: {exc}\n详情已写入 {path}，请把此文件发给作者。")

    def __init__(self, parent=None, *, colors, font_family, pokemon_photo, item_photo=None,
                 on_step_select=None, on_step_activate=None) -> None:
        _TkHost.__init__(self)
        self.colors, self.font_family = colors, font_family
        self.pokemon_photo = pokemon_photo
        self.item_photo = item_photo
        self.on_step_select = on_step_select
        self.on_step_activate = on_step_activate
        self.root_node = None
        self.steps = []
        self.selected_key = ""
        self.empty_message = "暂无可显示的路线"
        self._draw_after = None
        self._layouts = []
        self._starts = []
        self._height = 1
        self._lanes = []
        self._card_rects = {}
        self._key_nodes = {}
        self._result_rect = None
        self.canvas = Canvas(background="#FFF6E9")
        self.canvas.setMinimumHeight(360)
        self.scrollbar = _NullScrollbar()
        self.canvas.configure(yscrollcommand=self._scrolled)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.canvas, 1)
        self.canvas.bind("<Configure>", self._resize)
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        for key, amount in (("Up", -1), ("Down", 1)):
            self.canvas.bind(f"<{key}>", lambda _event, n=amount: self._scroll(n, "units"))
        self.canvas.bind("<Home>", lambda _event: self.canvas.yview_moveto(0))
        self.canvas.bind("<End>", lambda _event: self.canvas.yview_moveto(1))


class QtBreedingRouteView(_TkHost, _StopInit, route_view.BreedingRouteView):
    def __init__(self, parent=None, **map_options) -> None:
        _TkHost.__init__(self)
        self.mode = StringVar(value="map")
        self.root_node = None
        self.text_root = None
        self.empty_message = "暂无可显示的路线"
        bar = QHBoxLayout()
        group = QButtonGroup(self)
        radios = {}
        for value, text in (("map", "思维导图"), ("text", "文字步骤")):
            radio = QRadioButton(text)
            radio.setChecked(value == "map")
            radio.toggled.connect(lambda checked, v=value: checked and (self.mode.set(v), self._show_mode()))
            group.addButton(radio)
            bar.addWidget(radio)
            radios[value] = radio
        self.mode.changed.connect(lambda value: radios.get(value) and not radios[value].isChecked() and radios[value].setChecked(True))
        bar.addStretch(1)
        self.map = QtBreedingMindMap(**map_options)
        self.text = QtBreedingTextSteps(colors=map_options["colors"], font_family=map_options["font_family"],
                                        pokemon_photo=self.map._pokemon_photo, item_photo=self.map._item_photo,
                                        on_step_select=map_options.get("on_step_select"),
                                        on_step_activate=map_options.get("on_step_activate"))
        self._map_dirty = self._text_dirty = False
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(bar)
        column.addWidget(self.map, 1)
        column.addWidget(self.text, 1)
        self.text.hide()

    def _show_mode(self) -> None:
        # Rebuild the board whenever it is shown: cheap, and it can never stay on a stale/empty draw.
        if self.mode.get() == "text":
            self._text_dirty = True
        route_view.BreedingRouteView._show_mode(self)
