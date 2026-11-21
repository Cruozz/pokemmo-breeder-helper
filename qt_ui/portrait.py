"""Qt host for PokedexPortrait (normal/shiny click & keyboard toggle, reusing pokedex_portrait.py)."""
from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QToolButton, QVBoxLayout

from . import tk_shim

tk_shim.install()

import pokedex_portrait  # noqa: E402
from pokedex_portrait import PORTRAIT_SIZE, PortraitAtlas  # noqa: E402

from .compat import StringVar  # noqa: E402
from .route_views import _StopInit, _TkHost  # noqa: E402
from .tk_widgets import Label  # noqa: E402


class _PortraitButton(QToolButton):
    def __init__(self, on_toggle, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PortraitButton")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setText("暂无图片")
        self.setEnabled(False)
        self._on_toggle = on_toggle
        self.clicked.connect(on_toggle)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._on_toggle()
            return
        super().keyPressEvent(event)

    def configure(self, **kwargs) -> None:
        if "image" in kwargs:
            image = kwargs["image"]
            if image not in ("", None) and hasattr(image, "pixmap"):
                self.setIcon(QIcon(image.pixmap))
                self.setIconSize(QSize(image.pixmap.width(), image.pixmap.height()))
            else:
                self.setIcon(QIcon())
        if "text" in kwargs:
            self.setText(str(kwargs["text"]))
        if "state" in kwargs:
            self.setEnabled(str(kwargs["state"]) != "disabled")

    config = configure

    def instate(self, states) -> bool:
        for state in states or ():
            if state == "disabled" and self.isEnabled():
                return False
            if state == "!disabled" and not self.isEnabled():
                return False
        return True


class QtPokedexPortrait(_TkHost, _StopInit, pokedex_portrait.PokedexPortrait):
    render = pokedex_portrait.PokedexPortrait.render

    def __init__(self, parent=None, atlas: PortraitAtlas | None = None) -> None:
        _TkHost.__init__(self, parent)
        self.setFixedWidth(184)
        self.setMinimumHeight(210)
        self.atlas = atlas if atlas is not None else PortraitAtlas()
        self.species_id = None
        self.species_name = ""
        self.shiny = False
        self.photo = None
        self.photos = {}
        self.error = ""
        self.picture_size = PORTRAIT_SIZE
        self.caption = StringVar(value="选择精灵查看图片")
        self.button = _PortraitButton(self.toggle, self)
        self.caption_label = Label(textvariable=self.caption, style="Muted.TLabel", wrap=True, parent=self)
        self.caption_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 8, 4)
        layout.setSpacing(4)
        layout.addWidget(self.button, 1)
        layout.addWidget(self.caption_label)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._resize(SimpleNamespace(width=event.size().width(), height=event.size().height()))

    def destroy(self) -> None:
        self.photos.clear()
        self.photo = None
        self.atlas.close()
