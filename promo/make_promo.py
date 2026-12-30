#!/usr/bin/env python3
"""Render bnm promo video with PIL frames piped to ffmpeg."""
import math
import os
import random
import struct
import subprocess
import wave

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "promo")
W, H, FPS, DUR = 1920, 1080, 30, 16.0
TOTAL_FRAMES = int(FPS * DUR)

# Palette (matches the website)
BG1 = (8, 9, 12)
BG2 = (12, 14, 19)
PANEL = (13, 16, 23)
PANEL2 = (17, 20, 27)
LINE = (34, 40, 54)
TEXT = (238, 241, 247)
MUTED = (154, 163, 181)
DIM = (108, 117, 137)
CORAL = (255, 90, 60)
AMBER = (255, 179, 107)
MINT = (110, 242, 176)
BLUE = (143, 181, 255)
TERM_OUT = (143, 153, 173)

FONT_SANS = "/System/Library/Fonts/SFNS.ttf"
FONT_MONO = "/System/Library/Fonts/SFNSMono.ttf"

_font_cache = {}


def font(path, size, weight=None):
    key = (path, size, weight)
    if key not in _font_cache:
        f = ImageFont.truetype(path, size)
        if weight:
            try:
                f.set_variation_by_name(weight)
            except Exception:
                pass
        _font_cache[key] = f
    return _font_cache[key]


def sans(size, weight="Regular"):
    return font(FONT_SANS, size, weight)


def mono(size, weight="Medium"):
    return font(FONT_MONO, size, weight)


