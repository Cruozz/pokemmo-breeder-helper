"""Compact GBA-pixel route map for the Qt UI.

``PixelRouteMapMixin`` replaces the Tk card layout of ``mind_map.BreedingMindMap`` with
small gender-colored cards arranged in a left-to-right tree (default) or a top-down
pyramid.  Everything is still drawn through the Tk-compatible ``tk_canvas.Canvas``, so
the base class handlers (``node:``/``card:``/``check:``/``exclude:`` tags, click,
double-click and keyboard actions) keep working unchanged.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetricsF

from mind_map import MindMapNode, ROUTE_LABELS, off_target_perfect

from .tk_canvas import qt_font

CARD_W = 280
CARD_H = 74
MARGIN = 24
TAB_H = 18

GENDER_FILLS = {"M": "#D6E6FF", "F": "#FFDDE8"}
CARD_FILL = "#E8E8EE"
CARD_OUTLINE = "#283040"
SELECT_OUTLINE = "#D84830"

ROLE_COLORS = {
    "maternal": "#D84830",
    "nature": "#8058C8",
    "egg_move": "#E08018",
}
IV_ROLE_COLOR = "#687088"

STATUS_BADGES = {
    "completed": "#389858",
    "inventory": "#389858",
    "current": "#F8C030",
    "in_progress": "#D88818",
    "purchase": "#D84830",
}
STATUS_GLYPHS = {
    "current": ("!", "#303038"),
    "in_progress": ("…", "#FFFFFF"),
    "purchase": ("?", "#FFFFFF"),
}

NATURE_BADGES = {
    "爆性格：待确认": "待爆",
    "爆性格：是": "已爆",
    "爆性格：否": "未爆",
    "性格：锁定": "锁定",
}

IV_ANY = {"", "X", "-", "NONE", "任意"}
DRAG_THRESHOLD = 4  # pixels of left-button travel before a press becomes a pan instead of a click
ZOOM_RANGE = (0.4, 2.0)


@lru_cache(maxsize=64)
def font_metrics(font: tuple) -> QFontMetricsF:
    return QFontMetricsF(qt_font(font))


class PixelRouteMapMixin:
    """Overrides rendering/layout/zoom of BreedingMindMap; keep it left of the base class."""

    layout_mode = "horizontal"  # shared by every map in the session (main + detached)

    # ---- fonts / measurement ----
    def _font(self, px: float, bold: bool = False) -> tuple:
        size = -max(6, round(px * self.zoom))
        return (self.font_family, size, "bold") if bold else (self.font_family, size)

    def _fm(self, font) -> QFontMetricsF:
        return font_metrics(font)

    def _elide(self, text: str, font, width: float) -> str:
        if not text or width <= 4:
            return ""
        return self._fm(font).elidedText(text, Qt.TextElideMode.ElideRight, width)

    def _text(self, *args, **kwargs) -> int:
        # Bold ink spills a pixel left of the item rect; the margin keeps it inside.
        kwargs.setdefault("margin", 1)
        return self.canvas.create_text(*args, **kwargs)

    @staticmethod
    def _role_color(role: str) -> str:
        return ROLE_COLORS.get(role, IV_ROLE_COLOR)

    # ---- layout ----
    def _layout_horizontal(self, root: MindMapNode, margin: float, top: float, w: float, h: float) -> tuple[float, float]:
        """Leaves take consecutive rows in DFS order; parents center on their children.

        The root sits in the far-right column; edges run right-to-left.
        """
        max_depth = self._depth(root)
        pitch = h + self._scaled(12)
        column_gap = self._scaled(44)
        row = [0]

        def place(node: MindMapNode, depth: int) -> None:
            x = margin + (max_depth - depth) * (w + column_gap)
            if not node.children:
                y = top + row[0] * pitch
                row[0] += 1
            else:
                for child in node.children:
                    place(child, depth + 1)
                first = self.positions[node.children[0].key][1]
                last = self.positions[node.children[-1].key][1]
                y = (first + last) / 2
            self.positions[node.key] = (x, y)

        place(root, 0)
        total_w = margin + (max_depth + 1) * w + max_depth * column_gap + margin
        total_h = top + max(1, row[0]) * pitch - self._scaled(12) + margin
        return total_w, total_h

    def _layout_pyramid(self, root: MindMapNode, margin: float, top: float, w: float, h: float) -> tuple[float, float]:
        """Leaves take consecutive columns in DFS order; the root sits on top."""
        max_depth = self._depth(root)
        pitch = w + self._scaled(12)
        row_gap = self._scaled(40)
        column = [0]

        def place(node: MindMapNode, depth: int) -> None:
            y = top + depth * (h + row_gap)
            if not node.children:
                x = margin + column[0] * pitch
                column[0] += 1
            else:
                for child in node.children:
                    place(child, depth + 1)
                first = self.positions[node.children[0].key][0]
                last = self.positions[node.children[-1].key][0]
                x = (first + last) / 2
            self.positions[node.key] = (x, y)

        place(root, 0)
        total_w = margin + max(1, column[0]) * pitch - self._scaled(12) + margin
        total_h = top + (max_depth + 1) * h + max_depth * row_gap + margin
        return total_w, total_h

    # ---- render ----
    def render(self, empty_message: str = "暂无可显示的路线", *, center: bool = True) -> None:
        layout_buttons = getattr(self, "_layout_buttons", None)
        if layout_buttons:
            for name, button in layout_buttons.items():
                button.setChecked(name == self.layout_mode)
        self.canvas.delete("all")
        self.positions.clear()
        self.subtree_widths.clear()
        root = self.root_node
        if root is None:
            self._text(
                28, 30, anchor="nw", text=empty_message,
                fill=self.colors["muted"], font=(self.font_family, 10),
            )
            self.canvas.configure(scrollregion=(0, 0, 640, 260))
            self._content_w1, self._content_h1 = 640.0, 260.0
            return

        w = self._scaled(CARD_W)
        h = self._scaled(CARD_H)
        margin = self._scaled(MARGIN)
        top = margin + self._scaled(TAB_H + 4)  # reserve room for the root tab
        if self.layout_mode == "pyramid":
            total_w, total_h = self._layout_pyramid(root, margin, top, w, h)
        else:
            total_w, total_h = self._layout_horizontal(root, margin, top, w, h)
        pad = self._scaled(6)  # halo / highlight ring allowance
        self._draw_edges(root)
        self._draw_nodes(root)
        self.canvas.configure(scrollregion=(0, 0, total_w + pad, total_h + pad))
        self._content_w1 = (total_w + pad) / self.zoom
        self._content_h1 = (total_h + pad) / self.zoom
        if center:
            self._schedule_center_on_root()

    def _draw_edges(self, node: MindMapNode) -> None:
        w = self._scaled(CARD_W)
        h = self._scaled(CARD_H)
        x, y = self.positions[node.key]
        for child in node.children:
            cx, cy = self.positions[child.key]
            if self.layout_mode == "pyramid":
                mid_y = y + h + self._scaled(20)
                points = [cx + w / 2, cy, cx + w / 2, mid_y, x + w / 2, mid_y, x + w / 2, y + h]
            else:
                mid_x = x - self._scaled(22)
                points = [cx + w, cy + h / 2, mid_x, cy + h / 2, mid_x, y + h / 2, x, y + h / 2]
            self.canvas.create_line(
                *points, fill=self._role_color(child.route_role),
                width=max(2, round(3 * self.zoom)), joinstyle="round",
                tags=(f"edge:{child.key}",),
            )
            if set(node.route_moves) & set(child.route_moves):
                gap = self._scaled(4)
                self.canvas.create_line(
                    *[value + gap for value in points],
                    fill=ROLE_COLORS["egg_move"], width=max(2, round(2 * self.zoom)),
                    joinstyle="round", tags=(f"skill-edge:{child.key}",),
                )
            self._draw_edges(child)

    # ---- card ----
    def _draw_node(self, node: MindMapNode) -> None:
        s = self._scaled
        z = self.zoom
        x, y = self.positions[node.key]
        w = s(CARD_W)
        h = s(CARD_H)
        tags = (f"node:{node.key}",)
        selected = node.key == self.selected_key

        if node.kind == "current":
            pad = s(4)
            self.canvas.create_rectangle(
                x - pad, y - pad, x + w + pad, y + h + pad,
                fill="", outline="#F8C030", width=max(1, round(3 * z)), tags=tags,
            )
        if node.egg_move_highlight:
            pad = s(3)
            self.canvas.create_rectangle(
                x - pad, y - pad, x + w + pad, y + h + pad,
                fill="", outline=ROLE_COLORS["egg_move"], width=max(1, round(2 * z)), tags=tags,
            )

        if node is self.root_node:
            tab_h = s(TAB_H)
            self.canvas.create_rectangle(
                x, y - tab_h - s(2), x + w, y - s(2),
                fill="#C83C28", outline="#902818", width=1, tags=tags,
            )
            tab_label = " · ".join(
                part for part in ("目标", f"{node.iv_text} {node.nature}".strip()) if part
            )
            self._text(
                x + w / 2, y - s(2) - tab_h / 2, text=tab_label, fill="#FFFFFF",
                font=self._font(12, bold=True), tags=tags,
            )

        card_id = self.canvas.create_rectangle(
            x, y, x + w, y + h,
            fill=GENDER_FILLS.get(node.gender, CARD_FILL),
            outline=SELECT_OUTLINE if selected else CARD_OUTLINE,
            width=max(1, round((4 if selected else 2) * z)),
            tags=tags + (f"card:{node.key}",),
        )
        self.canvas.set_tooltip(card_id, self._node_tooltip(node))

        inset = max(1, round(2 * z))
        self.canvas.create_rectangle(
            x + inset, y + inset, x + inset + s(5), y + h - inset,
            fill=self._role_color(node.route_role), outline="", tags=tags,
        )

        # sprite box + corner badges
        self.canvas.create_rectangle(
            x + s(11), y + s(6), x + s(45), y + s(40),
            fill="#F8F8F8", outline="#C8C8D0", width=1, tags=tags,
        )
        if node.species_id:
            photo = self._pokemon_photo(node.species_id, max(8, round(32 * z)))
            if photo is not None:
                self.canvas.create_image(x + s(28), y + s(23), image=photo, anchor="center", tags=tags)
        corner_font = self._font(12, bold=True)
        if node.route_moves:
            bx, by = x + s(8), y + s(3)
            self.canvas.create_rectangle(bx, by, bx + s(14), by + s(14), fill=ROLE_COLORS["egg_move"],
                                         outline=CARD_OUTLINE, width=1, tags=tags)
            self._text(bx + s(7), by + s(7), text="技", fill="#FFFFFF", font=corner_font, tags=tags)
        if node.preparation_text:
            bx, by = x + s(8), y + s(29)
            self.canvas.create_rectangle(bx, by, bx + s(14), by + s(14), fill=ROLE_COLORS["nature"],
                                         outline=CARD_OUTLINE, width=1, tags=tags)
            self._text(bx + s(7), by + s(7), text="备", fill="#FFFFFF", font=corner_font, tags=tags)

        self._draw_row_top(node, x, y, w, tags)
        self._draw_row_iv(node, x, y, w, tags)
        self._draw_row_bottom(node, x, y, w, tags)

    def _draw_row_top(self, node: MindMapNode, x: float, y: float, w: float, tags: tuple) -> None:
        s = self._scaled
        z = self.zoom
        name_font = self._font(12, bold=True)
        has_checkbox = node.step_number is not None
        badge_color = STATUS_BADGES.get(node.kind)
        if has_checkbox and node.kind in ("completed", "inventory"):
            badge_color = None  # the checkbox already carries the tick
        badge_x = x + w - s(20)

        # the right-side controls reserve room first so the name can be elided against them
        right_limit = badge_x
        chip_font = self._font(12, bold=True)
        chip_w = 0.0
        if node.exclude_material_id:
            chip_w = self._fm(chip_font).horizontalAdvance("禁用") + s(10)
            right_limit -= chip_w + s(4)

        row_center = y + s(12)
        tx = x + s(51)
        if has_checkbox:
            box = s(12)
            check_tags = tags + (f"check:{node.key}",)
            self.canvas.create_rectangle(
                tx - s(3), y + s(3), tx + box + s(3), y + s(6) + box + s(3),
                fill="", outline="", tags=check_tags,
            )
            self.canvas.create_rectangle(
                tx, y + s(6), tx + box, y + s(6) + box,
                fill="#389858" if node.completed else "#FFFFFF",
                outline="#389858" if node.completed else CARD_OUTLINE,
                width=max(1, round(1.5 * z)), tags=check_tags,
            )
            if node.completed:
                self.canvas.create_line(
                    tx + box * 0.22, y + s(6) + box * 0.55,
                    tx + box * 0.42, y + s(6) + box * 0.78,
                    tx + box * 0.82, y + s(6) + box * 0.22,
                    fill="#FFFFFF", width=max(1, round(2 * z)), tags=check_tags,
                )
            tx += box + s(5)
        if node.step_number is not None:
            label = f"#{node.step_number}"
            self._text(tx, row_center, text=label, anchor="w",
                       fill=CARD_OUTLINE, font=name_font, tags=tags)
            tx += self._fm(name_font).horizontalAdvance(label) + s(4)

        gender_mark = {"M": ("♂", "#2858A8"), "F": ("♀", "#C8406C")}.get(node.gender)
        gender_w = self._fm(name_font).horizontalAdvance(gender_mark[0]) + s(4) if gender_mark else 0.0
        name = self._elide(node.species_name or node.title, name_font, right_limit - s(4) - tx - gender_w)
        self._text(tx, row_center, text=name, anchor="w",
                   fill="#303038", font=name_font, tags=tags)
        tx += self._fm(name_font).horizontalAdvance(name) + s(2)
        if gender_mark:
            self._text(tx, row_center, text=gender_mark[0], anchor="w",
                       fill=gender_mark[1], font=name_font, tags=tags)

        if node.exclude_material_id:
            exclude_tags = tags + (f"exclude:{node.key}",)
            chip_x = badge_x - s(4) - chip_w
            self.canvas.create_rectangle(
                chip_x, y + s(4), chip_x + chip_w, y + s(4) + s(16),
                fill="#FFE8E8", outline="#C83C28", width=1, tags=exclude_tags,
            )
            self._text(
                chip_x + chip_w / 2, y + s(4) + s(8), text="禁用",
                fill="#A02818", font=chip_font, tags=exclude_tags,
            )
        if badge_color:
            bx, by, bs = badge_x, y + s(4), s(16)
            self.canvas.create_rectangle(bx, by, bx + bs, by + bs, fill=badge_color,
                                         outline=CARD_OUTLINE, width=1, tags=tags)
            if node.kind in ("completed", "inventory"):
                self.canvas.create_line(
                    bx + bs * 0.2, by + bs * 0.55, bx + bs * 0.42, by + bs * 0.78,
                    bx + bs * 0.82, by + bs * 0.25,
                    fill="#FFFFFF", width=max(1, round(2 * z)), tags=tags,
                )
            else:
                glyph, color = STATUS_GLYPHS[node.kind]
                self._text(bx + bs / 2, by + bs / 2, text=glyph, fill=color,
                           font=self._font(12, bold=True), tags=tags)

    def _draw_row_iv(self, node: MindMapNode, x: float, y: float, w: float, tags: tuple) -> None:
        s = self._scaled
        row_y = y + s(26)
        tile_h = s(14)
        center = row_y + tile_h / 2
        limit = x + w - s(6)
        iv_font = self._font(12, bold=True)
        tx = x + s(51)
        if node.iv_values:
            if node.iv_text:
                self._text(tx, center, text=node.iv_text, anchor="w",
                           fill="#283850", font=iv_font, tags=tags)
                tx += self._fm(iv_font).horizontalAdvance(node.iv_text) + s(4)
            gap = s(2)
            tile_font = self._font(12, bold=True)
            tiles = []
            for index, raw in enumerate(node.iv_values[:6]):
                value = str(raw or "").strip().upper()
                if off_target_perfect(node, index):
                    tiles.append(("#E4E4EA", "#C8C8D0", "31", "#686878"))
                elif value == "31":
                    tiles.append(("#78C878", "#389858", "31", "#183818"))
                elif value in IV_ANY:
                    tiles.append(("#E4E4EA", "#C8C8D0", "X", "#A8A8B0"))
                else:
                    tiles.append(("#B8D0F8", "#4078C8", value[:2], "#183060"))
            fm = self._fm(tile_font)
            tile_w = max(
                s(16),
                max(fm.horizontalAdvance("31"),
                    max(fm.horizontalAdvance(label) for _f, _o, label, _c in tiles)) + s(4),
            )
            for index, (fill, outline, label, color) in enumerate(tiles):
                cell_x = tx + index * (tile_w + gap)
                self.canvas.create_rectangle(cell_x, row_y, cell_x + tile_w, row_y + tile_h,
                                             fill=fill, outline=outline, width=1, tags=tags)
                self._text(cell_x + tile_w / 2, row_y + tile_h / 2, text=label,
                           fill=color, font=tile_font, tags=tags)
            tx += 6 * tile_w + 5 * gap + s(4)
        elif node.iv_text:
            shown = self._elide(node.iv_text, iv_font, limit - tx)
            self._text(tx, center, text=shown, anchor="w",
                       fill="#283850", font=iv_font, tags=tags)
            tx += self._fm(iv_font).horizontalAdvance(shown) + s(4)

        if node.nature:
            nat_font = self._font(12)
            nat_w = self._fm(nat_font).horizontalAdvance(node.nature) + s(8)
            if tx + nat_w <= limit:
                self.canvas.create_rectangle(tx, row_y, tx + nat_w, row_y + tile_h,
                                             fill="#FFF0B8", outline="#C89010", width=1, tags=tags)
                self._text(tx + nat_w / 2, row_y + tile_h / 2, text=node.nature,
                           fill="#604800", font=nat_font, tags=tags)
                tx += nat_w + s(4)
        mini = NATURE_BADGES.get(node.nature_text)
        if mini:
            mini_font = self._font(12)
            mini_w = self._fm(mini_font).horizontalAdvance(mini) + s(8)
            if tx + mini_w <= limit:
                self.canvas.create_rectangle(tx, row_y, tx + mini_w, row_y + tile_h,
                                             fill="#EEE0FF", outline=ROLE_COLORS["nature"], width=1, tags=tags)
                self._text(tx + mini_w / 2, row_y + tile_h / 2, text=mini,
                           fill="#402878", font=mini_font, tags=tags)

    def _draw_row_bottom(self, node: MindMapNode, x: float, y: float, w: float, tags: tuple) -> None:
        s = self._scaled
        z = self.zoom
        center = y + s(57)
        small_font = self._font(12)
        icon = self._item_photo(node.item_keys[0], max(8, round(16 * z))) if node.item_keys else None
        held_label = node.held_item or "无道具"
        held_color = "#303038" if node.held_item else "#A8A8B0"
        held_w = self._fm(small_font).horizontalAdvance(held_label) + (s(18) if icon else 0)
        held_x = x + w - s(6) - held_w

        location = node.location or node.status_text
        loc_color = "#A02818" if location == "待采购" else "#686878"
        self._text(
            x + s(11), center,
            text=self._elide(location, small_font, held_x - s(4) - (x + s(11))),
            anchor="w", fill=loc_color, font=small_font, tags=tags,
        )
        if icon:
            self.canvas.create_image(held_x + s(8), center, image=icon, anchor="center", tags=tags)
        self._text(x + w - s(6), center, text=held_label, anchor="e",
                   fill=held_color, font=small_font, tags=tags)

    def _node_tooltip(self, node: MindMapNode) -> str:
        values = [node.title]
        if node.route_role in ROUTE_LABELS:
            values.append(ROUTE_LABELS[node.route_role])
        if node.location:
            values.append(node.location)
        if node.route_moves:
            values.append("遗传技能：" + "、".join(node.route_moves))
        if node.iv_values:
            values.append(f"{node.iv_text or '个体值'} " + "/".join(node.iv_values))
        elif node.iv_text:
            values.append(node.iv_text)
        if node.nature:
            values.append(f"性格：{node.nature}")
        values.extend(value for value in (node.detail, node.item_text, node.status_text, node.nature_text) if value)
        return "\n".join(str(value) for value in values)

    # ---- selection / zoom / view ----
    def _refresh_selection(self) -> None:
        for key, _node in self.nodes_by_key.items():
            selected = key == self.selected_key
            self.canvas.itemconfigure(
                f"card:{key}",
                outline=SELECT_OUTLINE if selected else CARD_OUTLINE,
                width=max(1, round((4 if selected else 2) * self.zoom)),
            )

    def set_zoom(self, value: float, anchor: tuple[float, float] | None = None) -> None:
        next_zoom = max(ZOOM_RANGE[0], min(ZOOM_RANGE[1], round(value, 1)))
        if next_zoom == self.zoom:
            return
        if self._center_after_id is not None:
            try:
                self.after_cancel(self._center_after_id)
            except Exception:
                pass
            self._center_after_id = None

        self.update_idletasks()
        anchor_x, anchor_y = anchor or (
            max(1, self.canvas.winfo_width()) / 2,
            max(1, self.canvas.winfo_height()) / 2,
        )
        logical_x = self.canvas.canvasx(anchor_x) / self.zoom
        logical_y = self.canvas.canvasy(anchor_y) / self.zoom
        self.zoom = next_zoom
        self.render(center=False)
        self.update_idletasks()

        region = self.canvas.bbox("all")
        if region:
            width = max(1, region[2] - region[0])
            height = max(1, region[3] - region[1])
            desired_left = logical_x * self.zoom - anchor_x
            desired_top = logical_y * self.zoom - anchor_y
            self.canvas.xview_moveto(max(0.0, (desired_left - region[0]) / width))
            self.canvas.yview_moveto(max(0.0, (desired_top - region[1]) / height))

    def fit_view(self) -> None:
        content_w = getattr(self, "_content_w1", 0.0)
        content_h = getattr(self, "_content_h1", 0.0)
        if self.root_node is None or not content_w or not content_h:
            return
        ratio = min(
            max(1, self.canvas.winfo_width() - 16) / content_w,
            max(1, self.canvas.winfo_height() - 16) / content_h,
        )
        zoom = math.floor(max(0.4, min(1.0, ratio)) * 10) / 10
        if zoom != self.zoom:
            self.set_zoom(zoom)
        self.canvas.xview_moveto(0.0)
        self.canvas.yview_moveto(0.0)

    def _center_on_root(self) -> None:
        self._center_after_id = None
        root = self.root_node
        if root is None or root.key not in self.positions:
            return
        target = None
        order = []
        stack = [root]
        while stack:
            node = stack.pop()
            order.append(node)
            stack.extend(reversed(node.children))
        for node in order:
            if node.kind in ("current", "in_progress"):
                target = node
                break
        node = target or root
        x, y = self.positions[node.key]
        self.canvas.centerOn(x + self._scaled(CARD_W) / 2, y + self._scaled(CARD_H) / 2)

    # ---- wheel: scroll, Shift sideways, Ctrl zoom ----
    def _on_mousewheel(self, event):
        self.canvas.wheel_scroll(event.delta)
        return "break"

    def _on_shift_mousewheel(self, event):
        self.canvas.wheel_scroll(event.delta, horizontal=True)
        return "break"

    def _on_ctrl_mousewheel(self, event):
        if event.delta:
            self.set_zoom(self.zoom + (0.1 if event.delta > 0 else -0.1), (event.x, event.y))
        return "break"

    # ---- left button: drag anywhere (cards included) pans, a still press-release clicks ----
    def _on_left_press(self, event):
        self.canvas.focus_set()
        self._press_at = (event.x, event.y)
        self._panning = False
        self.canvas.scan_mark(event.x, event.y)
        return "break"

    def _on_left_drag(self, event):
        press = getattr(self, "_press_at", None)
        if press is None:
            return "break"
        if not self._panning:
            if abs(event.x - press[0]) + abs(event.y - press[1]) < DRAG_THRESHOLD:
                return "break"
            self._panning = True
            self.canvas.configure(cursor="fleur")
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        return "break"

    def _on_left_release(self, event):
        # A double click arrives as press, release, double-click, release: the second release
        # has no press of its own, so it cannot click (and re-toggle a checkbox) again.
        press, self._press_at = getattr(self, "_press_at", None), None
        if getattr(self, "_panning", False):
            self._panning = False
            return self._stop_pan(event)
        return self._on_click(event) if press is not None else "break"
