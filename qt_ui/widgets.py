"""Small shared building blocks for the pixel-style Qt UI."""
from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QLayout, QVBoxLayout, QWidget


def window_frame(title: str, *contents: QWidget | QLayout, red: bool = False) -> QFrame:
    """A GBA text window: dark frame, white gap, blue (or red) ring, with a small header line."""
    from .tk_widgets import Frame

    frame = Frame(objectName="WindowRed" if red else "Window")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(10, 6, 10, 8)
    layout.setSpacing(6)
    if title:
        layout.addWidget(QLabel(f"■ {title}", objectName="Section"))
    for item in contents:
        if isinstance(item, QLayout):
            layout.addLayout(item)
        else:
            layout.addWidget(item, 1 if not isinstance(item, QLabel) else 0)
    return frame


def push_button(text: str, variant: str = "", parent: QWidget | None = None):
    from PySide6.QtWidgets import QPushButton

    button = QPushButton(text, parent)
    if variant:
        button.setProperty("variant", variant)
    return button
