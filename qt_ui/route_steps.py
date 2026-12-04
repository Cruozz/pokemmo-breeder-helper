"""Pokéball-Pop kanban for the Qt text-steps view.

``KanbanTextStepsMixin`` replaces the vertical list of ``route_view.BreedingTextSteps`` with
cream-board lanes (one per dependency stage) of rounded ink-outlined cards.  Stages still
come from the shared ``route_view.text_steps``; everything is drawn through the
Tk-compatible ``tk_canvas.Canvas``, tagged ``step:{key}`` / ``activate:{key}`` for clicks.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetricsF

from mind_map import counted_perfect_ivs, off_target_perfect
from route_view import text_steps

from .route_map import DRAG_THRESHOLD, font_metrics

INK = "#1D1B2E"
MUTED = "#5E5A72"
LANE_FILL = "#FFFBF4"
LANE_DASH = "#8E8A99"
LANE_FINAL = "#FFF4CC"
GREEN = "#14915A"
GREEN_SOFT = "#D5F4E3"
YELLOW = "#FFCB05"
YELLOW_SOFT = "#FFF1B8"
RED = "#EF3B36"
RED_SOFT = "#FFF0EF"
BLUE = "#2F6FDB"
PINK = "#E8458B"
VIOLET = "#7C4DDB"
GREY = "#ECE7DE"
ORANGE = "#D88818"
ORANGE_SOFT = "#FFE8C8"
DIVIDER = "#D2CFD8"

STAT_SHORT = ("HP", "攻", "防", "特攻", "特防", "速")
STAT_CHIPS = ("#FF5959", "#F5AC78", "#FAE078", "#9DB7F5", "#A7DB8D", "#FA92B2")

MARGIN = 14
LANE_PAD = 12
CARD_W = 236
CARD_PAD = 12
CARD_GAP = 12
LANE_GAP = 16
CHIP_H = 18
CHIP_GAP = 4
PARENT_ROW_H = 44

NATURE_SKIP = {"", "随机", "性格未知", "未登记"}
IV_ANY = {"", "X", "-", "NONE", "任意"}
GENDER_MARK = {"M": ("♂", BLUE), "F": ("♀", PINK)}


class KanbanTextStepsMixin:
    """Overrides layout/draw/click of BreedingTextSteps; keep it left of the base class."""

    # ---- fonts / text ----
    def _font(self, bold: bool = False) -> tuple:
        return (self.font_family, -12, "bold") if bold else (self.font_family, -12)

    def _fm(self, bold: bool = False) -> QFontMetricsF:
        return font_metrics(self._font(bold))

    def _text(self, *args, **kwargs) -> int:
        kwargs.setdefault("margin", 1)
        return self.canvas.create_text(*args, **kwargs)

    def _elide(self, text: str, width: float, bold: bool = False) -> str:
        if not text or width <= 4:
            return ""
        return self._fm(bold).elidedText(text, Qt.TextElideMode.ElideRight, width)

    # ---- lifecycle ----
    def set_root(self, root, empty_message="暂无可显示的路线"):
        same = bool(self.root_node and root and self.root_node.key == root.key)
        self.root_node, self.empty_message = root, empty_message
        self.steps = text_steps(root)
        if not same:
            self.selected_key = ""
            self.canvas.yview_moveto(0)
        self._layout()
        self._schedule_draw()

    def _resize(self, _event):
        self._layout()
        self._schedule_draw()

    def _scrolled(self, first, last):
        self.scrollbar.set(first, last)

    def _yview(self, *args):
        self.canvas.yview(*args)
        return "break"

    def _scroll(self, amount, unit="units"):
        return self._yview("scroll", amount, unit)

    def _wheel(self, event):
        self.canvas.wheel_scroll(event.delta)
        return "break"

    # Left button: drag scrolls the board, a still press-release clicks (stamps, 孵出并核销).
    def _press(self, event):
        self.canvas.focus_set()
        self._press_at = (event.x, event.y)
        self._dragging = False
        self.canvas.scan_mark(event.x, event.y)
        return "break"

    def _drag(self, event):
        press = getattr(self, "_press_at", None)
        if press is None:
            return "break"
        if not self._dragging:
            if abs(event.x - press[0]) + abs(event.y - press[1]) < DRAG_THRESHOLD:
                return "break"
            self._dragging = True
            self.canvas.configure(cursor="fleur")
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        return "break"

    def _release(self, event):
        press, self._press_at = getattr(self, "_press_at", None), None
        if getattr(self, "_dragging", False):
            self._dragging = False
            self.canvas.configure(cursor="")
            return "break"
        return self._click(event) if press is not None else "break"

    # ---- content helpers ----
    def _v_text(self, node) -> str:
        if node.iv_values:
            return f"{counted_perfect_ivs(node)}V"
        return node.iv_text

    def _header_items(self, node) -> list[tuple]:
        """Flow items for the card header: ("text"|"chip", label, fill, color, width)."""
        fm, fmb = self._fm(), self._fm(bold=True)
        items = []
        if node.step_number is not None:
            label = f"#{node.step_number}"
            items.append(("text", label, INK, True, fmb.horizontalAdvance(label)))
        if node.nature not in NATURE_SKIP:
            items.append(("chip", node.nature, YELLOW, INK, fm.horizontalAdvance(node.nature) + 12))
        for index, raw in enumerate((node.iv_values or ())[:6]):
            value = str(raw or "").strip().upper()
            if off_target_perfect(node, index):
                continue
            if value == "31":
                label = STAT_SHORT[index]
            elif value in IV_ANY or not value.isdigit():
                continue
            else:
                label = STAT_SHORT[index] + value
            items.append(("chip", label, STAT_CHIPS[index], INK, fm.horizontalAdvance(label) + 12))
        if node.route_moves:
            label = "技 " + "、".join(node.route_moves)
            items.append(("chip", label, ORANGE_SOFT, INK, fm.horizontalAdvance(label) + 12))
        mark = GENDER_MARK.get(node.gender)
        if mark:
            items.append(("text", mark[0], mark[1], True, fmb.horizontalAdvance(mark[0])))
        return items

    def _header_flow(self, node, avail: float) -> tuple[list, float]:
        """Wrap header items into rows; returns (rows, total height)."""
        rows, current, x = [], [], 0.0
        for item in self._header_items(node):
            width = min(item[4], avail)
            if current and x + CHIP_GAP + width > avail + 0.5:
                rows.append(current)
                current, x = [], 0.0
            current.append((item, x, width))
            x += width + CHIP_GAP
        if current:
            rows.append(current)
        height = len(rows) * CHIP_H + (len(rows) - 1) * CHIP_GAP if rows else 0
        return rows, height

    def _prep_lines(self, node) -> list[str]:
        texts = list(node.preparation_text or ())
        for parent in node.children:
            texts.extend(parent.preparation_text or ())
        seen, out = set(), []
        for text in texts:
            if text and text not in seen:
                seen.add(text)
                out.append(text)
        return out

    def _prep_height(self, text: str, width: float) -> float:
        bounds = self._fm().boundingRect(QRectF(0, 0, width, 10000), Qt.TextWrapFlag.TextWordWrap,
                                         f"配种前：{text}")
        return bounds.height() + 2

    def _card_height(self, node) -> float:
        inner = CARD_W - 2 * CARD_PAD
        v_width = self._fm().horizontalAdvance(self._v_text(node)) + 6
        _rows, header_h = self._header_flow(node, max(48, inner - v_width))
        height = CARD_PAD + header_h + 6 + 2 + 6
        if node.children:
            height += len(node.children) * PARENT_ROW_H + (len(node.children) - 1) * 4
        else:
            height += 16
        preps = self._prep_lines(node)
        if preps:
            height += 6 + sum(self._prep_height(text, inner) for text in preps)
        if node.actionable and not node.completed:
            height += 8 + 32
        return height + CARD_PAD

    def _state(self, node) -> tuple[str, str, str, str, bool]:
        """(card fill, stamp fill, stamp text color, stamp text, waiting style)."""
        if node.completed or node.kind in ("completed", "inventory"):
            return GREEN_SOFT, GREEN, "#FFFFFF", "已孵出", False
        if node.in_progress or node.kind == "in_progress":
            return ORANGE_SOFT, ORANGE, "#FFFFFF", "孵化中", False
        if node.kind == "purchase":
            return RED_SOFT, RED, "#FFFFFF", "待采购", False
        if node.kind == "current" or node.actionable:
            return YELLOW_SOFT, YELLOW, INK, "可以孵啦", False
        stamp = "待启用" if node.status_text == "启用后执行" else "等待中"
        return "#FFFFFF", GREY, MUTED, stamp, True

    # ---- layout ----
    def _layout(self) -> None:
        self._lanes = []       # (QRectF, stage, total, done, vmax, final)
        self._card_rects = {}  # node key -> QRectF
        self._key_nodes = {}
        self._result_rect = None
        viewport_w = max(1, self.canvas.winfo_width())
        avail = max(1, viewport_w - 2 * MARGIN)

        stages: list[tuple[int, list]] = []
        for step in self.steps:
            if not stages or stages[-1][0] != step.stage:
                stages.append((step.stage, []))
            stages[-1][1].append(step.node)
            self._key_nodes[step.node.key] = step.node
        final_stage = next((step.stage for step in self.steps if step.node is self.root_node), None)

        x = MARGIN
        y = MARGIN
        line_h = 0.0
        max_x = MARGIN
        for stage, nodes in stages:
            count = len(nodes)
            columns = max(1, int((avail - 2 * LANE_PAD + CARD_GAP) // (CARD_W + CARD_GAP)))
            k = min(-(-count // 4), columns)
            lane_w = k * CARD_W + (k - 1) * CARD_GAP + 2 * LANE_PAD
            if x > MARGIN and x + lane_w > MARGIN + avail + 0.5:
                x = MARGIN
                y += line_h + LANE_GAP
                line_h = 0.0
            heights = [self._card_height(node) for node in nodes]
            rows = [nodes[i:i + k] for i in range(0, count, k)]
            cards_h = 0.0
            for index, row in enumerate(rows):
                row_h = max(heights[nodes.index(node)] for node in row)
                cards_h += row_h + (CARD_GAP if index else 0)
            lane_h = 10 + 24 + 10 + cards_h + LANE_PAD
            done = sum(1 for node in nodes if node.completed or node.kind in ("completed", "inventory"))
            vmax = max((counted_perfect_ivs(node) for node in nodes if node.iv_values), default=0)
            self._lanes.append((QRectF(x, y, lane_w, lane_h), stage, count, done, vmax, stage == final_stage))
            cy = y + 10 + 24 + 10
            offset = 0
            for row in rows:
                row_h = max(heights[offset + index] for index in range(len(row)))
                for index, node in enumerate(row):
                    self._card_rects[node.key] = QRectF(
                        x + LANE_PAD + index * (CARD_W + CARD_GAP), cy, CARD_W, heights[offset + index])
                cy += row_h + CARD_GAP
                offset += len(row)
            x += lane_w + LANE_GAP
            max_x = max(max_x, x - LANE_GAP)
            line_h = max(line_h, lane_h)

        if not self.steps and self.root_node is not None:
            self._key_nodes[self.root_node.key] = self.root_node
            self._result_rect = QRectF(MARGIN, MARGIN, CARD_W, 72)
            bottom = MARGIN + 72
            max_x = MARGIN + CARD_W
        else:
            bottom = y + line_h
        self.canvas.configure(scrollregion=(0, 0, max(viewport_w, max_x + MARGIN), bottom + MARGIN))

    # ---- drawing ----
    def _draw(self) -> None:
        self._draw_after = None
        self.canvas.delete("all")
        if self.canvas.winfo_width() < 10:
            return
        if not self._lanes and self._result_rect is None:
            self._text(MARGIN, MARGIN + 4, anchor="nw", text=self.empty_message,
                       fill=MUTED, font=self._font())
            return
        for rect, stage, total, done, vmax, final in self._lanes:
            self._draw_lane(rect, stage, total, done, vmax, final)
        for step in self.steps:
            self._draw_card(step.node)
        if self._result_rect is not None:
            self._draw_result_card()

    def _draw_lane(self, rect: QRectF, stage: int, total: int, done: int, vmax: int, final: bool) -> None:
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        if final:
            self.canvas.create_round_rectangle(x, y, x + w, y + h, 18, fill=LANE_FINAL,
                                               outline=INK, width=2.5)
        else:
            self.canvas.create_round_rectangle(x, y, x + w, y + h, 18, fill=LANE_FILL,
                                               outline=LANE_DASH, width=2, dash=(5, 4))
        cx, cy = x + LANE_PAD, y + 10
        self.canvas.create_oval(cx, cy, cx + 24, cy + 24, fill=INK, outline=INK)
        self._text(cx + 12, cy + 12, text=str(stage), fill="#FFFFFF", font=self._font(bold=True))
        self._text(cx + 32, cy + 12, anchor="w", text=f"第 {stage} 轮", fill=INK, font=self._font(bold=True))
        if vmax:
            label_x = cx + 32 + self._fm(bold=True).horizontalAdvance(f"第 {stage} 轮") + 8
            self._text(label_x, cy + 12, anchor="w", text=f"{vmax}V", fill=MUTED, font=self._font())
        pill = f"{done}/{total}"
        pill_w = self._fm().horizontalAdvance(pill) + 16
        self.canvas.create_round_rectangle(x + w - LANE_PAD - pill_w, cy + 1, x + w - LANE_PAD, cy + 23, 9,
                                           fill="#FFFFFF", outline=INK, width=2)
        self._text(x + w - LANE_PAD - pill_w / 2, cy + 12, text=pill, fill=INK, font=self._font(bold=True))

    def _draw_card(self, node) -> None:
        rect = self._card_rects[node.key]
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        tags = (f"step:{node.key}",)
        fill, stamp_fill, stamp_color, stamp_text, waiting = self._state(node)
        selected = node.key == self.selected_key

        if not waiting:
            self.canvas.create_round_rectangle(x + 3, y + 3, x + w + 3, y + h + 3, 14,
                                               fill=INK, outline="", tags=tags)
        card = self.canvas.create_round_rectangle(
            x, y, x + w, y + h, 14, fill=fill,
            outline=BLUE if selected else INK, width=3 if selected else 2.5,
            dash=(4, 3) if waiting else None, tags=tags)
        self.canvas.set_tooltip(card, "\n".join(
            str(value) for value in (node.title, node.detail, node.status_text, node.nature_text) if value))

        inner = w - 2 * CARD_PAD
        tx = x + CARD_PAD
        ty = y + CARD_PAD
        v_text = self._v_text(node)
        v_width = self._fm().horizontalAdvance(v_text) + 6
        rows, header_h = self._header_flow(node, max(48, inner - v_width))
        for row_index, row in enumerate(rows):
            row_y = ty + row_index * (CHIP_H + CHIP_GAP)
            for (kind, label, fill_c, color, _natural), item_x, item_w in row:
                ix = tx + item_x
                if kind == "chip":
                    self.canvas.create_round_rectangle(ix, row_y, ix + item_w, row_y + CHIP_H, CHIP_H / 2,
                                                       fill=fill_c, outline=INK, width=1.5, tags=tags)
                    shown = self._elide(label, item_w - 12)
                    self._text(ix + item_w / 2, row_y + CHIP_H / 2, text=shown,
                               fill=color, font=self._font(), tags=tags)
                else:
                    self._text(ix, row_y + CHIP_H / 2, anchor="w", text=label,
                               fill=color, font=self._font(bold=True), tags=tags)
        self._text(x + w - CARD_PAD, ty + 9, anchor="e", text=v_text,
                   fill=MUTED, font=self._font(), tags=tags)

        dy = ty + header_h + 6
        self.canvas.create_line(tx, dy + 1, x + w - CARD_PAD, dy + 1,
                                fill=DIVIDER, width=2, dash=(3, 3), tags=tags)

        row_y = dy + 8
        if node.children:
            for parent in node.children:
                self._draw_parent_row(parent, tx, row_y, inner, tags)
                row_y += PARENT_ROW_H + 4
        else:
            self._text(tx, row_y + 8, anchor="w", text="来源已折叠",
                       fill=MUTED, font=self._font(), tags=tags)
            row_y += 16

        preps = self._prep_lines(node)
        if preps:
            row_y += 2
            for text in preps:
                item = self._text(tx, row_y, anchor="nw", text=f"配种前：{text}", width=inner,
                                  fill=VIOLET, font=self._font(), tags=tags)
                bounds = self.canvas.bbox(item)
                row_y += (bounds[3] - bounds[1] if bounds else 14) + 2

        if node.actionable and not node.completed:
            by = row_y + 8
            self.canvas.create_round_rectangle(tx + 3, by + 3, tx + inner + 3, by + 35, 12,
                                               fill=INK, outline="", tags=tags)
            self.canvas.create_round_rectangle(tx, by, tx + inner, by + 32, 12, fill=YELLOW,
                                               outline=INK, width=2.5,
                                               tags=tags + (f"activate:{node.key}",))
            self._text(tx + inner / 2, by + 16, text="孵出并核销", fill=INK,
                       font=self._font(bold=True), tags=tags + (f"activate:{node.key}",))

        stamp_w = self._fm().horizontalAdvance(stamp_text) + 16
        self.canvas.create_round_rectangle(x + w - CARD_PAD - stamp_w, y - 10, x + w - CARD_PAD, y + 10, 8,
                                           fill=stamp_fill, outline=INK, width=2, tags=tags)
        self._text(x + w - CARD_PAD - stamp_w / 2, y, text=stamp_text,
                   fill=stamp_color, font=self._font(bold=True), tags=tags)

    def _draw_parent_row(self, parent, rx: float, ry: float, width: float, tags: tuple) -> None:
        fm, fmb = self._fm(), self._fm(bold=True)
        mark, mark_color = GENDER_MARK.get(parent.gender, ("–", MUTED))
        self._text(rx + 7, ry + 15, text=mark, fill=mark_color, font=self._font(bold=True), tags=tags)
        if parent.species_id:
            photo = self.pokemon_photo(parent.species_id, 28)
            if photo is not None:
                self.canvas.create_image(rx + 18 + 14, ry + 15, image=photo, anchor="center", tags=tags)

        right = rx + width
        if parent.item_keys:
            photo = self.item_photo(parent.item_keys[0], 20) if getattr(self, "item_photo", None) else None
            self.canvas.create_round_rectangle(right - 26, ry + 2, right, ry + 28, 8,
                                               fill="#FFF6E9", outline=INK, width=2, tags=tags)
            if photo is not None:
                self.canvas.create_image(right - 13, ry + 15, image=photo, anchor="center", tags=tags)
            right -= 34
        if parent.kind == "purchase":
            self.canvas.create_round_rectangle(right - 20, ry + 6, right, ry + 24, 6,
                                               fill=RED, outline=INK, width=1.5, tags=tags)
            self._text(right - 10, ry + 15, text="缺", fill="#FFFFFF", font=self._font(bold=True), tags=tags)
            right -= 26

        name = parent.species_name or parent.title
        name_x = rx + 50
        if name == "百变怪":
            chip_w = fm.horizontalAdvance(name) + 12
            self.canvas.create_round_rectangle(name_x, ry + 6, name_x + chip_w, ry + 24, 9,
                                               fill="#FFFFFF", outline=VIOLET, width=1.5, tags=tags)
            self._text(name_x + chip_w / 2, ry + 15, text=name, fill=VIOLET,
                       font=self._font(bold=True), tags=tags)
            name_x += chip_w + 6
        else:
            self._text(name_x, ry + 15, anchor="w",
                       text=self._elide(name, max(20, right - name_x - 40), bold=True),
                       fill=INK, font=self._font(bold=True), tags=tags)
            name_x += fmb.horizontalAdvance(self._elide(name, max(20, right - name_x - 40), bold=True)) + 6

        parts = []
        if parent.nature not in NATURE_SKIP:
            parts.append(parent.nature)
        parts += [STAT_SHORT[index] for index, raw in enumerate((parent.iv_values or ())[:6])
                  if str(raw or "").strip().upper() == "31" and not off_target_perfect(parent, index)]
        label = "·".join(parts) or parent.iv_text
        if label:
            self._text(name_x, ry + 15, anchor="w",
                       text=self._elide(label, max(0, right - name_x)),
                       fill=MUTED, font=self._font(), tags=tags)

        sub = parent.location or (f"← 步骤 {parent.step_number} 产物" if parent.step_number is not None else "")
        if sub:
            self._text(rx + 50, ry + 38, anchor="w", text=self._elide(sub, width - 52),
                       fill=MUTED, font=self._font(), tags=tags)

    def _draw_result_card(self) -> None:
        rect = self._result_rect
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        node = self.root_node
        tags = (f"step:{node.key}",)
        selected = node.key == self.selected_key
        self.canvas.create_round_rectangle(x + 3, y + 3, x + w + 3, y + h + 3, 14, fill=INK, outline="", tags=tags)
        card = self.canvas.create_round_rectangle(x, y, x + w, y + h, 14, fill=GREEN_SOFT,
                                                  outline=BLUE if selected else INK,
                                                  width=3 if selected else 2.5, tags=tags)
        self.canvas.set_tooltip(card, "\n".join(
            str(value) for value in (node.title, node.detail, node.status_text, node.nature_text) if value))
        if node.species_id:
            photo = self.pokemon_photo(node.species_id, 40)
            if photo is not None:
                self.canvas.create_image(x + 32, y + h / 2, image=photo, anchor="center", tags=tags)
        self._text(x + 60, y + h / 2 - 8, anchor="w", text=node.species_name or node.title,
                   fill=INK, font=self._font(bold=True), tags=tags)
        mark = GENDER_MARK.get(node.gender)
        if mark:
            self._text(x + 60, y + h / 2 + 10, anchor="w", text=mark[0], fill=mark[1],
                       font=self._font(bold=True), tags=tags)
        stamp_w = self._fm().horizontalAdvance("已拥有") + 16
        self.canvas.create_round_rectangle(x + w - CARD_PAD - stamp_w, y - 10, x + w - CARD_PAD, y + 10, 8,
                                           fill=GREEN, outline=INK, width=2, tags=tags)
        self._text(x + w - CARD_PAD - stamp_w / 2, y, text="已拥有",
                   fill="#FFFFFF", font=self._font(bold=True), tags=tags)

    # ---- interaction ----
    def _click(self, event=None):
        self.canvas.focus_set()
        ids = list(self.canvas.find_withtag("current"))
        if not ids and event is not None:
            x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
            ids = list(self.canvas.find_overlapping(x, y, x, y))
        for item_id in reversed(ids):
            tags = self.canvas.gettags(item_id)
            key = next((tag[5:] for tag in tags if tag.startswith("step:")), "")
            if not key:
                continue
            self.selected_key = key
            node = self._key_nodes.get(key)
            self._draw()
            if node is not None and node.step_number is not None:
                if self.on_step_select:
                    self.on_step_select(node.step_number)
                if f"activate:{key}" in tags and getattr(self, "on_step_activate", None):
                    self.on_step_activate(node.step_number)
            break