def ease_out(t):
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_in_out(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def with_alpha(color, a):
    return (color[0], color[1], color[2], int(clamp(a) * 255))


def text_w(draw, text, f):
    return draw.textlength(text, font=f)


def draw_text(draw, xy, text, f, fill, anchor="la"):
    draw.text(xy, text, font=f, fill=fill, anchor=anchor)


def round_rect_layer(size, box, radius, fill, outline=None, width=1, shadow=False):
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if shadow:
        sh = Image.new("RGBA", size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        bx = box
        sd.rounded_rectangle((bx[0] + 8, bx[1] + 18, bx[2] + 8, bx[3] + 18), radius=radius, fill=(0, 0, 0, 110))
        sh = sh.filter(ImageFilter.GaussianBlur(26))
        layer = Image.alpha_composite(layer, sh)
        d = ImageDraw.Draw(layer)
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
    return layer


def make_background():
    img = Image.new("RGB", (W, H), BG1)
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        c = (
            int(BG1[0] + (BG2[0] - BG1[0]) * t),
            int(BG1[1] + (BG2[1] - BG1[1]) * t),
            int(BG1[2] + (BG2[2] - BG1[2]) * t),
        )
        d.line((0, y, W, y), fill=c)
    return img


def radial_glow(rgb, alpha, size=(1100, 760), power=2.0):
    sw, sh = 140, 100
    small = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    px = small.load()
    for y in range(sh):
        for x in range(1 if False else 0, sw):
            dx = (x - sw / 2) / (sw / 2)
            dy = (y - sh / 2) / (sh / 2)
            r = math.sqrt(dx * dx + dy * dy)
            a = max(0.0, 1.0 - r) ** power
            if a > 0:
                px[x, y] = (rgb[0], rgb[1], rgb[2], int(255 * alpha * a))
    return small.resize(size, Image.Resampling.BICUBIC)


BG = make_background()
GLOW_CORAL = radial_glow(CORAL, 0.32, (1400, 900))
GLOW_MINT = radial_glow(MINT, 0.16, (1200, 820))


def base_frame(t):
    frame = BG.copy().convert("RGBA")
    ox = int(170 + math.sin(t * 0.35) * 40)
    oy = int(-210 + math.cos(t * 0.3) * 24)
    frame.paste(GLOW_CORAL, (ox, oy), GLOW_CORAL)
    gx = int(820 + math.sin(t * 0.28 + 1.2) * 50)
    gy = int(180 + math.cos(t * 0.32) * 30)
    frame.paste(GLOW_MINT, (gx, gy), GLOW_MINT)
    return frame


def overlay_fade(frame, color, alpha):
    if alpha <= 0:
        return frame
    ov = Image.new("RGBA", (W, H), (color[0], color[1], color[2], int(clamp(alpha) * 255)))
    return Image.alpha_composite(frame, ov)


def paste_rgba(frame, layer, xy=(0, 0)):
    tmp = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    tmp.paste(layer, xy)
    return Image.alpha_composite(frame, tmp)


def draw_brand_mark(frame, x, y, size, alpha=1.0):
    layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle((x, y, x + size, y + size), radius=int(size * 0.26), fill=with_alpha(CORAL, alpha))
    f = mono(int(size * 0.38), "Bold")
    d.text((x + size / 2, y + size / 2 - size * 0.02), ">_", font=f, fill=with_alpha((20, 10, 7), alpha), anchor="mm")
    return Image.alpha_composite(frame, layer)


# Type schedule for terminal scene, local times in seconds.
TYPE_EVENTS = [
    (0.20, 0.72, "cmd", "bnm install node@22"),
    (1.32, 1.74, "cmd", "bnm pin node@22"),
    (2.08, 2.56, "cmd", 'eval "$(bnm activate zsh)"'),
    (2.76, 3.10, "cmd", "node --version"),
]

OUTPUT_LINES = [
    # (line_index, local_time, segments)
    (1, 0.82, [("Resolving node@22 → ", TERM_OUT), ("v22.14.0", MINT)]),
    (2, 1.02, [("SHA-256 verified · extracted ", TERM_OUT), ("✓", MINT)]),
    (3, 1.22, [("Default set to ", TERM_OUT), ("v22.14.0", MINT)]),
    (5, 1.86, [("Wrote ", TERM_OUT), ("volta.node", BLUE), (" = ", TERM_OUT), ("22.14.0", MINT)]),
    (9, 3.20, [("v22.14.0", MINT)]),
]

LINE_INDEX = {
    "bnm install node@22": 0,
    "bnm pin node@22": 4,
    'eval "$(bnm activate zsh)"': 7,
    "node --version": 8,
}

CLICK_TIMES = []
for s, e, _, text in TYPE_EVENTS:
    for i in range(len(text)):
        CLICK_TIMES.append(s + (e - s) * (i + 0.5) / len(text))


def draw_terminal_scene(t):
    local = t - 3.0
    frame = base_frame(t)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    # terminal panel
    tx0, ty0, tx1, ty1 = 110, 140, 1270, 940
    d.rounded_rectangle((tx0 + 6, ty0 + 18, tx1 + 6, ty1 + 18), radius=24, fill=(0, 0, 0, 105))
    layer = layer.filter(ImageFilter.GaussianBlur(22))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle((tx0, ty0, tx1, ty1), radius=24, fill=(11, 13, 19, 255), outline=(34, 40, 54, 255), width=2)
    d.rounded_rectangle((tx0 + 1, ty0 + 1, tx1 - 1, ty0 + 62), radius=24, fill=(15, 18, 26, 255))
    d.rectangle((tx0 + 2, ty0 + 40, tx1 - 2, ty0 + 62), fill=(15, 18, 26, 255))
    d.line((tx0, ty0 + 62, tx1, ty0 + 62), fill=(26, 31, 43, 255), width=1)
    dots = [((255, 95, 87), tx0 + 30), ((254, 188, 46), tx0 + 54), ((40, 200, 64), tx0 + 78)]
    for col, dx in dots:
        d.ellipse((dx, ty0 + 23, dx + 14, ty0 + 37), fill=col)
    d.text(((tx0 + tx1) // 2, ty0 + 31), "~/my-project: zsh", font=mono(20, "Medium"), fill=(124, 134, 155), anchor="mm")

    body_x = tx0 + 42
    y = ty0 + 112
    lh = 50
    f = mono(27, "Medium")

    for idx in range(10):
        cy = y + idx * lh
        # command line
        for s, e, kind, text in TYPE_EVENTS:
            li = LINE_INDEX[text]
            if li != idx:
                continue
            if local < s - 0.15:
                continue
            d.text((body_x, cy), "$", font=mono(27, "Bold"), fill=CORAL)
            typed_n = int(clamp((local - s) / (e - s)) * len(text))
            if local >= s:
                shown = text[:typed_n]
                d.text((body_x + 34, cy), shown, font=f, fill=TEXT)
                if local <= e + 0.15 or idx == 8:
                    cx = body_x + 34 + d.textlength(shown, font=f)
                    if (not shown or local <= e + 0.15) and (int(local * 2.4) % 2 == 0 or local < e):
                        d.rectangle((cx + 3, cy + 3, cx + 14, cy + 30), fill=CORAL)
        # output line
        for li, ot, segs in OUTPUT_LINES:
            if li != idx or local < ot:
                continue
            fade = clamp((local - ot) / 0.12)
            x = body_x
            for seg, col in segs:
                d.text((x, cy), seg, font=f, fill=with_alpha(col, fade))
                x += d.textlength(seg, font=f)

    # stats cards on right
    cards = [
        ("898 KB", "single binary", "bnm and volta", 0.45),
        ("1.68 ms", "added shim wall time", "direct exec hand-off", 0.95),
        ("2.1 MB", "peak manager RSS", "vs 7.5 MB Volta", 1.45),
    ]
    cx0, cx1 = 1320, 1810
    card_h, gap = 212, 28
    for i, (val, label, sub, st) in enumerate(cards):
        if local < st:
            continue
        p = ease_out((local - st) / 0.45)
        cy = 150 + i * (card_h + gap) + (1 - p) * 26
        a = p
        card = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle((cx0, cy, cx1, cy + card_h), radius=20, fill=with_alpha(PANEL2, 0.86 * a), outline=with_alpha(LINE, a), width=2)
        cd.rounded_rectangle((cx0 + 24, cy + 28, cx0 + 32, cy + 82), radius=4, fill=with_alpha(CORAL, a))
        cd.text((cx0 + 56, cy + 32), val, font=mono(56, "Bold"), fill=with_alpha(TEXT, a))
        cd.text((cx0 + 56, cy + 116), label, font=sans(25, "Medium"), fill=with_alpha(MUTED, a))
        cd.text((cx0 + 56, cy + 154), sub, font=mono(19, "Regular"), fill=with_alpha(DIM, a))
        frame = Image.alpha_composite(frame, card)

    frame = Image.alpha_composite(frame, layer)
    return frame


def draw_benchmarks_scene(t):
    local = t - 7.0
    frame = base_frame(t)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    a0 = ease_out(local / 0.45)
    d.text((130, 76), "BENCHMARKS", font=mono(21, "Bold"), fill=with_alpha(CORAL, a0))
    d.text((126, 114), "Faster and lighter than Volta and mise.", font=sans(54, "Bold"), fill=with_alpha(TEXT, a0))
    d.text((130, 190), "Same Apple M4 host, real Node 22.14.0 and 24.22.0, warm caches, 40 runs, medians.", font=sans(25, "Regular"), fill=with_alpha(MUTED, a0))

    panels = [
        {
            "x": 120,
            "title": "Added shim CPU",
            "unit": "ms",
            "rows": [("bnm", 1.14, CORAL), ("Volta", 2.32, (139, 151, 255)), ("mise", 6.79, (79, 209, 197))],
            "delay": 0.30,
        },
        {
            "x": 980,
            "title": "Peak manager RSS",
            "unit": "MB",
            "rows": [("bnm", 2.1, CORAL), ("Volta", 7.5, (139, 151, 255)), ("mise", 19.4, (79, 209, 197))],
            "delay": 0.55,
        },
    ]
    py0, ph = 280, 540
    pw = 820
    for panel in panels:
        x0 = panel["x"]
        d.rounded_rectangle((x0, py0, x0 + pw, py0 + ph), radius=22, fill=with_alpha(PANEL2, 0.90 * a0), outline=with_alpha(LINE, a0), width=2)
        d.text((x0 + 38, py0 + 38), panel["title"], font=sans(36, "Semibold"), fill=with_alpha(TEXT, a0))
        d.text((x0 + 38, py0 + 88), "lower is better", font=mono(19, "Medium"), fill=with_alpha(DIM, a0))
        max_v = max(v for _, v, _ in panel["rows"])
        for ri, (name, val, col) in enumerate(panel["rows"]):
            st = panel["delay"] + ri * 0.18
            if local < st:
                continue
            p = ease_out((local - st) / 0.85)
            row_y = py0 + 168 + ri * 112
            d.text((x0 + 38, row_y + 22), name, font=mono(28, "Bold" if name == "bnm" else "Medium"), fill=with_alpha(TEXT if name == "bnm" else MUTED, p))
            track_x, track_w = x0 + 176, 430
            d.rounded_rectangle((track_x, row_y + 8, track_x + track_w, row_y + 52), radius=10, fill=with_alpha((255, 255, 255, 14), p))
            fill_w = max(18, track_w * (val / max_v) * p)
            d.rounded_rectangle((track_x, row_y + 8, track_x + fill_w, row_y + 52), radius=10, fill=with_alpha(col, p))
            val_text = f"{val:.2f} {panel['unit']}" if panel["unit"] == "ms" else f"{val:.1f} {panel['unit']}"
            d.text((x0 + pw - 38, row_y + 22), val_text, font=mono(27, "Bold" if name == "bnm" else "Medium"), fill=with_alpha(TEXT if name == "bnm" else MUTED, p), anchor="ra")
        # panel footer
        d.line((x0 + 38, py0 + ph - 76, x0 + pw - 38, py0 + ph - 76), fill=with_alpha(LINE, a0), width=1)

    pfoot = ease_out((local - 1.15) / 0.6)
    d.text((130, 866), "Added shim wall time:", font=mono(23, "Medium"), fill=with_alpha(MUTED, pfoot))
    d.text((500, 866), "bnm 1.68 ms", font=mono(23, "Bold"), fill=with_alpha(CORAL, pfoot))
    d.text((750, 866), "·", font=mono(23, "Medium"), fill=with_alpha(DIM, pfoot))
    d.text((790, 866), "Volta 2.41 ms", font=mono(23, "Medium"), fill=with_alpha((139, 151, 255), pfoot))
    d.text((1090, 866), "·", font=mono(23, "Medium"), fill=with_alpha(DIM, pfoot))
    d.text((1130, 866), "mise 7.82 ms", font=mono(23, "Medium"), fill=with_alpha((79, 209, 197), pfoot))
    d.text((130, 920), "6× lower shim CPU than mise · 9× lower peak RSS than mise · 2× lower CPU than Volta", font=sans(24, "Medium"), fill=with_alpha(DIM, pfoot))

    frame = Image.alpha_composite(frame, layer)
    return frame


def draw_features_scene(t):
    local = t - 11.5
    frame = base_frame(t)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    a0 = ease_out(local / 0.4)
    d.text((150, 96), "FEATURES", font=mono(21, "Bold"), fill=with_alpha(CORAL, a0))
    d.text((146, 138), "A small Node.js manager with a Volta drop-in.", font=sans(58, "Bold"), fill=with_alpha(TEXT, a0))
    d.text((150, 222), "bnm leaves npm, Yarn, and pnpm alone.", font=sans(28, "Regular"), fill=with_alpha(MUTED, a0))

    tiles = [
        ("Volta-compatible pins", "Reads volta.node and follows extends chains.", 0.18),
        ("Opt-in activation", "eval per shell. No profile edits.", 0.32),
        ("Direct exec shims", "node, npm, npx, and corepack.", 0.46),
        ("Node-only volta drop-in", "Same binary. Uses VOLTA_HOME.", 0.60),
    ]
    x0s = [150, 980]
    y0s = [340, 632]
    tw, th = 790, 252
    for i, (title, desc, st) in enumerate(tiles):
        if local < st:
            continue
        p = ease_out((local - st) / 0.45)
        x = x0s[i % 2]
        y = y0s[i // 2] + (1 - p) * 24
        a = p
        d.rounded_rectangle((x, y, x + tw, y + th), radius=20, fill=with_alpha(PANEL2, 0.88 * a), outline=with_alpha(LINE, a), width=2)
        # icon chip
        d.rounded_rectangle((x + 32, y + 34, x + 82, y + 84), radius=12, fill=with_alpha((40, 22, 17), 0.95 * a), outline=with_alpha((90, 40, 30), a), width=1)
        glyphs = ["◇", "↯", "→", "⇄"]
        d.text((x + 57, y + 58), glyphs[i], font=sans(28, "Semibold"), fill=with_alpha(CORAL, a), anchor="mm")
        d.text((x + 104, y + 38), title, font=sans(34, "Semibold"), fill=with_alpha(TEXT, a))
        d.text((x + 34, y + 126), desc, font=sans(26, "Regular"), fill=with_alpha(MUTED, a))
        # small accent bar
        d.rounded_rectangle((x + 34, y + 196, x + 150, y + 202), radius=3, fill=with_alpha(CORAL, 0.55 * a))
    frame = Image.alpha_composite(frame, layer)
    return frame


def draw_end_scene(t):
    local = t - 14.0
    frame = base_frame(t)
    # brand mark and name
    p = ease_out(local / 0.45)
    a = p
    frame = draw_brand_mark(frame, 642, 250 + (1 - p) * 18, 116, a)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text((784, 306 + (1 - p) * 18), "bnm", font=sans(150, "Bold"), fill=with_alpha(TEXT, a), anchor="lm")
    # tagline
    p2 = ease_out((local - 0.12) / 0.45)
    d.text((W / 2, 468), "Manage Node.js versions.", font=sans(52, "Semibold"), fill=with_alpha(TEXT, p2), anchor="mm")
    d.text((W / 2, 532), "Volta-compatible pins · opt-in activation · 898 KB binary", font=sans(27, "Regular"), fill=with_alpha(MUTED, p2), anchor="mm")
    # command pill
    p3 = ease_out((local - 0.30) / 0.45)
    if p3 > 0:
        cmd = "git clone https://github.com/saiumesh535/bnm"
        cf = mono(29, "Medium")
        tw = d.textlength(cmd, font=cf)
        pw = tw + 96
        x0 = (W - pw) / 2
        y0 = 610
        d.rounded_rectangle((x0, y0, x0 + pw, y0 + 82), radius=18, fill=with_alpha((13, 16, 23), 0.95 * p3), outline=with_alpha((45, 53, 72), p3), width=2)
        d.text((x0 + 34, y0 + 41), "$", font=mono(29, "Bold"), fill=with_alpha(CORAL, p3), anchor="lm")
        d.text((x0 + 62, y0 + 41), cmd, font=cf, fill=with_alpha((223, 228, 239), p3), anchor="lm")
    p4 = ease_out((local - 0.52) / 0.45)
    d.text((W / 2, 790), "bnm.saiumesh.dev", font=mono(36, "Bold"), fill=with_alpha(CORAL, p4), anchor="mm")
    d.text((W / 2, 862), "macOS arm64 · written in Blood", font=mono(22, "Medium"), fill=with_alpha(DIM, p4), anchor="mm")
    frame = Image.alpha_composite(frame, layer)
    return frame


def draw_scene1(t):
    frame = base_frame(t)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    a = ease_out(t / 0.6)
    # brand mark + name
    p = ease_out(t / 0.65)
    frame = draw_brand_mark(frame, W // 2 - 230, 320 + (1 - p) * 20, 120, a)
    d.text((W // 2 - 72, 380 + (1 - p) * 20), "bnm", font=sans(170, "Bold"), fill=with_alpha(TEXT, a), anchor="lm")
    # tagline
    a2 = ease_out((t - 0.25) / 0.65)
    d.text((W / 2, 560), "Manage Node.js versions.", font=sans(60, "Semibold"), fill=with_alpha(TEXT, a2), anchor="mm")
    d.text((W / 2, 634), "Volta-compatible pins · opt-in activation · 898 KB", font=sans(30, "Regular"), fill=with_alpha(MUTED, a2), anchor="mm")
    # install pill
    a3 = ease_out((t - 0.55) / 0.6)
    if a3 > 0:
        cmd = "eval \"$(bnm activate zsh)\""
        cf = mono(31, "Medium")
        tw = d.textlength(cmd, font=cf)
        pw = tw + 104
        x0 = (W - pw) / 2
        y0 = 720
        d.rounded_rectangle((x0, y0, x0 + pw, y0 + 86), radius=18, fill=with_alpha((13, 16, 23), 0.95 * a3), outline=with_alpha((45, 53, 72), a3), width=2)
        d.text((x0 + 34, y0 + 43), "$", font=mono(31, "Bold"), fill=with_alpha(CORAL, a3), anchor="lm")
        d.text((x0 + 64, y0 + 43), cmd, font=cf, fill=with_alpha((223, 228, 239), a3), anchor="lm")
    a4 = ease_out((t - 0.85) / 0.6)
    d.text((W / 2, 890), "bnm.saiumesh.dev", font=mono(25, "Medium"), fill=with_alpha(DIM, a4), anchor="mm")
    frame = Image.alpha_composite(frame, layer)
    return frame


def make_frame(t):
    # fade from/to black at scene boundaries
    black = 0.0
    if t < 0.3:
        black = 1 - t / 0.3
    elif 2.82 <= t < 3.0:
        black = (t - 2.82) / 0.18
    elif 3.0 <= t < 3.2:
        black = 1 - (t - 3.0) / 0.2
    elif 6.82 <= t < 7.0:
        black = (t - 6.82) / 0.18
    elif 7.0 <= t < 7.2:
        black = 1 - (t - 7.0) / 0.2
    elif 11.32 <= t < 11.5:
        black = (t - 11.32) / 0.18
    elif 11.5 <= t < 11.7:
        black = 1 - (t - 11.5) / 0.2
    elif 13.82 <= t < 14.0:
        black = (t - 13.82) / 0.18
    elif 14.0 <= t < 14.18:
        black = 1 - (t - 14.0) / 0.18

    if t < 3.0:
        frame = draw_scene1(t)
    elif t < 7.0:
        frame = draw_terminal_scene(t)
    elif t < 11.5:
        frame = draw_benchmarks_scene(t)
    elif t < 14.0:
        frame = draw_features_scene(t)
    else:
        frame = draw_end_scene(t)
    if t >= 15.86:
        black = max(black, (t - 15.86) / 0.14)
    return overlay_fade(frame, (0, 0, 0), black)


def midi_freq(m):
    return 440.0 * (2.0 ** ((m - 69) / 12.0))


def make_audio(path):
    """Compose a 16 s synthwave bed: Am-F-C-G progression, bass, arp, drums."""
    sr = 48000
    n = int(sr * DUR)
    random.seed(11)
    two_pi = 2.0 * math.pi
    mix = [0.0] * n

    # Chords: Am, F, C, G (2 seconds each at 120 BPM)
    chords = [
        (45, [57, 64, 69, 72, 76]),  # A2 + A3 E4 A4 C5 E5
        (41, [53, 60, 65, 69, 72]),  # F2 + F3 C4 F4 A4 C5
        (48, [55, 60, 64, 67, 72]),  # C3 + G3 C4 E4 G4 C5
        (43, [50, 55, 59, 62, 67]),  # G2 + D3 G3 B3 D4 G4
    ]
    bar = 2.0
    bars = 8

    # warm pad with chord swells
    for bi in range(bars):
        root, notes = chords[bi % 4]
        t0 = bi * bar
        t1 = t0 + bar
        s0 = int(t0 * sr)
        s1 = min(n, int(t1 * sr))
        for i in range(s0, s1):
            t = i / sr
            local = t - t0
            attack = min(1.0, local / 0.30)
            release = min(1.0, max(0.0, (t1 - t) / 0.35))
            env = attack * release
            val = 1.2 * math.sin(two_pi * midi_freq(root) * t)
            for m in notes:
                f = midi_freq(m)
                det = 1.0 + 0.0025 * math.sin(two_pi * 0.13 * t + m)
                ph = two_pi * f * det * t
                val += math.sin(ph) + 0.28 * math.sin(2 * ph) / 2 + 0.14 * math.sin(3 * ph) / 3
            trem = 0.85 + 0.15 * math.sin(two_pi * 0.21 * t)
            mix[i] += 0.022 * env * trem * val

    # sidechain-like pulse pad envelope
    for i in range(n):
        t = i / sr
        if 3.0 <= t < 14.0:
            beat_phase = (t - 3.0) % 0.5
            duck = 0.82 + 0.18 * min(1.0, beat_phase / 0.12)
            mix[i] *= duck

    def add_note(start, dur, freq, amp, decay, wave_kind="sine", pan=0.0):
        s0 = int(start * sr)
        length = int(dur * sr)
        for j in range(length):
            idx = s0 + j
            if idx < 0 or idx >= n:
                continue
            tt = j / sr
            env = math.exp(-tt / decay) * min(1.0, tt / 0.006)
            ph = two_pi * freq * tt
            if wave_kind == "saw":
                s = math.sin(ph) + 0.45 * math.sin(2 * ph) + 0.28 * math.sin(3 * ph) + 0.16 * math.sin(4 * ph)
                s *= 0.55
            elif wave_kind == "tri":
                s = (2 / math.pi) * math.asin(math.sin(ph))
            else:
                s = math.sin(ph)
            mix[idx] += amp * env * s

    # Arpeggio (8th notes) with dotted echo
    arp = [0.0] * n
    arp_pattern = [0, 2, 4, 2, 3, 1, 4, 2]
    step = 0.25
    t = 0.25
    while t < 15.5:
        bi = int(t / bar) % 4
        notes = chords[bi][1]
        note = notes[arp_pattern[int(t / step) % len(arp_pattern)] % len(notes)] + 12
        freq = midi_freq(note)
        amp = 0.055 if t < 3.0 else 0.072
        s0 = int(t * sr)
        length = int(0.36 * sr)
        for j in range(length):
            idx = s0 + j
            if idx < 0 or idx >= n:
                continue
            tt = j / sr
            env = math.exp(-tt / 0.085) * min(1.0, tt / 0.004)
            ph = two_pi * freq * tt
            s = (2 / math.pi) * math.asin(math.sin(ph)) + 0.25 * math.sin(2 * ph)
            arp[idx] += amp * env * s
        t += step
    # echo
    for delay, gain in [(0.375, 0.34), (0.75, 0.16), (1.125, 0.08)]:
        d = int(delay * sr)
        for i in range(n - d):
            arp[i + d] += arp[i] * gain
    for i in range(n):
        mix[i] += arp[i]

    # Bass line (8th-note pulse from 3.0 s to 14.0 s)
    t = 3.0
    while t < 14.0:
        bi = int(t / bar) % 4
        root = chords[bi][0] - 12
        if root < 28:
            root += 12
        beat_in_bar = (t % bar) / 0.5
        note = root if int(beat_in_bar) % 2 == 0 else root + 7
        add_note(t, 0.30, midi_freq(note), 0.16, 0.11, "saw")
        t += 0.25

    # Kick and snare/clap
    def add_kick(start, amp=0.24):
        s0 = int(start * sr)
        length = int(0.30 * sr)
        for j in range(length):
            idx = s0 + j
            if idx < 0 or idx >= n:
                continue
            tt = j / sr
            env = math.exp(-tt * 17.0)
            ph = two_pi * (70.0 / 15.0) * (1 - math.exp(-tt * 15.0)) + 42.0 * tt
            mix[idx] += amp * env * math.sin(ph) * (1 - math.exp(-tt * 380.0))

    def add_snare(start, amp=0.12):
        s0 = int(start * sr)
        length = int(0.20 * sr)
        last = 0.0
        for j in range(length):
            idx = s0 + j
            if idx < 0 or idx >= n:
                continue
            tt = j / sr
            env = math.exp(-tt * 28.0)
            white = random.random() * 2 - 1
            hp = white - last * 0.85
            last = white
            mix[idx] += amp * env * (0.55 * hp + 0.35 * math.sin(two_pi * 170.0 * tt))

    def add_hat(start, amp=0.04):
        s0 = int(start * sr)
        length = int(0.055 * sr)
        last = 0.0
        for j in range(length):
            idx = s0 + j
            if idx < 0 or idx >= n:
                continue
            tt = j / sr
            env = math.exp(-tt * 85.0)
            white = random.random() * 2 - 1
            hp = white - last
            last = white
            mix[idx] += amp * env * hp

    # Four-on-floor groove plus claps and 16th hats
    t = 3.0
    while t < 14.0:
        add_kick(t, 0.25)
        add_kick(t + 0.25, 0.14)
        phase = (t - 3.0) % 1.0
        if abs(phase - 0.5) < 1e-6:
            add_snare(t, 0.13)
        for k in range(4):
            ht = t + k * 0.125
            if ht < 14.0:
                add_hat(ht, 0.038 if k % 2 else 0.026)
        t += 0.5

    # Intro heartbeat and final hit
    add_kick(1.0, 0.15)
    add_kick(2.0, 0.16)
    add_kick(14.0, 0.24)
    add_kick(14.5, 0.12)
    # final shimmer chord
    for m in chords[0][1]:
        add_note(14.0, 1.8, midi_freq(m + 12), 0.022, 0.85, "sine")

    # Risers into scene changes
    for ct in [2.85, 6.85, 11.35, 13.85]:
        start = ct - 0.55
        s0 = int(start * sr)
        length = int(0.62 * sr)
        for j in range(length):
            idx = s0 + j
            if idx < 0 or idx >= n:
                continue
            tt = j / sr
            p = clamp(tt / 0.55)
            env = p * p * (1.0 - clamp((tt - 0.55) / 0.07))
            sweep = 220.0 * (2.0 ** (2.2 * p))
            mix[idx] += 0.05 * env * math.sin(two_pi * sweep * tt)
            mix[idx] += 0.03 * env * (random.random() * 2 - 1)

    # Typing clicks aligned with terminal scene (+3.0 s)
    for ct in CLICK_TIMES:
        s0 = int((ct + 3.0) * sr)
        length = int(0.035 * sr)
        for j in range(length):
            idx = s0 + j
            if idx < 0 or idx >= n:
                continue
            tt = j / sr
            mix[idx] += 0.055 * math.exp(-tt * 120.0) * (random.random() * 2 - 1)

    # Terminal output chimes and benchmark reveal ticks
    for ct, f in [(0.82, 880.0), (1.86, 988.0), (3.20, 1175.0)]:
        s0 = int((ct + 3.0) * sr)
        length = int(0.22 * sr)
        for j in range(length):
            idx = s0 + j
            if idx < 0 or idx >= n:
                continue
            tt = j / sr
            mix[idx] += 0.035 * math.exp(-tt * 24.0) * math.sin(two_pi * f * tt)
    for ct, f in [(7.3, 660.0), (7.5, 880.0), (7.8, 1320.0)]:
        s0 = int(ct * sr)
        length = int(0.16 * sr)
        for j in range(length):
            idx = s0 + j
            if idx < 0 or idx >= n:
                continue
            tt = j / sr
            mix[idx] += 0.03 * math.exp(-tt * 30.0) * math.sin(two_pi * f * tt)

    # Master: gentle saturation, normalize, fade edges
    peak = max(1e-9, max(abs(s) for s in mix))
    norm = 1.0 / peak
    pcm = bytearray()
    for i, s in enumerate(mix):
        v = s * norm
        v = math.tanh(v * 1.25) / math.tanh(1.25)
        fade = min(1.0, i / (sr * 0.25), (n - i) / (sr * 0.35))
        v = v * 0.86 * fade
        pcm += struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(bytes(pcm))


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    audio_path = os.path.join(OUT_DIR, "audio.wav")
    out_path = os.path.join(OUT_DIR, "bnm-promo.mp4")
    print("Rendering audio...")
    make_audio(audio_path)
    print("Rendering frames...")
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", audio_path,
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest",
        "-movflags", "+faststart",
        out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(TOTAL_FRAMES):
        t = i / FPS
        frame = make_frame(t).convert("RGB")
        proc.stdin.write(frame.tobytes())
        if i % 30 == 0:
            print(f"  frame {i}/{TOTAL_FRAMES}", flush=True)
    proc.stdin.close()
    code = proc.wait()
    if code != 0:
        raise SystemExit(f"ffmpeg failed with {code}")
    try:
        os.remove(audio_path)
    except OSError:
        pass
    print("Wrote", out_path)


if __name__ == "__main__":
    main()
