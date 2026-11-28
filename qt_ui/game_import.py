"""Qt preview/confirm window for importing PokeMMO's "已拥有的宝可梦" export into the inventory."""
from __future__ import annotations

from pathlib import Path

from collections import Counter

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSpinBox

from game_dump import ImportPlan, box_summary, infer_box_pages, load_game_dump, plan_import, remap_boxes, suggest_account
from storage import load_game_dump_path, save_accounts, save_active_plan, save_game_dump_path, save_imported_inventory

from .compat import BooleanVar, StringVar, filedialog, messagebox
from .theme import PIXEL_UI_COLORS
from .tk_widgets import Button, Checkbutton, Combobox, Label, Treeview
from .widgets import window_frame

GENDER_NAMES = {"F": "母", "M": "公", "N": "无性别"}


def _remembered_start() -> str:
    """The dump.zip used last time (preselected in the file dialog), or its folder if the file is gone."""
    text = load_game_dump_path()
    if not text:
        return ""
    remembered = Path(text)
    return str(remembered) if remembered.is_file() else str(remembered.parent) if remembered.parent.is_dir() else ""


def open_game_import(app) -> None:
    path = filedialog.askopenfilename(
        title="选择 PokeMMO 导出的 dump.zip（游戏目录\\dump\\resources）",
        filetypes=[("PokeMMO 导出 ZIP", ("*.zip", "*.json")), ("所有文件", "*.*")],
        initialdir=_remembered_start(),
    )
    if not path:
        return
    try:
        dump = load_game_dump(path, species_db=app.species_db, reference_db=app.reference_db)
    except ValueError as exc:
        messagebox.showerror("导入失败", str(exc))
        return
    save_game_dump_path(str(Path(path)))
    if not dump.stored:
        messagebox.showwarning("没有仓库精灵", "导出文件里没有仓库中的精灵。队伍和对战盒没有仓位，不会导入。")
        return

    suggested, score = suggest_account(app.inventory, dump)
    accounts = list(dict.fromkeys([*app.accounts, *(item.account for item in app.inventory)]))
    account_var = StringVar(value=suggested or app.account_var.get().strip() or (accounts[0] if accounts else ""))
    replace_var, remove_var = BooleanVar(value=False), BooleanVar(value=False)
    window = app._new_child_window()
    window.title("导入ZIP")
    window.resize(1080, 780)
    window.minsize(820, 560)
    window.grab_set()

    notes = [f"仓库精灵 {len(dump.stored)} 只"]
    if dump.loose:
        notes.append(f"队伍/对战盒 {len(dump.loose)} 只没有仓位，不导入")
    if dump.skipped:
        notes.append(f"{len(dump.skipped)} 只无法读取：" + "；".join(dump.skipped[:3]) + ("…" if len(dump.skipped) > 3 else ""))
    hint = (f"这份导出最像账号“{suggested}”（库存里有其中 {score} 只）。" if suggested
            else "库存里没有这份导出的精灵，请选择或输入导出时登录的角色。")
    account_box = Combobox(account_var, accounts, editable=True)
    account_row = QHBoxLayout()
    account_row.addWidget(Label("导入到账号", style="Field.TLabel"))
    account_row.addWidget(account_box, 1)
    summary_var = StringVar()
    replace_check = Checkbutton("", replace_var)
    remove_check = Checkbutton("", remove_var)
    window.body.addWidget(window_frame(
        "ZIP 内容",
        Label("、".join(notes), style="Section.TLabel", wrap=True),
        Label(f"文件：{path}", style="Muted.TLabel", wrap=True),
        account_row,
        Label(hint + "导出不含角色名，每个角色需分别登录导出、分别导入。", style="Muted.TLabel", wrap=True),
        Label(textvariable=summary_var, style="InfoBanner.TLabel", wrap=True),
        replace_check,
        remove_check,
    ))

    # Reordering box tabs in the game keeps each box's original number in the export.
    boxes = box_summary(dump)
    box_grid = QGridLayout()
    box_grid.setHorizontalSpacing(8)
    box_grid.setVerticalSpacing(4)
    box_grid.setColumnStretch(0, 1)
    box_grid.setColumnStretch(3, 1)
    spins: dict[int, QSpinBox] = {}
    box_states: dict[int, Label] = {}
    half = (len(boxes) + 1) // 2
    for index, (box, count, first) in enumerate(boxes):
        row, column = index % half, (index // half) * 3
        cell = first.position_label.split("-", 1)[-1].replace(",", "行") + "列"
        spin = QSpinBox()
        spin.setRange(1, 99)
        spin.setFixedWidth(118)
        spin.setPrefix("游戏第 ")
        spin.setSuffix(" 页")
        spin.valueChanged.connect(lambda _value: refresh())
        spins[box], box_states[box] = spin, Label("", style="Muted.TLabel")
        sex = f"（{GENDER_NAMES[first.gender]}）" if first.gender in ("M", "F") else ""
        box_grid.addWidget(Label(f"导出第 {box} 仓 · {count} 只 · 首只 {first.species}{sex} {cell}", style="Field.TLabel"), row, column)
        box_grid.addWidget(spin, row, column + 1)
        box_grid.addWidget(box_states[box], row, column + 2)
    box_note_var = StringVar()
    window.body.addWidget(window_frame(
        "仓库页对照",
        Label("游戏里拖动调换过仓库顺序时，导出仍按仓库原来的编号。请对照游戏里每页第一只精灵，填写它实际在第几页。", style="Muted.TLabel", wrap=True),
        box_grid,
        Label(textvariable=box_note_var, style="Muted.TLabel", wrap=True),
    ))

    columns = ("kind", "position", "species", "gender", "nature", "ivs", "detail")
    tree = Treeview(columns)
    for column, heading, width in zip(columns, ("类型", "位置（页-行,列）", "精灵", "性别", "性格", "个体值", "说明"),
                                      (96, 116, 110, 56, 64, 130, 420)):
        tree.heading(column, text=heading)
        tree.column(column, width=width, anchor="w" if column == "detail" else None)
    tree.tag_configure("update", background=PIXEL_UI_COLORS["accent_soft"], foreground=PIXEL_UI_COLORS["ink_blue"])
    tree.tag_configure("add", background=PIXEL_UI_COLORS["success_soft"], foreground=PIXEL_UI_COLORS["success_text"])
    tree.tag_configure("conflict", background=PIXEL_UI_COLORS["warning_soft"], foreground=PIXEL_UI_COLORS["warning_text"])
    tree.tag_configure("missing", background=PIXEL_UI_COLORS["danger_soft"], foreground=PIXEL_UI_COLORS["danger_text"])
    window.body.addWidget(window_frame("将要变化的记录（资料一致的不列出）", tree), 1)
    state: dict = {"inferred": {}, "defaults": {}}

    def row(kind: str, tag: str, monster, detail: str, index: int) -> None:
        tree.insert("", "end", iid=f"{tag}-{index}", tags=(tag,), values=(
            kind, monster.position_label or "—", monster.species, GENDER_NAMES.get(monster.gender, monster.gender or "—"),
            monster.nature or "—", monster.iv_string, detail))

    def load_box_pages(*_args) -> None:
        inferred = state["inferred"] = infer_box_pages(app.inventory, dump, account_var.get().strip() or "主账号")
        used, pages = set(inferred.values()), dict(inferred)
        for box in spins:
            if box not in pages:
                page = box
                while page in used:
                    page += 1
                pages[box] = page
                used.add(page)
        state["defaults"] = pages
        for box, spin in spins.items():
            spin.blockSignals(True)
            spin.setValue(pages[box])
            spin.blockSignals(False)
        box_note_var.set(f"已按库存里的同一只精灵对上 {len(inferred)}/{len(spins)} 仓；其余默认与导出同号，请在游戏里核对。"
                         if len(inferred) < len(spins) else "全部仓库页已按库存里的同一只精灵对上。")
        refresh()

    def refresh(*_args) -> None:
        pages = {box: spin.value() for box, spin in spins.items()}
        repeated = {page for page, count in Counter(pages.values()).items() if count > 1}
        for box, label in box_states.items():
            text, style = (("页码重复", "Danger.TLabel") if pages[box] in repeated
                           else ("已对上", "Success.TLabel") if state["inferred"].get(box) == pages[box]
                           else ("已修改", "Field.TLabel") if state["defaults"].get(box) != pages[box] else ("请核对", "Warning.TLabel"))
            label.configure(text=text, style=style)
        import_button.setEnabled(not repeated)
        plan = state["plan"] = plan_import(app.inventory, remap_boxes(dump, pages), account_var.get())
        summary_var.set(f"资料一致 {len(plan.unchanged)} · 更新 {len(plan.updated)} · 新增 {len(plan.added)} · "
                        f"仓位冲突 {len(plan.conflicts)} · 游戏中已不在 {len(plan.missing)}")
        replace_check.configure(text=f"用游戏资料替换仓位冲突的旧记录（{len(plan.conflicts)} 只；不勾选则跳过这些仓位）")
        remove_check.configure(text=f"删除“{plan.account}”中游戏仓库已经没有的记录（{len(plan.missing)} 只；可能已放生、配种消耗或转给其他角色）")
        replace_check.configure(state="normal" if plan.conflicts else "disabled")
        remove_check.configure(state="normal" if plan.missing else "disabled")
        tree.delete(*tree.get_children())
        for index, item in enumerate(plan.updated):
            row("更新", "update", item.merged, "、".join(item.changes), index)
        for index, monster in enumerate(plan.added):
            row("新增", "add", monster, "", index)
        for index, (existing, incoming) in enumerate(plan.conflicts):
            row("仓位冲突", "conflict", incoming, f"库存原记录：{existing.species} {existing.iv_string}", index)
        for index, monster in enumerate(plan.missing):
            row("游戏中已不在", "missing", monster, "仅在勾选删除时移除", index)

    def confirm() -> None:
        plan = state["plan"]
        if not account_var.get().strip():
            messagebox.showwarning("账号为空", "请选择或输入导出时登录的角色。")
            return
        replace, remove = bool(replace_var.get()) and bool(plan.conflicts), bool(remove_var.get()) and bool(plan.missing)
        inventory, deleted = plan.apply(app.inventory, replace_conflicts=replace, remove_missing=remove)
        deleted_ids = {item.id for item in deleted}
        affected_plan = bool(app.active_plan and any(
            not step.completed and deleted_ids.intersection((step.parent_a_id, step.parent_b_id)) for step in app.active_plan.steps))
        if deleted and not messagebox.askyesno(
            "确认删除旧记录",
            f"导入时将删除 {len(deleted)} 条旧库存记录，可使用“撤销删除”恢复。"
            + ("\n\n其中包含当前执行方案使用的素材；导入后该方案会被取消，需要重新规划。" if affected_plan else "")
            + "\n\n此操作不会影响游戏内数据。",
        ):
            return
        try:
            backup = save_imported_inventory(inventory, deleted)
        except Exception as exc:
            messagebox.showerror("导入失败", str(exc))
            return
        app.inventory = inventory
        if plan.account not in app.accounts:
            app.accounts.append(plan.account)
            save_accounts(app.accounts)
        if app.editing_monster_id in deleted_ids:
            app.editing_monster_id = None
        if affected_plan:
            app.active_plan = None
            save_active_plan(None)
        app.refresh_inventory_tree()
        app.refresh_plan_status()
        replaced = len(plan.conflicts) if replace else 0
        app.status_var.set(
            f"已导入 ZIP 到“{plan.account}”：更新 {len(plan.updated)} 只、新增 {len(plan.added) + replaced} 只"
            + (f"（替换 {replaced} 只）" if replaced else "") + (f"、删除 {len(plan.missing)} 只" if remove else "")
            + f"；导入前库存已备份到 {backup.name}。")
        window.destroy()

    account_var.trace_add("write", load_box_pages)
    buttons = QHBoxLayout()
    buttons.addWidget(Label("导入的资料直接来自游戏，标为已审核；本机的规划进度、备注和时装母系保留。", style="Muted.TLabel", wrap=True), 1)
    import_button = Button("导入", confirm, "Primary.TButton")
    buttons.addWidget(import_button)
    buttons.addWidget(Button("取消", window.destroy))
    window.body.addLayout(buttons)
    load_box_pages()
