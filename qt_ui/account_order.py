"""Qt account ordering dialog: a local draft; Save is the only commit action (mirrors account_order_dialog.py)."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QListWidget

from .tk_widgets import Button, Label


class QtAccountOrderDialog:
    def __init__(self, window, accounts: list[str], on_save: Callable[[list[str]], bool],
                 on_save_deletions: Callable[[list[str], list[str]], bool] | None = None) -> None:
        self.window = window
        self.on_save = on_save
        self.on_save_deletions = on_save_deletions
        self.removed_accounts: list[str] = []
        window.title("账号排序")
        window.resize(460, 440)
        window.minsize(400, 330)
        window.protocol("WM_DELETE_WINDOW", self.cancel)
        window.body.addWidget(Label("拖动或上移 / 下移调整顺序。\n删除账号及其素材在保存时确认，取消不生效。", wrap=True))
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.addItems(accounts)
        self.list.currentRowChanged.connect(lambda _row: self._update_controls())
        self.list.model().rowsMoved.connect(lambda *_: self._update_controls())
        window.body.addWidget(self.list, 1)
        movement = QHBoxLayout()
        self.up_button = Button("上移", lambda: self.move_selected(-1))
        self.down_button = Button("下移", lambda: self.move_selected(1))
        self.delete_button = Button("删除账号", self.delete_selected, "Danger.TButton")
        self.position = Label("")
        movement.addWidget(self.up_button)
        movement.addWidget(self.down_button)
        if on_save_deletions is not None:
            movement.addWidget(self.delete_button)
        movement.addStretch(1)
        movement.addWidget(self.position)
        window.body.addLayout(movement)
        self.deletion_note = Label("", style="Muted.TLabel")
        window.body.addWidget(self.deletion_note)
        footer = QHBoxLayout()
        footer.addStretch(1)
        footer.addWidget(Button("取消", self.cancel))
        footer.addWidget(Button("保存并重新排列", self.save, "Primary.TButton"))
        window.body.addLayout(footer)
        QShortcut(QKeySequence("Alt+Up"), self.list, activated=lambda: self.move_selected(-1))
        QShortcut(QKeySequence("Alt+Down"), self.list, activated=lambda: self.move_selected(1))
        QShortcut(QKeySequence(Qt.Key.Key_Return), window, activated=self.save)
        if accounts:
            self.list.setCurrentRow(0)
        self._update_controls()
        window.grab_set()
        self.list.setFocus()

    def ordered_accounts(self) -> list[str]:
        return [self.list.item(row).text() for row in range(self.list.count())]

    def _update_controls(self) -> None:
        row, count = self.list.currentRow(), self.list.count()
        self.up_button.configure(state="normal" if row > 0 else "disabled")
        self.down_button.configure(state="normal" if 0 <= row < count - 1 else "disabled")
        self.delete_button.configure(state="normal" if row >= 0 else "disabled")
        self.position.configure(text=f"第 {row + 1} / {count} 位" if row >= 0 else f"共 {count} 个账号")

    def move_selected(self, direction: int) -> None:
        row = self.list.currentRow()
        target = max(0, min(self.list.count() - 1, row + direction))
        if row < 0 or target == row:
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)
        self._update_controls()

    def delete_selected(self) -> None:
        row = self.list.currentRow()
        if row < 0 or self.on_save_deletions is None:
            return
        self.removed_accounts.append(self.list.takeItem(row).text())
        if self.list.count():
            self.list.setCurrentRow(min(row, self.list.count() - 1))
        self.deletion_note.configure(text=f"待删除 {len(self.removed_accounts)} 个账号及其素材；保存后生效。")
        self._update_controls()

    def save(self) -> None:
        saved = (self.on_save_deletions(self.ordered_accounts(), self.removed_accounts)
                 if self.removed_accounts and self.on_save_deletions else self.on_save(self.ordered_accounts()))
        if saved:
            self.window._close_callback = None
            self.window.destroy()

    def cancel(self) -> None:
        self.window._close_callback = None
        self.window.destroy()
