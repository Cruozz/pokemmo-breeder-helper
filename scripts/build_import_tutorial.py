# Stitch the 导入ZIP tutorial image: game screenshots (annotated) + app probe screenshots.
# Output: D:\LNS\Desktop\电脑版导入ZIP教程.jpg
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

TEMP = Path(r"C:\Users\LNS\AppData\Local\Temp")
GAME_MENU = TEMP / "devin-pasted-images" / "1795834182399515100-19020-1-pasted.png"
GAME_CHECK = TEMP / "devin-pasted-images" / "1795834250379878600-19020-2-pasted.png"
APP_INVENTORY = TEMP / "qt-probe" / "tut_inventory.png"
APP_DIALOG = TEMP / "qt-probe" / "tut_dialog.png"
OUT = Path(r"D:\LNS\Desktop\电脑版导入ZIP教程.jpg")

RED = (216, 48, 48)
INK = (48, 48, 56)
MUTED = (104, 104, 120)
BG = (248, 248, 248)
PANEL = (236, 246, 240)
BORDER = (200, 200, 208)
TITLE_BG = (200, 60, 40)
YELLOW = (248, 192, 48)
TIP_BG = (255, 244, 200)

W, MARGIN = 1240, 40
CONTENT_W = W - 2 * MARGIN

F_TITLE = ImageFont.truetype("msyhbd.ttc", 44)
F_SUB = ImageFont.truetype("msyh.ttc", 22)
F_STEP = ImageFont.truetype("msyhbd.ttc", 30)
F_NOTE = ImageFont.truetype("msyh.ttc", 21)
F_MONO = ImageFont.truetype("consola.ttf", 23)
F_NUM = ImageFont.truetype("msyhbd.ttc", 26)


def text_w(draw, text, font):
    return draw.textbbox((0, 0), text, font=font)[2]


def draw_badge(draw, x, y, number):
    draw.ellipse((x, y, x + 46, y + 46), fill=RED)
    label = str(number)
    box = draw.textbbox((0, 0), label, font=F_NUM)
    draw.text((x + 23 - (box[2] - box[0]) / 2 - box[0], y + 23 - (box[3] - box[1]) / 2 - box[1]),
              label, font=F_NUM, fill="white")


def red_rect(draw, box, width=5):
    for i in range(width):
        draw.rectangle((box[0] - i, box[1] - i, box[2] + i, box[3] + i), outline=RED)


def prep_game_menu():
    img = Image.open(GAME_MENU).convert("RGB")
    crop = (200, 240, 830, 800)
    img = img.crop(crop)
    mark = (300 - crop[0] - 4, 361 - crop[1] - 4, 793 - crop[0] + 4, 392 - crop[1] + 4)
    draw = ImageDraw.Draw(img)
    red_rect(draw, mark, 5)
    return img.resize((590, 525), Image.LANCZOS)


def prep_game_check():
    img = Image.open(GAME_CHECK).convert("RGB")
    draw = ImageDraw.Draw(img)
    draw.line([(191, 228), (196, 234), (205, 221)], fill=(30, 90, 40), width=4, joint="curve")
    red_rect(draw, (182, 212, 330, 246), 4)
    red_rect(draw, (68, 255, 300, 304), 4)
    return img.resize((440, 491), Image.LANCZOS)


