# -*- coding: utf-8 -*-
"""
Beckman AU5800 系列自动校准工具 —— 宣传视频生成脚本 v4
主题：替代人工操作 —— 自研工具一键启动 → 自动读取光度计数据 / 自动打印 PDF / 导入 PDF 一键生成校准报告
特色：开场标题说明 → 自研「吸光度自动读取工具」启动动画 → 复刻真机 AU5800 软件界面（经典 Windows 风格），不使用 Mac 元素
输出：1920x1080, 30fps, 33 秒
"""
import os
import math
import random
import subprocess
import wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import imageio.v2 as imageio
import imageio_ffmpeg

# ---------------- 常量 ----------------
W, H = 1920, 1080
SS = 2
FPS = 30
DUR = 33.0
TOTAL = int(DUR * FPS)      # 900 帧
BASE = r"C:\Users\dxg\Desktop\AutoReadTool"
OUT_VIDEO = os.path.join(BASE, "AU5800_自动校准工具_推广视频.mp4")
TMP_VIDEO = os.path.join(BASE, "_promo_silent.mp4")
TMP_AUDIO = os.path.join(BASE, "_promo_bgm.wav")

FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_LIGHT = r"C:\Windows\Fonts\msyhl.ttc"

# 浅色背景
BG_TOP = (188, 216, 246)
BG_BOT = (246, 249, 253)

# 真机 Windows 配色
WIN_PANEL = (230, 230, 233)
WIN_TITLE_TOP = (150, 185, 220)
WIN_TITLE_BOT = (188, 210, 234)
WIN_BORDER = (130, 140, 155)
TABLE_HEAD = (238, 236, 234)
TABLE_BG = (246, 244, 241)
TABLE_GRID = (170, 172, 176)
BTN_FACE = (233, 233, 226)
BTN_PRESS = (206, 208, 204)
WIN_TEXT = (20, 20, 22)
BLUE_SEL = (49, 106, 197)

INK = (24, 32, 48)
BLUE = (59, 130, 246)
GREEN = (34, 197, 94)
RED = (239, 68, 68)
PURPLE = (124, 92, 250)
GRAY = (128, 140, 158)

# 场景时间轴
# 0 标题说明 / 1 工具启动动画 / 2 读取数据 / 3 打印 / 4 导入 PDF / 5 生成报告 / 6 收尾
SCENES = [(0, 2.6), (2.6, 6.8), (6.8, 14.3), (14.3, 17.8), (17.8, 21.8), (21.8, 28.3), (28.3, 33.0)]
TRANS = 0.35  # 场景间交叉溶解半宽（秒）

# 真机界面窗口
WIN_X, WIN_Y = 370, 60
WIN_W, WIN_H = 1180, 730

# 真机表格数据
WAVELENGTHS = ["340nm", "380nm", "410nm", "450nm", "480nm", "520nm",
               "540nm", "570nm", "600nm", "660nm", "700nm", "750nm", "800nm"]


def _build_rows(base):
    """由 3 次重复测量基线，计算 1/2/3 100%、Mean、Range、SD、CV"""
    reps = [[round(v, 4) for v in base] for _ in range(3)]
    reps[1][0] = round(reps[1][0] + 0.0002, 4)
    reps[2][2] = round(reps[2][2] - 0.0001, 4)
    reps[2][4] = round(reps[2][4] + 0.0001, 4)
    rows = [("0%", ["6.5534"] * 13)]
    for k in range(3):
        rows.append(("%d 100%%" % (k + 1), ["%.4f" % v for v in reps[k]]))
    mean = [sum(reps[k][j] for k in range(3)) / 3.0 for j in range(13)]
    rng = [max(reps[k][j] for k in range(3)) - min(reps[k][j] for k in range(3)) for j in range(13)]
    sd = []
    for j in range(13):
        m = mean[j]
        sd.append(math.sqrt(sum((reps[k][j] - m) ** 2 for k in range(3)) / 2.0))
    cv = [(sd[j] / mean[j] * 100.0) if mean[j] else 0.0 for j in range(13)]
    rows.append(("Mean", ["%.4f" % v for v in mean]))
    rows.append(("Range", ["%.4f" % v for v in rng]))
    rows.append(("SD", ["%.4f" % v for v in sd]))
    rows.append(("CV", ["%.4f" % v for v in cv]))
    return rows


_U1_OUTER = [1.7443, 1.0592, 0.9592, 0.9457, 0.7951, 0.8272, 0.9124,
             1.0025, 1.1154, 0.8410, 0.7608, 0.6647, 0.5605]
_U2_OUTER = [1.5155, 0.8837, 0.8008, 0.7989, 0.6514, 0.6886, 0.7798,
             0.8810, 1.0062, 0.7434, 0.6712, 0.5841, 0.4780]
DATA = {
    (1, "Inner"): _build_rows([round(v * 0.92, 4) for v in _U1_OUTER]),
    (1, "Outer"): _build_rows(_U1_OUTER),
    (2, "Inner"): _build_rows([round(v * 0.92, 4) for v in _U2_OUTER]),
    (2, "Outer"): _build_rows(_U2_OUTER),
}
CHECK_ROWS = DATA[(1, "Outer")]

_fonts = {}


