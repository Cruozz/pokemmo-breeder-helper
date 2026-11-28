# Stitch the 导入ZIP tutorial image in the app's GBA pixel style.
# Inputs: two game screenshots + probe output of scripts/qt_dev/tutorial_import_steps.py
# (tut_inventory.png, tut_dialog.png, tut_geometry.json). Output: D:\LNS\Desktop\电脑版导入ZIP教程.jpg
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
TEMP = Path(r"C:\Users\LNS\AppData\Local\Temp")
GAME_MENU = TEMP / "devin-pasted-images" / "1795834182399515100-19020-1-pasted.png"
GAME_CHECK = TEMP / "devin-pasted-images" / "1795834250379878600-19020-2-pasted.png"
PROBE = TEMP / "qt-probe"
OUT = Path(r"D:\LNS\Desktop\电脑版导入ZIP教程.jpg")

TEAL, TEAL2, SHADOW = (124, 204, 180), (134, 211, 189), (79, 154, 133)
DARK, WHITE, INK, MUTED = (40, 48, 64), (248, 248, 248), (48, 48, 56), (88, 88, 104)
RED, RED_EDGE, RED_HI = (200, 60, 40), (144, 40, 24), (216, 84, 64)
YELLOW, YELLOW_HI, YELLOW_LO = (248, 192, 48), (255, 224, 136), (200, 144, 16)
BLUE, BLUE_RING, CREAM = (64, 120, 200), (136, 168, 224), (255, 244, 200)
CALLOUT = (232, 40, 32)

W, M = 1320, 40
PIX = str(ROOT / "assets" / "fonts" / "fusion-pixel-12px-proportional-zh_hans.ttf")
F24, F36, F48, F72 = (ImageFont.truetype(PIX, size) for size in (24, 36, 48, 72))
LINE = 34

PALETTE = {"k": DARK, "w": WHITE, "r": (224, 56, 40), "y": (248, 200, 72), "Y": (224, 160, 40), "g": (88, 176, 88),
           "b": BLUE, "s": (248, 208, 168), "l": (168, 208, 248), "p": (152, 104, 200), "o": YELLOW_LO}
ICONS = {
    "egg": ["...kkkk...", "..kwwwwk..", ".kwwgwwwk.", ".kwwwwwwk.", "kwgwwwwgwk", "kwwwwwwwwk",
            "kwwwggwwwk", "kwwwggwwwk", "kwwwwwwwwk", ".kwwwwwwk.", "..kkkkkk.."],
    "folder": [".kkkkk......", "kyyyyyk.....", "kyyyyyykkkkk", "kyyyyyyyyyyk", "kYYYYYYYYYYk", "kYYYYYYYYYYk",
               "kYYYYYYYYYYk", "kYYYYYYYYYYk", "kYYYYYYYYYYk", "kkkkkkkkkkkk"],
    "zip": [".kkkkkkk...", ".kpkppppk..", ".kpppkpppk.", ".kpkppppppk", ".kppkpppppk", ".kpkppppppk",
            ".kpkkkpppk.", ".kpkwkpppk.", ".kpkkkpppk.", ".kpppppppk.", ".kkkkkkkkk."],
    "people": ["..kk....kk..", ".kssk..kssk.", ".kssk..kssk.", "..kk....kk..", ".kbbk..krrk.", "kbbbbkkrrrrk",
               "kbbbbkkrrrrk", "kbbbbkkrrrrk", "kkkkkkkkkkkk"],
    "shield": [".kkkkkkkkkk.", ".kbbbbbbbbk.", ".kbbbbbbwwk.", ".kbbbbbwwbk.", ".kbwwbwwbbk.", ".kbbwwwbbbk.",
               ".kbbbwbbbbk.", "..kbbbbbbk..", "...kbbbbk...", "....kbbk....", ".....kk....."],
    "ball": ["....kkkk....", "..kkrrrrkk..", ".krwrrrrrrk.", ".kwrrrrrrrk.", "krrrrkkrrrrk", "kkkkkwwkkkkk",
             "kkkkkwwkkkkk", "kwwwwkkwwwwk", ".kwwwwwwwwk.", ".kwwwwwwwwk.", "..kkwwwwkk..", "....kkkk...."],
    "phone": ["..kkkkkkkk..", "..kllllllk..", "..klrllrlk..", "..kllrrllk..", "..kllrrllk..", "..klrllrlk..",
              "..kllllllk..", "..kllllllk..", "..kkkkkkkk..", "..kkkwwkkk..", "..kkkkkkkk.."],
    "down": ["kkkkkkkkkkk", "kyyyyyyyyyk", ".kyyyyyyyk.", "..kyyyyyk..", "...kyyyk...", "....kyk....", ".....k....."],
    "right": ["kk.....", "kyk....", "kyyk...", "kyyyk..", "kyyyyk.", "kyyyyyk", "kyyyyk.", "kyyyk..", "kyyk...",
              "kyk....", "kk....."],
    "star": ["...y...", "...y...", "..yyy..", "yyywyyy", "..yyy..", "...y...", "...y..."],
}