def paste_centered(canvas, img, y):
    canvas.paste(img, ((W - img.width) // 2, y))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((canvas.width // 2 - img.width // 2 - 2, y - 2,
                    canvas.width // 2 + img.width // 2 + 1, y + img.height + 1), outline=BORDER, width=2)
    return y + img.height


def main():
    game_menu = prep_game_menu()
    game_check = prep_game_check()
    app_inv = Image.open(APP_INVENTORY).convert("RGB").crop((0, 0, 1100, 645))
    app_dlg = Image.open(APP_DIALOG).convert("RGB")

    y = 0
    # measure total height
    heights = [110]  # header
    heights.append(60 + 30 + 26 + game_menu.height + 46)
    heights.append(60 + 30 + 26 + game_check.height + 46)
    heights.append(60 + 30 + 26 + 250 + 46)
    heights.append(60 + 56 + 26 + app_inv.height + 46)
    heights.append(60 + 56 + 26 + app_dlg.height + 46)
    heights.append(190 + 40)  # tips + bottom margin
    total = sum(heights)

    canvas = Image.new("RGB", (W, total), BG)
    draw = ImageDraw.Draw(canvas)

    # header
    draw.rectangle((0, 0, W, 96), fill=TITLE_BG)
    draw.rectangle((0, 96, W, 102), fill=(144, 40, 24))
    title = "电脑版快速导入素材 · 导入ZIP"
    draw.text(((W - text_w(draw, title, F_TITLE)) // 2, 16), title, font=F_TITLE, fill=YELLOW)
    sub = "游戏自带导出，一次同步整个仓库 —— 不用再一只只扫"
    draw.text(((W - text_w(draw, sub, F_SUB)) // 2, 66), sub, font=F_SUB, fill=(255, 235, 235))
    y = 130

    def step(num, title, notes):
        nonlocal y
        draw_badge(draw, MARGIN, y, num)
        draw.text((MARGIN + 62, y + 6), title, font=F_STEP, fill=INK)
        y += 60
        for line in notes:
            draw.text((MARGIN + 62, y), line, font=F_NOTE, fill=MUTED)
            y += 30
        y += 14

    step(1, "游戏里导出：设置 → 工具，点“转存可编辑资源”右边的“运行工具”", [])
    y = paste_centered(canvas, game_menu, y) + 46

    step(2, "只勾“已拥有的宝可梦”，然后点“是”（其它都不用勾）", [])
    y = paste_centered(canvas, game_check, y) + 46

    step(3, "找到导出的 dump.zip", ["在桌面 PokeMMO 图标上右键 →“打开文件所在的位置”，然后依次进入："])
    panel_x, panel_w, panel_h = MARGIN + 62, 720, 250
    draw.rectangle((panel_x, y, panel_x + panel_w, y + panel_h), fill=PANEL, outline=BORDER, width=2)
    ty = y + 26
    draw.text((panel_x + 30, ty), "PokeMMO 安装目录", font=F_NOTE, fill=INK)
    ty += 38
    lines = ["   └─ dump", "       └─ resources", "           └─ dump.zip"]
    for line in lines:
        draw.text((panel_x + 30, ty), line, font=F_MONO, fill=INK)
        ty += 40
    draw.text((panel_x + 30 + text_w(draw, lines[-1], F_MONO) + 12, ty - 40), "← 选这个文件", font=F_STEP, fill=RED)
    draw.text((panel_x + 30, ty + 10), "每次导出都会覆盖这个文件，记得导完一个角色马上导入。", font=F_NOTE, fill=MUTED)
    y += panel_h + 46

    step(4, "打开助手 → 素材库存，点“导入ZIP”，选中刚才的 dump.zip",
         ["程序会记住这个文件的位置，下次点开默认就是它，直接确认即可。"])
    y = paste_centered(canvas, app_inv, y) + 46

    step(5, "核对账号和“仓库页对照”，没问题就点“导入”",
         ["游戏里调换过仓库顺序的，把每一仓改成游戏里实际的页码；页码重复不能导入。",
          "默认不删除任何记录；要清掉冲突或游戏里已经没有的，自己勾选下面两项。"])
    y = paste_centered(canvas, app_dlg, y) + 46

    # tips
    tips = ["每个角色要分别登录导出、分别导入（导出文件里没有角色名）。",
            "导入前自动备份整个库存，误删的记录可以在库存页“撤销删除”找回。",
            "队伍和对战盒里的精灵没有仓位，不会导入。",
            "手机版游戏没有导出功能，这个办法只有电脑能用。"]
    draw.rectangle((MARGIN, y, W - MARGIN, y + 170), fill=TIP_BG, outline=(216, 184, 96), width=2)
    draw.text((MARGIN + 24, y + 14), "注意", font=F_STEP, fill=(136, 80, 0))
    ty = y + 56
    for line in tips:
        draw.text((MARGIN + 24, ty), "· " + line, font=F_NOTE, fill=INK)
        ty += 28

    canvas.save(OUT, quality=92)
    print("saved", OUT, canvas.size)


if __name__ == "__main__":
    main()