def F(path, size):
    size = max(1, int(size * SS))
    key = (path, size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(path, size)
    return _fonts[key]


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out_cubic(x):
    return 1 - (1 - x) ** 3


def ease_out_quart(x):
    return 1 - (1 - x) ** 4


def ease_out_back(x):
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def ease_in_out_cubic(x):
    x = clamp(x)
    return 4 * x * x * x if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def smoothstep(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def lerp_color(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


# ---------------- 背景 ----------------
def make_glow(radius, color, alpha=80):
    size = int(radius * 2)
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([0, 0, size, size], fill=(*color, alpha))
    return im.filter(ImageFilter.GaussianBlur(radius // 3))


def build_background():
    w, h = W * SS, H * SS
    t = np.linspace(0, 1, h)[:, None, None]
    top = np.array(BG_TOP, dtype=np.float64)
    bot = np.array(BG_BOT, dtype=np.float64)
    arr = np.repeat((top + (bot - top) * t), w, axis=1).astype(np.uint8)
    img = Image.fromarray(arr, "RGB").convert("RGBA")
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for (cx, cy, r, col, al) in [
        (0.18, 0.15, 0.45, (255, 255, 255), 90),
        (0.82, 0.30, 0.40, (255, 255, 255), 80),
        (0.60, 0.95, 0.50, (210, 232, 255), 90),
    ]:
        g = make_glow(int(r * w), col, al)
        ov.alpha_composite(g, (int(cx * w) - g.width // 2, int(cy * h) - g.height // 2))
    img.alpha_composite(ov)
    return img


PARTICLES = []
_rnd = random.Random(20261225)
for _ in range(46):
    PARTICLES.append((
        _rnd.uniform(0, W), _rnd.uniform(0, H),
        _rnd.uniform(8, 20), _rnd.uniform(0, 2 * math.pi),
        _rnd.uniform(6, 20), _rnd.uniform(1.0, 2.8),
        _rnd.uniform(30, 80),
    ))


def draw_particles(d, t):
    for (x0, y0, spd, ph, amp, sz, al) in PARTICLES:
        y = (y0 - t * spd) % H
        x = x0 + math.sin(t * 0.6 + ph) * amp
        r = sz * SS
        d.ellipse([x * SS - r, y * SS - r, x * SS + r, y * SS + r],
                  fill=(255, 255, 255, int(al)))


# ---------------- 通用 ----------------
def rr(d, box, radius, fill=None, outline=None, width=1):
    return d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def text_c(d, xy, s, font, fill, anchor="mm"):
    d.text((xy[0] * SS, xy[1] * SS), s, font=font, fill=fill, anchor=anchor)


def draw_cursor(d, x, y, color, scale=1.0, press=0.0):
    s = scale * SS
    px, py = x * SS, y * SS
    pts = [(px, py), (px, py + 30 * s), (px + 9 * s, py + 21 * s),
           (px + 15 * s, py + 36 * s), (px + 20 * s, py + 34 * s),
           (px + 14 * s, py + 20 * s), (px + 28 * s, py + 20 * s)]
    d.polygon(pts, fill=(*color, 255))
    d.line(pts + [pts[0]], fill=(255, 255, 255, 255), width=max(2, int(2 * s)))
    if press > 0:
        r = int(9 * s)
        d.ellipse([px - r, py - r, px + r, py + r], outline=(*color, 200), width=max(2, int(2 * s)))


def draw_pill(d, x, y, text, bg, fg=(255, 255, 255), font_size=22, alpha=1.0):
    font = F(FONT_BOLD, font_size)
    tw = font.getlength(text) / SS
    h = font_size + 14
    pad = 14
    w = tw + pad * 2
    rr(d, [x * SS, (y - h / 2) * SS, (x + w) * SS, (y + h / 2) * SS], (h / 2) * SS,
       fill=(*bg, int(255 * alpha)))
    d.text(((x + pad) * SS, y * SS), text, font=font, fill=fg, anchor="lm")
    return w


def draw_check(d, x, y, s, color=GREEN, appear=1.0):
    a = int(255 * clamp(appear))
    s *= SS
    w = max(2, int(4 * s))
    x, y = x * SS, y * SS
    d.line([(x - 8 * s, y), (x - 2 * s, y + 7 * s)], fill=(*color, a), width=w)
    d.line([(x - 2 * s, y + 7 * s), (x + 11 * s, y - 7 * s)], fill=(*color, a), width=w)


def draw_subtitle(d, text, tl, t0=1.0):
    a = clamp((tl - t0) / 0.6)
    if a <= 0:
        return
    d.text((W / 2 * SS, (H - 225) * SS), text, font=F(FONT_BOLD, 46),
           fill=(24, 32, 48, int(255 * a)), anchor="mm")


# ---------------- 真机 Windows 控件 ----------------
def win_button(d, x, y, w, h, label, face=None, txt=None, pressed=False, font_size=18, bold=False):
    if face is None:
        face = BTN_PRESS if pressed else BTN_FACE
    if txt is None:
        txt = WIN_TEXT
    d.rectangle([x * SS, y * SS, (x + w) * SS, (y + h) * SS], fill=face, outline=(110, 112, 116))
    d.line([(x + 1) * SS, (y + h - 1) * SS, (x + 1) * SS, (y + 1) * SS], fill=(255, 255, 255), width=SS)
    d.line([(x + 1) * SS, (y + 1) * SS, (x + w - 1) * SS, (y + 1) * SS], fill=(255, 255, 255), width=SS)
    d.line([(x + w - 1) * SS, (y + 1) * SS, (x + w - 1) * SS, (y + h - 1) * SS], fill=(150, 152, 156), width=SS)
    d.line([(x + 1) * SS, (y + h - 1) * SS, (x + w - 1) * SS, (y + h - 1) * SS], fill=(150, 152, 156), width=SS)
    font = F(FONT_BOLD if bold else FONT_REG, font_size)
    d.text(((x + w / 2) * SS, (y + h / 2 - 1) * SS), label, font=font, fill=txt, anchor="mm")


def win_checkbox(d, x, y, checked, label, font_size=18):
    s = 18
    d.rectangle([x * SS, y * SS, (x + s) * SS, (y + s) * SS], fill=(255, 255, 255), outline=(110, 112, 116))
    if checked:
        d.line([(x + 4) * SS, (y + 9) * SS, (x + 8) * SS, (y + 14) * SS], fill=(20, 20, 22), width=2 * SS)
        d.line([(x + 8) * SS, (y + 14) * SS, (x + 15) * SS, (y + 4) * SS], fill=(20, 20, 22), width=2 * SS)
    d.text(((x + s + 8) * SS, (y + s / 2) * SS), label, font=F(FONT_REG, font_size), fill=WIN_TEXT, anchor="lm")


def win_input(d, x, y, w, h, value, font_size=18):
    d.rectangle([x * SS, y * SS, (x + w) * SS, (y + h) * SS], fill=(255, 255, 255), outline=(120, 122, 126))
    d.line([(x + 1) * SS, (y + 1) * SS, (x + w - 1) * SS, (y + 1) * SS], fill=(160, 162, 166), width=SS)
    d.line([(x + 1) * SS, (y + 1) * SS, (x + 1) * SS, (y + h - 1) * SS], fill=(160, 162, 166), width=SS)
    if value:
        d.text(((x + w - 10) * SS, (y + h / 2) * SS), value, font=F(FONT_REG, font_size), fill=WIN_TEXT, anchor="rm")


def draw_table(d, fill_rows, a=255, unit=1, cuvette="Outer", rows=None):
    if rows is None:
        rows = CHECK_ROWS
    tx = WIN_X + 36
    ty = WIN_Y + 408
    c0 = 80
    cw = 76
    row_h = 24
    total_w = c0 + 13 * cw
    d.text((tx * SS, ty * SS), "Cuvette No. 24    Cuvette %s    Unit No.%d" % (cuvette, unit),
           font=F(FONT_REG, 16), fill=(20, 20, 22, a), anchor="lm")
    hy = ty + 18
    d.rectangle([tx * SS, hy * SS, (tx + total_w) * SS, (hy + row_h) * SS],
                fill=(*TABLE_HEAD, a), outline=(*TABLE_GRID, a))
    d.text(((tx + c0 / 2) * SS, (hy + row_h / 2) * SS), "编号", font=F(FONT_REG, 14), fill=(20, 20, 22, a), anchor="mm")
    for j, wl in enumerate(WAVELENGTHS):
        cx = tx + c0 + j * cw
        d.text(((cx + cw / 2) * SS, (hy + row_h / 2) * SS), wl, font=F(FONT_REG, 13), fill=(20, 20, 22, a), anchor="mm")
    for r_i, (label, vals) in enumerate(rows):
        ry = hy + row_h + r_i * row_h
        d.rectangle([tx * SS, ry * SS, (tx + total_w) * SS, (ry + row_h) * SS],
                    fill=(*TABLE_BG, a), outline=(*TABLE_GRID, a))
        d.text(((tx + c0 / 2) * SS, (ry + row_h / 2) * SS), label, font=F(FONT_REG, 13), fill=(20, 20, 22, a), anchor="mm")
        if r_i < fill_rows:
            for j, v in enumerate(vals):
                cx = tx + c0 + j * cw
                d.text(((cx + cw / 2) * SS, (ry + row_h / 2) * SS), v, font=F(FONT_REG, 12),
                       fill=(20, 20, 22, a), anchor="mm")
    sbx = WIN_X + WIN_W - 64
    d.rectangle([sbx * SS, hy * SS, (sbx + 26) * SS, (hy + row_h * 9) * SS], fill=(224, 224, 224, a), outline=(150, 152, 156, a))
    d.polygon([((sbx + 13) * SS, (hy + 6) * SS), ((sbx + 5) * SS, (hy + 18) * SS), ((sbx + 21) * SS, (hy + 18) * SS)],
              fill=(110, 112, 116, a))
    by = hy + row_h * 9
    d.polygon([((sbx + 13) * SS, (by - 6) * SS), ((sbx + 5) * SS, (by - 18) * SS), ((sbx + 21) * SS, (by - 18) * SS)],
              fill=(110, 112, 116, a))


def draw_au5800_window(d, alpha, fill_rows, pressed="", unit_sel=1, cuvette="Outer", show_print=True, rows=None):
    if alpha <= 0:
        return
    a = int(255 * alpha)
    x0, y0, w, h = WIN_X, WIN_Y, WIN_W, WIN_H
    rr(d, [(x0 + 6) * SS, (y0 + 8) * SS, (x0 + w + 6) * SS, (y0 + h + 8) * SS], 2 * SS,
       fill=(40, 55, 80, int(50 * alpha)))
    d.rectangle([x0 * SS, y0 * SS, (x0 + w) * SS, (y0 + h) * SS], fill=(*WIN_PANEL, a), outline=(*WIN_BORDER, a), width=2 * SS)
    for yy in range(36):
        col = lerp_color(WIN_TITLE_TOP, WIN_TITLE_BOT, yy / 36)
        d.line([x0 * SS, (y0 + yy) * SS, (x0 + w) * SS, (y0 + yy) * SS], fill=(*col, a), width=SS)
    d.rectangle([(x0 + 8) * SS, (y0 + 6) * SS, (x0 + 96) * SS, (y0 + 30) * SS], fill=(240, 243, 247, a), outline=(150, 160, 175, a))
    d.text(((x0 + 52) * SS, (y0 + 18) * SS), "AU5800", font=F(FONT_BOLD, 16), fill=(40, 60, 90, a), anchor="mm")
    d.text(((x0 + w / 2) * SS, (y0 + 18) * SS), "开始", font=F(FONT_BOLD, 20), fill=(255, 255, 255, a), anchor="mm")
    win_button(d, x0 + w - 96, y0 + 5, 82, 26, "信息", font_size=15)
    d.text(((x0 + 40) * SS, (y0 + 58) * SS), "Photometer Check", font=F(FONT_REG, 20), fill=(20, 20, 22, a), anchor="lm")
    d.text(((x0 + w / 2) * SS, (y0 + 58) * SS), "0 - 100% Sequence", font=F(FONT_REG, 20), fill=(20, 20, 22, a), anchor="mm")
    d.text(((x0 + w / 2) * SS, (y0 + 118) * SS), "Press OK button to Start.", font=F(FONT_REG, 20), fill=(20, 20, 22, a), anchor="mm")
    win_checkbox(d, x0 + w / 2 - 150, y0 + 150, True, "1号单元")
    win_checkbox(d, x0 + w / 2 + 20, y0 + 150, True, "2号单元")
    d.text(((x0 + 330) * SS, (y0 + 196) * SS), "Cuvette No.", font=F(FONT_REG, 18), fill=WIN_TEXT, anchor="lm")
    win_input(d, x0 + 500, y0 + 182, 200, 28, "24")
    d.text(((x0 + 362) * SS, (y0 + 232) * SS), "Times", font=F(FONT_REG, 18), fill=WIN_TEXT, anchor="lm")
    win_input(d, x0 + 500, y0 + 218, 200, 28, "3")
    d.text(((x0 + 150) * SS, (y0 + 275) * SS), "Unit No.", font=F(FONT_REG, 18), fill=WIN_TEXT, anchor="lm")
    win_button(d, x0 + 280, y0 + 262, 46, 34, "1", face=BLUE_SEL if unit_sel == 1 else BTN_FACE,
               txt=(255, 255, 255) if unit_sel == 1 else WIN_TEXT, font_size=18, bold=True)
    win_button(d, x0 + 342, y0 + 262, 46, 34, "2", face=BLUE_SEL if unit_sel == 2 else BTN_FACE,
               txt=(255, 255, 255) if unit_sel == 2 else WIN_TEXT, font_size=18, bold=True)
    d.text(((x0 + 150) * SS, (y0 + 318) * SS), "Cuvette", font=F(FONT_REG, 18), fill=WIN_TEXT, anchor="lm")
    win_input(d, x0 + 280, y0 + 302, 200, 30, "")
    d.text(((x0 + 296) * SS, (y0 + 317) * SS), cuvette, font=F(FONT_REG, 18), fill=WIN_TEXT, anchor="lm")
    d.rectangle([(x0 + 448) * SS, (y0 + 303) * SS, (x0 + 479) * SS, (y0 + 331) * SS], fill=(224, 224, 220), outline=(140, 142, 146))
    d.polygon([((x0 + 463) * SS, (y0 + 324) * SS), ((x0 + 454) * SS, (y0 + 311) * SS), ((x0 + 472) * SS, (y0 + 311) * SS)],
              fill=(40, 40, 40))
    win_button(d, x0 + 330, y0 + 348, 150, 46, "确定", pressed=(pressed == "确定"), font_size=19)
    win_button(d, x0 + 640, y0 + 348, 150, 46, "取消", pressed=(pressed == "取消"), font_size=19)
    draw_table(d, fill_rows, a, unit_sel, cuvette, rows)
    if show_print:
        win_button(d, x0 + w - 250, y0 + h - 66, 150, 44, "打印", pressed=(pressed == "打印"), font_size=19)


# ---------------- 报告生成器界面 ----------------
RW_X, RW_Y, RW_W, RW_H = 300, 70, 1320, 700


def draw_report_ui(d, alpha, imported, report_progress, pressed_gen):
    if alpha <= 0:
        return
    a = int(255 * alpha)
    x0, y0, w, h = RW_X, RW_Y, RW_W, RW_H
    rr(d, [(x0 + 6) * SS, (y0 + 8) * SS, (x0 + w + 6) * SS, (y0 + h + 8) * SS], 4 * SS, fill=(40, 55, 80, int(48 * alpha)))
    d.rectangle([x0 * SS, y0 * SS, (x0 + w) * SS, (y0 + h) * SS], fill=(*WIN_PANEL, a), outline=(*WIN_BORDER, a), width=2 * SS)
    for yy in range(36):
        col = lerp_color(WIN_TITLE_TOP, WIN_TITLE_BOT, yy / 36)
        d.line([x0 * SS, (y0 + yy) * SS, (x0 + w) * SS, (y0 + yy) * SS], fill=(*col, a), width=SS)
    d.text(((x0 + w / 2) * SS, (y0 + 18) * SS), "AU5800 校准报告生成器", font=F(FONT_BOLD, 20), fill=(255, 255, 255, a), anchor="mm")
    ix, iy, iw, ih = x0 + 36, y0 + 70, 420, 440
    d.rectangle([ix * SS, iy * SS, (ix + iw) * SS, (iy + ih) * SS], fill=(244, 246, 250, a), outline=(150, 160, 175, a), width=2 * SS)
    d.text(((ix + iw / 2) * SS, (iy + 28) * SS), "PDF 数据报告", font=F(FONT_BOLD, 18), fill=(60, 72, 90, a), anchor="mm")
    if not imported:
        d.rectangle([(ix + 30) * SS, (iy + 70) * SS, (ix + iw - 30) * SS, (iy + ih - 40) * SS], outline=(160, 170, 185, a), width=2 * SS)
        d.text(((ix + iw / 2) * SS, (iy + 230) * SS), "拖入 PDF 报告", font=F(FONT_REG, 24), fill=(120, 132, 150, a), anchor="mm")
        d.text(((ix + iw / 2) * SS, (iy + 268) * SS), "或 点击选择文件", font=F(FONT_REG, 20), fill=(150, 160, 175, a), anchor="mm")
    else:
        cx, cy = ix + iw / 2 - 51, iy + 70
        d.rectangle([cx * SS, cy * SS, (cx + 102) * SS, (cy + 128) * SS], fill=(239, 68, 68, a))
        d.text(((cx + 51) * SS, (cy + 48) * SS), "PDF", font=F(FONT_BOLD, 28), fill=(255, 255, 255, a), anchor="mm")
        d.text(((cx + 51) * SS, (cy + 88) * SS), "报告", font=F(FONT_REG, 17), fill=(255, 255, 255, a), anchor="mm")
        d.text(((ix + iw / 2) * SS, (iy + 245) * SS), "Photometer_Check_24.pdf", font=F(FONT_BOLD, 15), fill=(30, 40, 56, a), anchor="mm")
        d.text(((ix + iw / 2) * SS, (iy + 280) * SS), "已导入 · 数据完整", font=F(FONT_REG, 15), fill=(34, 150, 94, a), anchor="mm")
    rx, ry, rw, rh = x0 + 490, y0 + 70, 794, 440
    d.rectangle([rx * SS, ry * SS, (rx + rw) * SS, (ry + rh) * SS], fill=(255, 255, 255, a), outline=(170, 178, 190, a), width=2 * SS)
    if report_progress <= 0:
        d.text(((rx + rw / 2) * SS, (ry + rh / 2) * SS), "校准报告预览", font=F(FONT_REG, 22), fill=(170, 180, 195, a), anchor="mm")
    else:
        d.text(((rx + rw / 2) * SS, (ry + 46) * SS), "AU5800 校准报告", font=F(FONT_BOLD, 34), fill=(24, 32, 48, int(255 * report_progress)), anchor="mm")
        d.line([(rx + 40) * SS, (ry + 82) * SS, (rx + rw - 40) * SS, (ry + 82) * SS], fill=(60, 80, 110, int(255 * report_progress)), width=2 * SS)
        lines = [
            ("仪器型号：", "Beckman AU5800"),
            ("比色杯号：", "24"),
            ("比色杯类型：", "Outer"),
            ("检测单元：", "Unit No.1"),
            ("检测波长：", "340nm ~ 800nm（13 个波长）"),
            ("检测项目：", "0% / 100% / Mean / Range / SD / CV"),
        ]
        for i, (k, v) in enumerate(lines):
            a2 = clamp((report_progress - 0.1 * i) / 0.5)
            if a2 <= 0:
                continue
            ly = ry + 112 + i * 38
            d.text(((rx + 50) * SS, ly * SS), k, font=F(FONT_BOLD, 17), fill=(70, 82, 100, int(255 * a2)), anchor="lm")
            d.text(((rx + 210) * SS, ly * SS), v, font=F(FONT_REG, 17), fill=(24, 32, 48, int(255 * a2)), anchor="lm")
        a3 = clamp((report_progress - 0.55) / 0.4)
        if a3 > 0:
            d.text(((rx + 50) * SS, (ry + rh - 70) * SS), "校准结论：", font=F(FONT_BOLD, 17), fill=(70, 82, 100, int(255 * a3)), anchor="lm")
            d.text(((rx + 180) * SS, (ry + rh - 70) * SS), "合格", font=F(FONT_BOLD, 26), fill=(34, 160, 94, int(255 * a3)), anchor="lm")
            draw_check(d, rx + rw - 120, ry + rh - 74, 2.4, GREEN, a3)
    bx, by, bw, bh = x0 + w / 2 - 230, y0 + h - 74, 460, 48
    face = BTN_PRESS if pressed_gen else (49, 106, 197)
    d.rectangle([bx * SS, by * SS, (bx + bw) * SS, (by + bh) * SS], fill=(*face, a), outline=(30, 70, 140, a))
    d.text(((bx + bw / 2) * SS, (by + bh / 2 - 1) * SS), "一键生成 AU5800 校准报告", font=F(FONT_BOLD, 20), fill=(255, 255, 255, a), anchor="mm")


def draw_pdf_card(d, x, y, alpha=1.0, scale=1.0):
    a = int(255 * alpha)
    w, h = int(120 * scale), int(150 * scale)
    d.rectangle([x * SS, y * SS, (x + w) * SS, (y + h) * SS], fill=(239, 68, 68, a))
    d.text(((x + w / 2) * SS, (y + h * 0.38) * SS), "PDF", font=F(FONT_BOLD, int(32 * scale)), fill=(255, 255, 255, a), anchor="mm")
    d.text(((x + w / 2) * SS, (y + h * 0.70) * SS), "报告", font=F(FONT_REG, int(19 * scale)), fill=(255, 255, 255, a), anchor="mm")


# ---------------- 场景 ----------------
def scene_at(t):
    for i, (a, b) in enumerate(SCENES):
        if a <= t < b:
            return i, t - a
    return len(SCENES) - 1, DUR - SCENES[-1][0]


def draw_scene(d, idx, tl):
    if idx == 0:
        scene_intro(d, tl)
    elif idx == 1:
        scene_launch(d, tl)
    elif idx == 2:
        scene_read(d, tl)
    elif idx == 3:
        scene_print(d, tl)
    elif idx == 4:
        scene_import(d, tl)
    elif idx == 5:
        scene_generate(d, tl)
    else:
        scene_ending(d, tl)


# ---------------- 工具启动动画（自研 Windows 桌面工具） ----------------
LW, LH = 900, 690
LX, LY = (W - LW) // 2, 92


def _win7_window(d, x0, y0, w, h, title, alpha=1.0):
    """绘制 Win7 风格桌面窗口（标题栏 + 关闭按钮）"""
    a = int(255 * alpha)
    rr(d, [(x0 + 8) * SS, (y0 + 10) * SS, (x0 + w + 8) * SS, (y0 + h + 10) * SS], 6 * SS,
       fill=(30, 45, 70, int(70 * alpha)))
    d.rectangle([x0 * SS, y0 * SS, (x0 + w) * SS, (y0 + h) * SS],
                fill=(240, 240, 240, a), outline=(120, 130, 145, a), width=2 * SS)
    tb = 42
    for yy in range(tb):
        col = lerp_color(WIN_TITLE_TOP, WIN_TITLE_BOT, yy / tb)
        d.line([(x0 + 2) * SS, (y0 + yy) * SS, (x0 + w - 2) * SS, (y0 + yy) * SS], fill=(*col, a), width=SS)
    d.rectangle([(x0 + 14) * SS, (y0 + 9) * SS, (x0 + 40) * SS, (y0 + 35) * SS], fill=(*BLUE_SEL, a))
    d.text(((x0 + 27) * SS, (y0 + 22) * SS), "A", font=F(FONT_BOLD, 16), fill=(255, 255, 255, a), anchor="mm")
    d.text(((x0 + 50) * SS, (y0 + 21) * SS), title, font=F(FONT_BOLD, 18), fill=(24, 40, 66, a), anchor="lm")
    bx, by, bs = x0 + w - 44, y0 + 7, 28
    d.rectangle([bx * SS, by * SS, (bx + bs) * SS, (by + bs) * SS], fill=(196, 72, 62, a), outline=(150, 54, 46, a))
    d.line([(bx + 8) * SS, (by + 8) * SS, (bx + bs - 8) * SS, (by + bs - 8) * SS], fill=(255, 255, 255, a), width=2 * SS)
    d.line([(bx + bs - 8) * SS, (by + 8) * SS, (bx + 8) * SS, (by + bs - 8) * SS], fill=(255, 255, 255, a), width=2 * SS)


def _range_text(start, count):
    """比色杯圆盘 1-204 首尾相接的范围文本"""
    if start < 1 or start > 204:
        return "编号需 1-204"

    def seg(a, b):
        return str(a) if a == b else "%d-%d" % (a, b)

    end = start + count - 1
    if end <= 204:
        rng = seg(start, end)
    else:
        rng = "%s, %s" % (seg(start, 204), seg(1, end - 204))
    return "范围 %s（共%d个）" % (rng, count)


def scene_launch(d, tl):
    a = ease_out_cubic(clamp(tl / 0.45))
    if a <= 0:
        return
    yoff = (1 - a) * 44
    x0, y0 = LX, LY + yoff
    w, h = LW, LH
    _win7_window(d, x0, y0, w, h, "吸光度自动读取工具", a)

    if tl >= 0.7:
        pa = clamp((tl - 0.7) / 0.4)
        draw_pill(d, x0, y0 - 36, "自研 Windows 桌面工具 · 自动驱动仪器读数", BLUE, alpha=pa)

    draw_subtitle(d, "工具一键启动 · 自动配置检测项目与起始比色杯", tl, 1.0)
    if a < 0.999:
        return

    a_full = 255
    cx = x0 + w / 2
    running = tl >= 3.02
    status = "状态: 运行中" if running else "状态: 未启动"
    s_col = (28, 140, 92) if running else INK
    d.text((cx * SS, (y0 + 98) * SS), status, font=F(FONT_BOLD, 40), fill=(*s_col, a_full), anchor="mm")

    # 保存路径行
    dy = y0 + 156
    d.text(((x0 + 84) * SS, dy * SS), "保存路径:", font=F(FONT_REG, 21), fill=(20, 20, 22, a_full), anchor="lm")
    d.text(((x0 + 188) * SS, dy * SS), "C:\\Users\\Administrator\\Desktop", font=F(FONT_REG, 18),
           fill=(24, 90, 200, a_full), anchor="lm")
    win_button(d, x0 + w - 158, dy - 18, 108, 36, "浏览", font_size=19)

    # 表头
    hy = y0 + 204
    d.text(((x0 + 446) * SS, hy * SS), "起始编号", font=F(FONT_REG, 16), fill=(128, 140, 158, a_full), anchor="mm")
    d.text(((x0 + 538) * SS, hy * SS), "读数范围", font=F(FONT_REG, 16), fill=(128, 140, 158, a_full), anchor="lm")

    rows = [
        ("杂散光", "10", 1),
        ("340nm读数(重铬酸钾)", "5", 11),
        ("480nm读数(橙黄G)", "16", 11),
        ("准确度", "27", 2),
    ]
    for i, (label, full, count) in enumerate(rows):
        ry = y0 + 258 + i * 62
        win_checkbox(d, x0 + 56, ry - 13, True, label, font_size=21)
        k = clamp((tl - (0.62 + i * 0.40)) / 0.30)
        n = int(k * len(full) + 0.999) if k > 0 else 0
        val = full[:n]
        ex, ey, ew, eh = x0 + 382, ry - 20, 128, 40
        d.rectangle([ex * SS, ey * SS, (ex + ew) * SS, (ey + eh) * SS],
                    fill=(255, 255, 255, a_full), outline=(120, 122, 126, a_full))
        d.line([(ex + 1) * SS, (ey + 1) * SS, (ex + ew - 1) * SS, (ey + 1) * SS], fill=(160, 162, 166, a_full), width=SS)
        d.line([(ex + 1) * SS, (ey + 1) * SS, (ex + 1) * SS, (ey + eh - 1) * SS], fill=(160, 162, 166, a_full), width=SS)
        if val:
            d.text(((ex + ew - 14) * SS, (ey + eh / 2) * SS), val, font=F(FONT_REG, 23),
                   fill=(20, 20, 22, a_full), anchor="rm")
        if count > 1 and val:
            d.text(((x0 + 538) * SS, ry * SS), _range_text(int(val), count), font=F(FONT_REG, 17),
                   fill=(128, 140, 158, a_full), anchor="lm")

    # 底部三个按钮
    bw, bh, gap = 172, 52, 26
    total_bw = 3 * bw + 2 * gap
    bx0 = x0 + (w - total_bw) / 2
    by0 = y0 + h - 94
    pressed = 2.95 <= tl < 3.28
    win_button(d, bx0, by0, bw, bh, "开始(F9)", pressed=pressed, font_size=21, bold=True)
    win_button(d, bx0 + bw + gap, by0, bw, bh, "暂停(F10)", font_size=21, bold=True)
    win_button(d, bx0 + 2 * (bw + gap), by0, bw, bh, "停止(F11)", font_size=21, bold=True)

    # 光标移动到“开始”并点击
    if tl >= 2.15:
        k = ease_in_out_cubic(clamp((tl - 2.15) / 0.80))
        sx, sy = x0 + w - 90, y0 + h - 28
        tx, ty = bx0 + bw / 2, by0 + bh / 2 + 6
        px = sx + (tx - sx) * k
        py = sy + (ty - sy) * k
        draw_cursor(d, px, py, INK, 0.9, 0.8 if pressed else 0.0)


def scene_intro(d, tl):
    cx = W / 2
    a = ease_out_back(clamp(tl / 0.6))
    if a > 0.01:
        rr(d, [(cx - 75) * SS, 290 * SS, (cx + 75) * SS, 440 * SS], 26 * SS,
           fill=(255, 255, 255, int(255 * a)), outline=(200, 214, 232, int(255 * a)), width=2 * SS)
        d.rectangle([(cx - 38) * SS, 322 * SS, (cx + 38) * SS, 360 * SS], fill=(*BLUE_SEL, int(255 * a)))
        d.text((cx * SS, 341 * SS), "AU", font=F(FONT_BOLD, 22), fill=(255, 255, 255, int(255 * a)), anchor="mm")
        d.text((cx * SS, 392 * SS), "5800", font=F(FONT_BOLD, 24), fill=(40, 70, 120, int(255 * a)), anchor="mm")
    if tl >= 0.6:
        a2 = ease_out_quart(clamp((tl - 0.6) / 0.5))
        d.text((cx * SS, 510 * SS), "Beckman AU5800 自动校准工具", font=F(FONT_BOLD, 80),
               fill=(24, 32, 48, int(255 * a2)), anchor="mm")
    if tl >= 1.0:
        a3 = ease_out_quart(clamp((tl - 1.0) / 0.5))
        d.text((cx * SS, 600 * SS), "替代人工操作 · 自动读取 · 自动打印 · 一键生成校准报告",
               font=F(FONT_REG, 34), fill=(90, 102, 118, int(255 * a3)), anchor="mm")


def scene_read(d, tl):
    # 演示顺序：1单元 Inner → 打印，1单元 Outer → 打印，2单元 Inner → 打印，2单元 Outer → 打印
    # 全程无鼠标移动，界面自动切换并生成数据、自动打印
    seq = [(1, "Inner", 0.5), (1, "Outer", 2.2), (2, "Inner", 3.9), (2, "Outer", 5.6)]
    unit, cuvette, t0 = seq[0]
    for s in seq:
        if tl >= s[2]:
            unit, cuvette, t0 = s
    rows = DATA[(unit, cuvette)]
    fill = int(clamp((tl - t0 - 0.08) / 0.5) * len(rows))
    pressed = "打印" if (t0 + 1.16) <= tl < (t0 + 1.48) else ""
    draw_au5800_window(d, clamp(tl / 0.5), fill, pressed=pressed, unit_sel=unit,
                       cuvette=cuvette, rows=rows)
    # 每次打印后的“已打印”提示（在下一次切换前淡出）
    if (t0 + 1.16) <= tl < (t0 + 1.62):
        ai = clamp((t0 + 1.62 - tl) / 0.26)
        draw_check(d, WIN_X + WIN_W - 372, WIN_Y + WIN_H - 44, 1.35, GREEN, ai)
        d.text(((WIN_X + WIN_W - 354) * SS, (WIN_Y + WIN_H - 44) * SS), "已打印",
               font=F(FONT_BOLD, 16), fill=(34, 150, 94, int(255 * ai)), anchor="lm")
    draw_subtitle(d, "自动读取光度计数据 · 全程无需人工操作", tl, 0.8)


def scene_print(d, tl):
    rows = DATA[(2, "Outer")]
    pressed = "打印" if (0.45 < tl < 0.85) else ""
    draw_au5800_window(d, 1.0, len(rows), pressed=pressed, unit_sel=2, cuvette="Outer", rows=rows)
    if tl >= 1.0:
        a = clamp((tl - 1.0) / 0.5)
        draw_pdf_card(d, 1560, 190, a, 1.0)
        d.text((1620 * SS, 382 * SS), "Photometer_Check_24.pdf", font=F(FONT_BOLD, 14),
               fill=(24, 32, 48, int(255 * a)), anchor="mm")
    draw_subtitle(d, "自动打印 · 生成 PDF 数据报告", tl, 0.8)


def scene_import(d, tl):
    imported = tl > 1.2
    draw_report_ui(d, clamp(tl / 0.5), imported, 0, pressed_gen=False)
    if 0.3 < tl < 1.6:
        a = clamp((tl - 0.3) / 0.4)
        k = clamp((tl - 0.3) / 0.9)
        e = ease_out_cubic(k)
        sx, sy = 1500, 120
        dx, dy = RW_X + 36 + 210 - 51, RW_Y + 70 + 70
        x = sx + (dx - sx) * e
        y = sy + (dy - sy) * e
        draw_pdf_card(d, x, y, a, 0.7 + 0.15 * e)
    draw_subtitle(d, "将打印的 PDF 数据报告导入", tl, 0.8)


def scene_generate(d, tl):
    pressed = 1.0 < tl < 1.3
    report_progress = clamp((tl - 1.4) / 2.2)
    draw_report_ui(d, 1.0, True, report_progress, pressed)
    gx, gy = RW_X + RW_W / 2, RW_Y + RW_H - 74 + 24
    if 0.3 < tl < 1.6:
        ph = (tl - 0.3) * 1.6
        ox = math.sin(ph * math.pi * 2) * 12
        draw_cursor(d, gx + ox - 10, gy - 56, BLUE, 0.85, 0.6 if pressed else 0.0)
        draw_pill(d, gx - 52, gy - 96, "自动", BLUE)
    draw_subtitle(d, "一键生成 AU5800 校准报告", tl, 0.8)


def scene_ending(d, tl):
    cx = W / 2
    a1 = ease_out_quart(clamp((tl - 0.2) / 0.5))
    d.text((cx * SS, 380 * SS), "Beckman AU5800 自动校准工具", font=F(FONT_BOLD, 86),
           fill=(24, 32, 48, int(255 * a1)), anchor="mm")
    a2 = ease_out_quart(clamp((tl - 0.7) / 0.5))
    d.text((cx * SS, 480 * SS), "自动读取 · 自动打印 · 一键生成校准报告", font=F(FONT_REG, 40),
           fill=(90, 102, 118, int(255 * a2)), anchor="mm")
    a3 = ease_out_quart(clamp((tl - 1.2) / 0.5))
    d.text((cx * SS, 550 * SS), "适用于 Beckman AU5800 全自动生化分析仪", font=F(FONT_LIGHT, 32),
           fill=(128, 140, 158, int(255 * a3)), anchor="mm")
    a4 = ease_out_quart(clamp((tl - 1.7) / 0.5))
    d.text((cx * SS, 650 * SS), "Deng XingGuo", font=F(FONT_BOLD, 32), fill=(70, 82, 100, int(255 * a4)), anchor="mm")


# ---------------- 转场 ----------------
def edge_fade(t):
    """仅片头片尾的柔和淡入淡出；场景之间改用交叉溶解，避免白屏闪烁"""
    a = 0.0
    if t < 0.4:
        a = 1 - t / 0.4
    if t > DUR - 0.5:
        a = max(a, (t - (DUR - 0.5)) / 0.5)
    return clamp(a)


# ---------------- 渲染 ----------------
_bg = None


def _scene_frame(idx, tl, t):
    """渲染单个场景图层并合成到背景上（不缩放）"""
    layer = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    draw_particles(d, t)
    draw_scene(d, idx, tl)
    img = _bg.copy()
    img.alpha_composite(layer)
    return img


# 画面主体放大：裁取中央 1600x900 逻辑区域铺满 1920x1080（内容放大 1.2 倍，减少四周留白）
ZOOM_BOX = (180, 20, 1780, 920)


def render_frame(t):
    global _bg
    if _bg is None:
        _bg = build_background()
    idx, tl = scene_at(t)
    img = _scene_frame(idx, tl, t)
    # 场景边界前后各 TRANS 秒内做交叉溶解（上一场景淡出、下一场景淡入）
    for i in range(1, len(SCENES)):
        s = SCENES[i][0]
        if s - TRANS <= t < s + TRANS:
            k = smoothstep((t - (s - TRANS)) / (2 * TRANS))
            prev = _scene_frame(i - 1, t - SCENES[i - 1][0], t)
            nxt = _scene_frame(i, t - s, t)
            img = Image.blend(prev, nxt, k)
            break
    box = tuple(v * SS for v in ZOOM_BOX)
    img = img.crop(box).resize((W, H), Image.LANCZOS).convert("RGB")
    fa = edge_fade(t)
    if fa > 0:
        white = Image.new("RGB", (W, H), (255, 255, 255))
        img = Image.blend(img, white, fa)
    return img


# ---------------- 音频 ----------------
def _note_freq(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


def _smooth(x, k):
    """滑动平均低通（用于快速构造低/高通噪声）"""
    if k <= 1 or len(x) <= k:
        return x.copy()
    c = np.cumsum(np.insert(x, 0, 0.0))
    y = (c[k:] - c[:-k]) / k
    return np.concatenate([np.full(k - 1, y[0]), y])


def generate_audio(sr=44100):
    """合成 33 秒立体声科技感配乐：柔和 Pad 铺底 + 贝斯脉冲 + 拨弦琶音 + 轻量打击 + 转场音效"""
    n = int(DUR * sr)
    rng = np.random.default_rng(11)

    # 4 层缓冲：pad 铺底 / bass 贝斯 / arp 琶音 / perc 打击 / fx 转场音效
    layers = {name: [np.zeros(n), np.zeros(n)] for name in ("pad", "bass", "arp", "perc", "fx")}

    def add_to(name, sig, t0, gain=1.0, pan=0.0):
        bl, br = layers[name]
        i0 = int(t0 * sr)
        if i0 >= n or i0 + len(sig) <= 0:
            return
        if i0 < 0:
            sig = sig[-i0:]
            i0 = 0
        i1 = min(n, i0 + len(sig))
        s = sig[:i1 - i0] * gain
        gl = math.cos((pan + 1) * math.pi / 4)
        gr = math.sin((pan + 1) * math.pi / 4)
        bl[i0:i1] += s * gl
        br[i0:i1] += s * gr

    # 和弦进行：C - G - Am - F，每小节 2.5 秒（96 BPM）
    chord_dur = 2.5
    prog = [
        (48, [60, 64, 67, 72]),  # C
        (43, [59, 62, 67, 71]),  # G
        (45, [57, 60, 64, 69]),  # Am
        (41, [57, 60, 65, 69]),  # F
    ]
    n_chords = int(math.ceil(DUR / chord_dur))

    # 1) Pad：失谐正弦叠加 + 缓慢起落，声部之间左右铺开
    for ci in range(n_chords):
        root, tones = prog[ci % 4]
        t0 = ci * chord_dur
        dur = chord_dur + 0.7
        m = int(dur * sr)
        tt = np.arange(m) / sr
        env = np.minimum(1, tt / 0.55) * np.minimum(1, (dur - tt) / 0.8)
        env = np.clip(env, 0, 1) ** 1.4
        for j, note in enumerate(tones):
            f = _note_freq(note)
            for det, ph in ((-0.0028, 0.0), (0.0028, 1.7)):
                comp = (np.sin(2 * math.pi * f * (1 + det) * tt + ph)
                        + 0.32 * np.sin(2 * math.pi * 2 * f * (1 + det) * tt + 0.6)
                        + 0.10 * np.sin(2 * math.pi * 3 * f * (1 + det) * tt))
                pan = clamp(-0.45 + 0.9 * (j / max(1, len(tones) - 1)) + det * 60, -0.8, 0.8)
                add_to("pad", comp * env * 0.05, t0, 1.0, pan)

    # 2) 贝斯：根音低八度，每小节四拍脉冲
    for bi in range(n_chords):
        root, _ = prog[bi % 4]
        f = _note_freq(root - 12)
        for k, off in enumerate((0.0, 0.625, 1.25, 1.875)):
            m = int(0.55 * sr)
            tt = np.arange(m) / sr
            env = np.minimum(1, tt / 0.012) * np.exp(-tt * 5.5)
            sig = (np.sin(2 * math.pi * f * tt) + 0.38 * np.sin(2 * math.pi * 2 * f * tt)) * env
            add_to("bass", sig, bi * chord_dur + off, 0.15 if k == 0 else 0.10, 0.0)

    # 3) 琶音：16 分音符拨弦，带左右声像摆动与节奏留白
    step = chord_dur / 16.0
    pattern = [0, -1, 2, 1, 3, -1, 2, 1, 0, 2, -1, 3, 2, 1, 3, -1]
    for s in range(int(DUR / step)):
        p = pattern[s % 16]
        if p < 0:
            continue
        t0 = s * step
        _, tones = prog[int(t0 / chord_dur) % 4]
        notes = tones + [tones[0] + 12]
        f = _note_freq(notes[p])
        m = int(0.7 * sr)
        tt = np.arange(m) / sr
        env = np.minimum(1, tt / 0.006) * np.exp(-tt * 7.0)
        sig = (np.sin(2 * math.pi * f * tt)
               + 0.30 * np.sin(2 * math.pi * 2 * f * tt) * np.exp(-tt * 9)
               + 0.12 * np.sin(2 * math.pi * 4 * f * tt) * np.exp(-tt * 16)) * env
        add_to("arp", sig, t0, 0.085 if s % 4 == 0 else 0.058, 0.45 * math.sin(s * 0.9))

    # 4) 轻量打击：底鼓（1/3 拍）、沙锤（2/4 拍）、踩镲（8 分）
    eighth = chord_dur / 8.0
    for e in range(int(DUR / eighth)):
        t0 = e * eighth
        if e % 8 in (0, 4):
            m = int(0.35 * sr)
            tt = np.arange(m) / sr
            f = 44 + 95 * np.exp(-tt * 30)
            sig = np.sin(2 * math.pi * np.cumsum(f) / sr) * np.exp(-tt * 9.0)
            add_to("perc", sig, t0, 0.30, 0.0)
        if e % 8 in (2, 6):
            m = int(0.22 * sr)
            tt = np.arange(m) / sr
            nz = rng.standard_normal(m)
            nz = nz - _smooth(nz, 10)
            add_to("perc", nz * np.exp(-tt * 22.0), t0, 0.08, 0.15)
        m = int(0.06 * sr)
        tt = np.arange(m) / sr
        nz = rng.standard_normal(m)
        nz = nz - _smooth(nz, 4)
        add_to("perc", nz * np.exp(-tt * 90.0), t0, 0.05 if e % 2 == 0 else 0.035, -0.25 if e % 2 == 0 else 0.25)

    # 5) 转场音效：上升气流 whoosh + 清脆钟琴提示音
    for i in range(1, len(SCENES)):
        tb = SCENES[i][0]
        m = int(0.7 * sr)
        tt = np.arange(m) / sr
        nz = rng.standard_normal(m)
        hp = nz - _smooth(nz, 18)
        env = np.clip(tt / 0.7, 0, 1) ** 2.2
        cut = int(0.85 * m)
        env[cut:] *= np.linspace(1, 0, m - cut)
        add_to("fx", hp * env, tb - 0.7, 0.09, 0.0)
        f = _note_freq(84)
        m2 = int(1.2 * sr)
        tt2 = np.arange(m2) / sr
        bell = (np.sin(2 * math.pi * f * tt2)
                + 0.45 * np.sin(2 * math.pi * f * 2.01 * tt2)
                + 0.22 * np.sin(2 * math.pi * f * 3.0 * tt2)) * np.exp(-tt2 * 5.0) * np.minimum(1, tt2 / 0.004)
        add_to("fx", bell, tb, 0.065, 0.25 if i % 2 else -0.25)

    # 分段动态：前奏只有 Pad，2.6s 后节奏层进入，结尾收束
    t = np.arange(n) / sr

    def t_env(points):
        return np.interp(t, [p[0] for p in points], [p[1] for p in points])

    env_pad = t_env([(0, 0.85), (2.6, 1.0), (28.3, 1.0), (DUR, 0.8)])
    env_rhythm = t_env([(0, 0.0), (2.4, 0.0), (3.0, 0.85), (6.4, 1.0), (28.0, 1.0), (30.0, 0.45), (DUR, 0.25)])
    L = (layers["pad"][0] * env_pad + layers["bass"][0] * env_rhythm + layers["arp"][0] * env_rhythm
         + layers["perc"][0] * env_rhythm + layers["fx"][0])
    R = (layers["pad"][1] * env_pad + layers["bass"][1] * env_rhythm + layers["arp"][1] * env_rhythm
         + layers["perc"][1] * env_rhythm + layers["fx"][1])

    # 简易立体声混响：多个延迟抽头交叉混合，增加空间感
    wetL = np.zeros(n)
    wetR = np.zeros(n)
    for delay, g, cross in ((0.113, 0.20, 0.0), (0.179, 0.14, 0.25), (0.291, 0.10, 0.0), (0.433, 0.07, 0.30)):
        d = int(delay * sr)
        wetL[d:] += (L[:-d] * (1 - cross) + R[:-d] * cross) * g
        wetR[d:] += (R[:-d] * (1 - cross) + L[:-d] * cross) * g
    L += wetL
    R += wetR

    # 母带：归一化 + 软限幅 + 首尾淡入淡出
    peak = max(np.max(np.abs(L)), np.max(np.abs(R))) + 1e-9
    L, R = np.tanh(L / peak * 1.15), np.tanh(R / peak * 1.15)
    fi = int(0.35 * sr)
    fo = int(0.7 * sr)
    ramp_in = np.linspace(0, 1, fi) ** 1.5
    ramp_out = np.linspace(1, 0, fo) ** 1.5
    for ch in (L, R):
        ch[:fi] *= ramp_in
        ch[-fo:] *= ramp_out
    peak2 = max(np.max(np.abs(L)), np.max(np.abs(R))) + 1e-9
    return np.stack([L, R], axis=1) / peak2 * 0.92


def write_audio(buf, sr=44100):
    data = (buf * 32767).astype(np.int16)
    channels = buf.shape[1] if buf.ndim == 2 else 1
    with wave.open(TMP_AUDIO, "w") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(data.tobytes())


def main():
    print("渲染视频帧 ...")
    writer = imageio.get_writer(TMP_VIDEO, fps=FPS, codec="libx264",
                                quality=8, pixelformat="yuv420p", macro_block_size=None)
    for f in range(TOTAL):
        t = f / FPS
        frame = render_frame(t)
        writer.append_data(np.asarray(frame))
        if (f + 1) % 300 == 0:
            print("  进度 %d/%d 帧" % (f + 1, TOTAL))
    writer.close()
    print("视频帧完成")

    print("合成配乐 ...")
    write_audio(generate_audio())
    print("配乐完成")

    print("合并音视频 ...")
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [ff, "-y", "-i", TMP_VIDEO, "-i", TMP_AUDIO,
           "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", OUT_VIDEO]
    subprocess.run(cmd, check=True, capture_output=True)

    for p in (TMP_VIDEO, TMP_AUDIO):
        if os.path.exists(p):
            os.remove(p)
    print("完成: %s" % OUT_VIDEO)


if __name__ == "__main__":
    main()