def sprite(name, scale):
    rows = ICONS[name]
    img = Image.new("RGBA", (len(rows[0]), len(rows)), (0, 0, 0, 0))
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch != ".":
                img.putpixel((x, y), PALETTE[ch] + (255,))
    return img.resize((img.width * scale, img.height * scale), Image.NEAREST)


ATLAS = Image.open(ROOT / "assets" / "pokemon_atlas.png").convert("RGBA")


def pokemon(species_id, scale):
    column, row = (species_id - 1) % 16, (species_id - 1) // 16
    cell = ATLAS.crop((column * 96, row * 96, column * 96 + 96, row * 96 + 96))
    cell = cell.crop(cell.getbbox())
    return cell.resize((cell.width * scale, cell.height * scale), Image.NEAREST)


def new_draw(img):
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"
    return draw


def text_w(text, font):
    return int(font.getlength(text))


def wrap(text, font, width):
    lines, line = [], ""
    for ch in text:
        if line and text_w(line + ch, font) > width and ch not in "，。、；：」）！？":
            lines.append(line)
            line = ""
        line += ch
    return lines + [line] if line else lines


def stepped(draw, box, fill, cut=6):
    x0, y0, x1, y1 = box
    draw.rectangle((x0 + cut, y0, x1 - cut, y1), fill=fill)
    draw.rectangle((x0, y0 + cut, x1, y1 - cut), fill=fill)


def window(draw, box, ring, shadow=True):
    x0, y0, x1, y1 = box
    if shadow:
        stepped(draw, (x0 + 8, y0 + 8, x1 + 8, y1 + 8), SHADOW, 8)
    stepped(draw, box, DARK, 8)
    stepped(draw, (x0 + 6, y0 + 6, x1 - 6, y1 - 6), WHITE, 6)
    draw.rectangle((x0 + 12, y0 + 12, x1 - 12, y1 - 12), outline=ring, width=4)


def badge(draw, x, y, label, size=56, font=F36):
    draw.rectangle((x, y, x + size, y + size), fill=DARK)
    draw.rectangle((x + 4, y + 4, x + size - 4, y + size - 4), fill=YELLOW)
    draw.rectangle((x + 4, y + 4, x + size - 4, y + 8), fill=YELLOW_HI)
    draw.rectangle((x + 4, y + 4, x + 8, y + size - 4), fill=YELLOW_HI)
    draw.rectangle((x + 4, y + size - 8, x + size - 4, y + size - 4), fill=YELLOW_LO)
    draw.rectangle((x + size - 8, y + 4, x + size - 4, y + size - 4), fill=YELLOW_LO)
    box = draw.textbbox((0, 0), label, font=font)
    draw.text((x + (size - box[2] - box[0]) // 2, y + (size - box[3] - box[1]) // 2), label, font=font, fill=DARK)


def tag(draw, x, y, label, size=40):
    draw.rectangle((x, y, x + size, y + size), fill=DARK)
    draw.rectangle((x + 3, y + 3, x + size - 3, y + size - 3), fill=CALLOUT)
    box = draw.textbbox((0, 0), label, font=F24)
    draw.text((x + (size - box[2] - box[0]) // 2, y + (size - box[3] - box[1]) // 2), label, font=F24, fill="white")


def callout(img, box, label=None, where="tl"):
    draw = new_draw(img)
    x0, y0, x1, y1 = box
    draw.rectangle((x0 - 8, y0 - 8, x1 + 8, y1 + 8), outline="white", width=2)
    draw.rectangle((x0 - 6, y0 - 6, x1 + 6, y1 + 6), outline=CALLOUT, width=5)
    if label:
        middle_x, middle_y = (x0 + x1) // 2 - 20, (y0 + y1) // 2 - 20
        tx, ty = {"tl": (x0 - 26, y0 - 26), "tr": (x1 - 14, y0 - 26), "l": (x0 - 54, middle_y),
                  "r": (x1 + 14, middle_y), "b": (middle_x, y1 + 14)}[where]
        tag(draw, max(0, min(tx, img.width - 40)), max(0, min(ty, img.height - 40)), label)


def spotlight(img, boxes, pad=8):
    shaded = Image.alpha_composite(img.convert("RGBA"), Image.new("RGBA", img.size, (20, 24, 32, 120))).convert("RGB")
    for x0, y0, x1, y1 in boxes:
        region = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        shaded.paste(img.crop(region), region[:2])
    return shaded


def bubble(img, x, y, text, tail="left"):
    draw = new_draw(img)
    w, h = text_w(text, F24) + 32, 48
    draw.rectangle((x, y, x + w, y + h), fill=DARK)
    draw.rectangle((x + 4, y + 4, x + w - 4, y + h - 4), fill=CREAM)
    draw.text((x + 16, y + 10), text, font=F24, fill=INK)
    if tail == "left":
        for i in range(4):
            draw.rectangle((x - 4 - i * 4, y + 16 + i * 2, x, y + h - 16 - i * 2), fill=DARK)
    else:
        for i in range(4):
            draw.rectangle((x + 20 + i * 2, y + h, x + w // 4 - i * 2, y + h + 4 + i * 4), fill=DARK)


def framed(img):
    out = Image.new("RGB", (img.width + 8, img.height + 8), DARK)
    out.paste(img, (4, 4))
    return out


def scaled(img, factor):
    return img.resize((round(img.width * factor), round(img.height * factor)), Image.LANCZOS)


def scale_box(box, factor, offset=(0, 0)):
    return tuple(round((v - offset[i % 2]) * factor) for i, v in enumerate(box))


class Card:
    """A framed step window: badge + title, wrapped notes, then a body image (or custom drawer)."""

    BORDER, PAD = 16, 22

    def __init__(self, width, number, title, notes, body=None, body_h=0, ring=RED):
        self.width, self.number, self.title, self.ring = width, number, title, ring
        self.inner = width - 2 * (self.BORDER + self.PAD)
        self.title_lines = wrap(title, F36, self.inner - 72)
        self.notes = [line for note in notes for line in wrap(note, F24, self.inner)]
        self.body, self.body_h = body, body.height if body else body_h
        self.head_h = max(56, len(self.title_lines) * 44)
        self.height = (2 * (self.BORDER + self.PAD) + self.head_h + (14 + len(self.notes) * LINE if self.notes else 0)
                       + (18 + self.body_h if self.body_h else 0))

    def draw(self, canvas, x, y, height=None):
        height = height or self.height
        draw = new_draw(canvas)
        window(draw, (x, y, x + self.width, y + height), self.ring)
        ix, iy = x + self.BORDER + self.PAD, y + self.BORDER + self.PAD
        badge(draw, ix, iy, str(self.number))
        ty = iy + (self.head_h - len(self.title_lines) * 44) // 2 + 4
        for line in self.title_lines:
            draw.text((ix + 72, ty), line, font=F36, fill=INK)
            ty += 44
        cy = iy + self.head_h + 14
        for line in self.notes:
            draw.text((ix, cy), line, font=F24, fill=MUTED)
            cy += LINE
        cy += 18 if self.notes else 0
        if self.body:
            canvas.paste(self.body, (x + (self.width - self.body.width) // 2, cy))
        return ix, cy


def checker(img):
    draw = ImageDraw.Draw(img)
    for y in range(0, img.height, 40):
        for x in range((y // 40) % 2 * 40, img.width, 80):
            draw.rectangle((x, y, x + 39, y + 39), fill=TEAL2)


def ribbon(canvas, y, text, color, edge):
    draw = new_draw(canvas)
    w = text_w(text, F36) + 120
    draw.rectangle((M + 8, y + 8, M + w + 8, y + 64), fill=SHADOW)
    draw.rectangle((M, y, M + w, y + 56), fill=DARK)
    draw.rectangle((M + 4, y + 4, M + w - 4, y + 52), fill=color)
    draw.rectangle((M + 4, y + 46, M + w - 4, y + 52), fill=edge)
    for i in range(7):
        draw.rectangle((M + w - 4 - i * 4, y + 4 + i * 4, M + w + 4, y + 52 - i * 4), fill=DARK if i == 6 else TEAL)
    draw.text((M + 24, y + 10), text, font=F36, fill="white")
    return y + 56


def paste_sprite(canvas, img, x, y):
    canvas.paste(img, (x, y), img)


def main():
    geometry = json.loads((PROBE / "tut_geometry.json").read_text(encoding="utf-8"))
    half = (W - 2 * M - 56) // 2
    inner_half = half - 2 * (Card.BORDER + Card.PAD)
    inner_full = W - 2 * M - 2 * (Card.BORDER + Card.PAD)

    crop = (200, 240, 830, 800)
    menu = Image.open(GAME_MENU).convert("RGB").crop(crop)
    f1 = (inner_half - 8) / menu.width
    menu = scaled(menu, f1)
    callout(menu, scale_box((232, 660, 290, 688), f1, crop[:2]), "①", "r")
    callout(menu, scale_box((310, 362, 750, 391), f1, crop[:2]), "②", "tr")
    menu = framed(menu)

    check = Image.open(GAME_CHECK).convert("RGB")
    f2 = (menu.height - 8) / check.height
    check = scaled(check, f2)
    tick = new_draw(check)
    cx, cy = round(198 * f2), round(224 * f2)
    tick.line([(cx - 8, cy), (cx - 2, cy + 7), (cx + 10, cy - 9)], fill=(72, 200, 88), width=5)
    callout(check, scale_box((183, 209, 318, 240), f2), "①", "r")
    callout(check, scale_box((72, 263, 320, 318), f2), "②", "l")
    check = framed(check)

    inventory = Image.open(PROBE / "tut_inventory.png").convert("RGB")
    nav_tab = (240, 9, 308, 35)
    button = tuple(geometry["inventory_button"])
    inventory = spotlight(inventory, [nav_tab, button]).crop((0, 0, inventory.width, 420))
    callout(inventory, nav_tab, "①", "b")
    callout(inventory, button, "②", "b")
    bubble(inventory, button[2] + 26, button[1] - 8, "点这里，选中 dump.zip")
    inventory = framed(inventory)

    dialog = Image.open(PROBE / "tut_dialog.png").convert("RGB")
    callout(dialog, tuple(geometry["dialog_account"]), "①", "tr")
    pages = geometry["dialog_pages_frame"]
    callout(dialog, (pages[0] + 6, pages[1] + 4, pages[2] - 6, pages[3] - 4), "②", "tr")
    callout(dialog, tuple(geometry["dialog_checks"]), "③", "tr")
    callout(dialog, tuple(geometry["dialog_import"]), "④")
    dialog = framed(dialog)

    legend = [
        ("①", "导入到账号", "自动推荐库存里最像的角色；第一次导入请选或输入导出时登录的角色。"),
        ("②", "仓库页对照", "游戏里拖动调换过仓库顺序的，改成游戏里实际的页码；页码重复不能导入。"),
        ("③", "两个勾选项", "默认不删除任何记录；想清掉仓位冲突或游戏里已经没有的精灵时再勾。"),
        ("④", "点「导入」", "资料标为已审核；本机的备注、规划进度和时装母系都会保留。"),
    ]
    legend_w = (inner_full - 24) // 2
    legend_rows = [wrap(text, F24, legend_w - 56) for _, _, text in legend]
    legend_h = max(len(rows) for rows in legend_rows) * LINE + LINE + 36
    step5_body_h = dialog.height + 24 + 2 * legend_h + 16

    path_parts = [("folder", "PokeMMO 安装目录"), ("folder", "dump"), ("folder", "resources"), ("zip", "dump.zip")]
    tips = [
        ("people", "每个角色分开导", "导出文件里没有角色名：登录哪个角色就导出哪个，导完马上导入，再换下一个。"),
        ("shield", "自动备份", "导入前会备份整个库存；误删的记录可以在库存页「撤销删除」找回。"),
        ("ball", "队伍和对战盒不导入", "它们没有仓位，只导入电脑仓库里的精灵。"),
        ("phone", "手机版暂不支持", "手机游戏没有导出功能，这个办法只能在电脑客户端上用。"),
    ]
    tip_w = (W - 2 * M - 2 * 28 - 24) // 2
    tip_rows = [wrap(text, F24, tip_w - 96) for _, _, text in tips]
    tip_h = max(len(rows) for rows in tip_rows) * LINE + LINE + 36

    cards12 = [
        Card(half, 1, "设置 → 工具", ["① 左边菜单点「工具」", "② 「转存可编辑资源」右边点「运行工具」"], menu),
        Card(half, 2, "只勾「已拥有的宝可梦」", ["① 勾上「已拥有的宝可梦」，其它都不用勾", "② 点「是」，等它导出完成"], check),
    ]
    card3 = Card(W - 2 * M, 3, "找到导出的 dump.zip",
                 ["打开 PokeMMO 的安装文件夹，依次进入 dump → resources："], body_h=184)
    card4 = Card(W - 2 * M, 4, "孵蛋助手 → 素材库存 →「导入ZIP」",
                 ["① 顶部点「素材库存」　② 点「导入ZIP」，选中刚才的 dump.zip",
                  "第一次选好后会记住位置，以后点开直接确认就行。"], inventory, ring=BLUE)
    card5 = Card(W - 2 * M, 5, "核对一下，点「导入」", ["预览里只列出会变化的记录，资料一致的不显示。"],
                 body_h=step5_body_h, ring=BLUE)

    header_h, overview_h = 220, 120
    row12_h = max(card.height for card in cards12)
    total = (header_h + 32 + overview_h + 40 + 56 + 28 + row12_h + 76 + card3.height + 48 + 56 + 28 + card4.height
             + 76 + card5.height + 48 + 64 + tip_h * 2 + 24 + 40 + 40 + 96)
    canvas = Image.new("RGB", (W, total), TEAL)
    checker(canvas)
    draw = new_draw(canvas)

    # header
    draw.rectangle((0, 0, W, header_h), fill=RED)
    draw.rectangle((0, 0, W, 8), fill=RED_HI)
    draw.rectangle((0, header_h - 14, W, header_h - 6), fill=RED_EDGE)
    draw.rectangle((0, header_h - 6, W, header_h), fill=DARK)
    icon = Image.open(ROOT / "assets" / "app-icon.png").convert("RGBA").resize((144, 144), Image.NEAREST)
    paste_sprite(canvas, icon, M, 30)
    tx = M + 144 + 28
    title = "电脑版 快速导入素材"
    draw.text((tx + 6, 34 + 6), title, font=F72, fill=RED_EDGE)
    draw.text((tx, 34), title, font=F72, fill=YELLOW)
    draw.text((tx, 128), "用游戏自带的导出，一次同步整个仓库", font=F24, fill=(255, 232, 224))
    draw.text((tx, 160), "不用再一只只扫描　·　Pokemmo孵蛋助手", font=F24, fill=(255, 200, 184))
    ditto, togepi, egg = pokemon(132, 3), pokemon(175, 3), sprite("egg", 7)
    base = header_h - 22
    paste_sprite(canvas, egg, W - M - egg.width - 150, base - egg.height)
    paste_sprite(canvas, ditto, W - M - ditto.width - 4, base - ditto.height)
    paste_sprite(canvas, togepi, W - M - egg.width - 150 - togepi.width - 16, base - togepi.height)
    for sx, sy in ((W - 360, 28), (W - 120, 44), (W - 250, 70)):
        paste_sprite(canvas, sprite("star", 4), sx, sy)
    y = header_h + 32

    # overview strip
    window(draw, (M, y, W - M, y + overview_h), DARK)
    chips = ["运行工具", "勾选宝可梦", "找到ZIP", "导入ZIP", "确认导入"]
    chip_w = [48 + 12 + text_w(label, F24) for label in chips]
    arrow = sprite("right", 3)
    gap = (W - 2 * M - 64 - sum(chip_w) - len(chips[1:]) * arrow.width) // (2 * (len(chips) - 1))
    cx = M + 32
    for index, (label, width) in enumerate(zip(chips, chip_w)):
        badge(draw, cx, y + 36, str(index + 1), size=48, font=F24)
        draw.text((cx + 60, y + 46), label, font=F24, fill=INK)
        cx += width
        if index < len(chips) - 1:
            paste_sprite(canvas, arrow, cx + gap, y + 60 - arrow.height // 2)
            cx += 2 * gap + arrow.width
    y += overview_h + 40

    # part 1
    y = ribbon(canvas, y, "第一部分　在 PokeMMO 游戏里", RED, RED_EDGE) + 28
    cards12[0].draw(canvas, M, y, row12_h)
    cards12[1].draw(canvas, W - M - half, y, row12_h)
    right = sprite("right", 4)
    paste_sprite(canvas, right, M + half + (56 - right.width) // 2 + 4, y + row12_h // 2 - right.height // 2)
    y += row12_h + 20
    down = sprite("down", 5)
    paste_sprite(canvas, down, (W - down.width) // 2, y)
    y += 56

    ix, cy = card3.draw(canvas, M, y)
    draw = new_draw(canvas)
    bar = (ix, cy, ix + inner_full, cy + 88)
    draw.rectangle(bar, fill=DARK)
    draw.rectangle((bar[0] + 4, bar[1] + 4, bar[2] - 4, bar[3] - 4), fill=(236, 246, 240))
    px = ix + 24
    for index, (kind, label) in enumerate(path_parts):
        icon_img = sprite(kind, 4)
        last = index == len(path_parts) - 1
        if last:
            w = icon_img.width + 12 + text_w(label, F24) + 28
            draw.rectangle((px - 12, cy + 12, px + w - 12, cy + 76), fill=CALLOUT)
            draw.rectangle((px - 8, cy + 16, px + w - 16, cy + 72), fill=CREAM)
        paste_sprite(canvas, icon_img, px, cy + 44 - icon_img.height // 2)
        draw.text((px + icon_img.width + 12, cy + 30), label, font=F24, fill=INK)
        px += icon_img.width + 12 + text_w(label, F24) + 24
        if not last:
            chevron = sprite("right", 2)
            paste_sprite(canvas, chevron, px, cy + 44 - chevron.height // 2)
            px += chevron.width + 24
    bubble(canvas, px + 8, cy + 20, "就是它！")
    note_y = cy + 88 + 24
    draw.text((ix, note_y), "找不到安装文件夹？桌面 PokeMMO 图标上右键 →「打开文件所在的位置」。", font=F24, fill=INK)
    draw.text((ix, note_y + LINE), "每次导出都会覆盖 dump.zip，所以导完一个角色要马上导入。", font=F24, fill=CALLOUT)
    y += card3.height + 48

    # part 2
    y = ribbon(canvas, y, "第二部分　在孵蛋助手里", BLUE, (40, 80, 152)) + 28
    card4.draw(canvas, M, y)
    y += card4.height + 20
    paste_sprite(canvas, down, (W - down.width) // 2, y)
    y += 56

    ix, cy = card5.draw(canvas, M, y)
    canvas.paste(dialog, (M + (W - 2 * M - dialog.width) // 2, cy))
    draw = new_draw(canvas)
    ly = cy + dialog.height + 24
    for index, ((label, head, _), rows) in enumerate(zip(legend, legend_rows)):
        lx = ix + (index % 2) * (legend_w + 24)
        top = ly + (index // 2) * (legend_h + 16)
        draw.rectangle((lx, top, lx + legend_w, top + legend_h), fill=(236, 246, 240), outline=BLUE_RING, width=3)
        tag(draw, lx + 12, top + 12, label)
        draw.text((lx + 64, top + 18), head, font=F24, fill=BLUE)
        for row_index, row in enumerate(rows):
            draw.text((lx + 64, top + 18 + LINE + row_index * LINE - 4), row, font=F24, fill=INK)
    y += card5.height + 48

    # tips
    tips_h = 64 + tip_h * 2 + 24 + 40
    window(draw, (M, y, W - M, y + tips_h), YELLOW)
    draw.rectangle((M + 16, y + 16, W - M - 16, y + 64), fill=YELLOW)
    draw.rectangle((M + 16, y + 58, W - M - 16, y + 64), fill=YELLOW_LO)
    paste_sprite(canvas, sprite("star", 4), M + 32, y + 26)
    draw.text((M + 72, y + 22), "小贴士", font=F36, fill=DARK)
    for index, ((kind, head, _), rows) in enumerate(zip(tips, tip_rows)):
        tx = M + 28 + (index % 2) * (tip_w + 24)
        ty = y + 88 + (index // 2) * (tip_h + 16)
        draw.rectangle((tx, ty, tx + tip_w, ty + tip_h), fill=CREAM, outline=(216, 184, 96), width=3)
        icon_img = sprite(kind, 5)
        paste_sprite(canvas, icon_img, tx + 18, ty + 18)
        draw.text((tx + 96, ty + 16), head, font=F24, fill=RED)
        for row_index, row in enumerate(rows):
            draw.text((tx + 96, ty + 16 + LINE + row_index * LINE), row, font=F24, fill=INK)
    y += tips_h + 40

    # footer
    draw.rectangle((0, y, W, total), fill=DARK)
    draw.rectangle((0, y, W, y + 6), fill=RED)
    small = Image.open(ROOT / "assets" / "app-icon.png").convert("RGBA").resize((48, 48), Image.NEAREST)
    paste_sprite(canvas, small, M, y + 26)
    draw.text((M + 64, y + 36), "Pokemmo孵蛋助手 · 电脑版", font=F24, fill=WHITE)
    walkers = [pokemon(132, 2), sprite("egg", 4), pokemon(440, 2)]
    fx = W - M
    for img in reversed(walkers):
        fx -= img.width
        paste_sprite(canvas, img, fx, total - 18 - img.height)
        fx -= 20

    canvas.save(OUT, quality=93, subsampling=0)
    print("saved", OUT, canvas.size)


if __name__ == "__main__":
    main()
