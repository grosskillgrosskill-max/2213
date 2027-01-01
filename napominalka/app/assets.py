# -*- coding: utf-8 -*-
"""Фирменные элементы интерфейса: глянцевые кнопки, метки, иконки, хром окон.

Каждый ассет — маленькая PNG-картинка, нарисованная модулем gfx попиксельно:
гладкие края, градиенты, мягкие свечения. Ассеты кэшируются на диск и
кладутся рядом с программой при сборке, поэтому интерфейс рисуется быстро
даже на слабых компьютерах.
"""
import os

import gfx
from gfx import Raster, mix, parse, with_alpha

# ---------------------------------------------------------------- палитры

ORBS = {
    "green": {"stops": [(0.00, "#C9F6C4"), (0.26, "#8ADD84"),
                        (0.52, "#54C458"), (0.78, "#2F9E33"),
                        (1.00, "#1E7023")],
              "ring": "#1C6B21", "glow": "#58CC5C", "icon": "check"},
    "red":   {"stops": [(0.00, "#FFD2CB"), (0.26, "#F98874"),
                        (0.52, "#E85648"), (0.78, "#C6281A"),
                        (1.00, "#8F1408")],
              "ring": "#8C1308", "glow": "#EE5A4C", "icon": "cross"},
    "blue":  {"stops": [(0.00, "#D6EBFA"), (0.26, "#8CC2EA"),
                        (0.52, "#4E9AD8"), (0.78, "#2E77BB"),
                        (1.00, "#1F5387")],
              "ring": "#1E4E77", "glow": "#5B9BD5", "icon": "snooze"},
    "gray":  {"stops": [(0.00, "#EDF2F7"), (0.26, "#C3D0DC"),
                        (0.52, "#A3B6C7"), (0.78, "#8CA0B2"),
                        (1.00, "#6D8296")],
              "ring": "#5C7080", "glow": "#96A6B4", "icon": None},
    "amber": {"stops": [(0.00, "#FFF0BE"), (0.26, "#FBD468"),
                        (0.52, "#EFB637"), (0.78, "#D8A712"),
                        (1.00, "#A87E06")],
              "ring": "#96720A", "glow": "#F0C419", "icon": "snooze"},
}

DOTS = {
    "low":    {"light": "#9FF09B", "mid": "#45C245", "dark": "#2F8F2F",
               "rim": "#256F25", "off": "#BFE8BE", "offline": "#A8D4A7"},
    "medium": {"light": "#FFE9A1", "mid": "#F5CF35", "dark": "#D8A712",
               "rim": "#A87F06", "off": "#F7E9B8", "offline": "#EBD59A"},
    "high":   {"light": "#FF9D92", "mid": "#E8443A", "dark": "#C22418",
               "rim": "#98180C", "off": "#F2C4BE", "offline": "#E2A9A4"},
}

TAG_PALETTE = (
    ("#2E77BB", "#1D5FA8"), ("#0E9488", "#0B6F66"), ("#2FA34C", "#237C38"),
    ("#7A9E2E", "#5E7C20"), ("#E8A400", "#B07C00"), ("#E86A1E", "#B34F12"),
    ("#D64541", "#A82F2C"), ("#D6458A", "#A82F66"), ("#8A56C9", "#6A3FA0"),
    ("#5B7286", "#435466"), ("#3E8ED6", "#2C6AA8"), ("#C2571B", "#944012"),
)

BORDER = "#5E86AC"          # рамка Aero-окон
MAGENTA = "#FF00FE"         # прозрачный цвет для скругления окон


def tag_colors(name):
    base, dark = TAG_PALETTE[sum(ord(c) for c in name) % len(TAG_PALETTE)]
    return base, dark


def outside_color():
    """Цвет «прозрачных» зон: под Windows совпадает с transparentcolor."""
    if os.name == "nt":
        return MAGENTA
    return "#D8E4EF"


# ---------------------------------------------------------------- строители

def glossy_dot(priority, state, size=18):
    """Точка приоритета: тусклая / при наведении / выбранная с ореолом."""
    spec = DOTS[priority]
    r = Raster(size, size)
    c = (size - 1) / 2.0
    rad = c - 0.5
    if state == "on":
        # мягкий ореол свечения
        r.circle(c, c, rad + 2.4, lambda x, y: (0, 0, 0, 0),
                ring=with_alpha(spec["mid"], 80), ring_w=4.4)
        stops = [(0.0, parse(spec["light"])),
                 (0.38, mix(parse(spec["light"]), parse(spec["mid"]), 0.55)),
                 (0.70, parse(spec["mid"])), (1.0, parse(spec["dark"]))]
        fx, fy = c - rad * 0.30, c - rad * 0.32

        def color_fn(x, y):
            t = (((x - fx) ** 2 + (y - fy) ** 2) ** 0.5) / (rad * 1.05)
            return gfx.gradient_at(stops, t)
        r.circle(c, c, rad, color_fn, ring=spec["rim"], ring_w=1.2)
        _specular(r, c - rad * 0.24, c - rad * 0.40, rad * 0.62, rad * 0.46,
                  110)
    elif state == "hover":
        r.circle(c, c, rad + 1.5, lambda x, y: (0, 0, 0, 0),
                 ring=with_alpha(spec["mid"], 100), ring_w=2.8)
        r.circle(c, c, rad,
                 lambda x, y: mix(parse(spec["off"]), parse(spec["mid"]), 0.62),
                 ring=spec["rim"], ring_w=1.1)
        _specular(r, c - rad * 0.24, c - rad * 0.40, rad * 0.58, rad * 0.42,
                  60)
    else:
        r.circle(c, c, rad,
                 lambda x, y: parse(spec["offline"]),
                 ring=mix(parse(spec["rim"]), parse(spec["offline"]), 0.45),
                 ring_w=1.1)
        _specular(r, c - rad * 0.22, c - rad * 0.35, rad * 0.55, rad * 0.38,
                  45)
    return r


def _specular(r, cx, cy, rx, ry, alpha):
    """Мягкий блик-эллипс (как блеск на пластике)."""
    for y in range(max(0, int(cy - ry) - 1), min(r.h, int(cy + ry) + 2)):
        for x in range(max(0, int(cx - rx) - 1), min(r.w, int(cx + rx) + 2)):
            d = (((x + 0.5 - cx) / max(rx, 1e-6)) ** 2
                 + ((y + 0.5 - cy) / max(ry, 1e-6)) ** 2) ** 0.5
            if d < 1.0:
                a = round(alpha * (1.0 - d) ** 1.7)
                if a:
                    r.tint(x, y, 1.0, (255, 255, 255, a))


def glossy_orb(kind, state, size=26, icon=None):
    """Шар-кнопка (галочка/крестик/перенос/плюс) в духе макета.

    Градиент — плавный, из пяти стопов, без резких границ; верхний
    блик мягкий и узкий, чтобы не «засвечивать» цвет и иконку.
    Параметр icon перекрывает значок из справочника ORBS — так кнопки
    с разным назначением получают и разные значки.
    """
    spec = ORBS[kind]
    icon_name = icon or spec["icon"]
    pad = 2.6 if state == "armed" else (1.8 if state == "hover" else 1.2)
    r = Raster(size, size)
    c = (size - 1) / 2.0
    rad = (size - 1) / 2.0 - pad
    if state in ("hover", "armed"):
        glow_a = 110 if state == "hover" else 160
        r.circle(c, c, rad + 2.0, lambda x, y: (0, 0, 0, 0),
                 ring=with_alpha(spec["glow"], glow_a), ring_w=4.0)
    stops = [(p, parse(col)) for p, col in spec["stops"]]
    fx, fy = c - rad * 0.32, c - rad * 0.36

    def color_fn(x, y):
        t = (((x - fx) ** 2 + (y - fy) ** 2) ** 0.5) / (rad * 1.02)
        return gfx.gradient_at(stops, t)
    r.circle(c, c, rad, color_fn, ring=spec["ring"], ring_w=1.15)
    if state == "armed":
        r.annulus(c, c, rad + 2.6, rad + 0.8, (255, 255, 255, 245))
    # мягкий блик верхней трети — плавно сходит на нет, без шва
    for y in range(size):
        t = (y - (c - rad)) / max(1.0, rad * 1.30)
        if t >= 1.0:
            continue
        a = round(66 * (1 - t) ** 2.0)
        if a <= 0:
            continue
        for x in range(size):
            d = (((x + 0.5 - c) / rad) ** 2 + ((y + 0.5 - c) / rad) ** 2) \
                ** 0.5
            cov = gfx._clamp(0.5 - (d - 1.0) * 6)
            if cov > 0:
                r.tint(x, y, cov, (255, 255, 255, a))
    _specular(r, c - rad * 0.34, c - rad * 0.40, rad * 0.52, rad * 0.40,
              74 if state != "normal" else 58)
    if icon_name:
        # Значок заметно меньше круга: между белой фигурой и кольцом
        # остаётся чистый зазор, картинка не касается контура шара.
        inset = pad + 2.4
        icon_side = max(8, int(round(size - 2.0 * inset)))
        # толщину линий пересчитываем так, чтобы после уменьшения
        # галочка/крестик остались такими же «мясистыми», как раньше
        line_px = 2.0 if size >= 26 else 1.75
        stroke = line_px / (1.6 * (icon_side / 24.0))
        icon_raster = draw_icon(icon_name, icon_side, "#FFFFFF",
                                 shadow=(0, 0.55, 80), stroke=stroke)
        r.blit(icon_raster, (size - icon_raster.w) // 2,
               (size - icon_raster.h) // 2)
    return r


def draw_icon(name, size, color, shadow=None, stroke=1.0):
    """Векторная иконка (линии со скруглёнными концами), вид 24x24."""
    size = max(8, int(size))
    scale = size / 24.0
    r = Raster(size, size)

    def cap(x1, y1, x2, y2, halfw):
        if shadow:
            dx, dy, da = shadow
            r.capsule((x1 + dx) * scale, (y1 + dy) * scale,
                      (x2 + dx) * scale, (y2 + dy) * scale,
                      halfw * scale * stroke, (23, 42, 63, da))
        r.capsule(x1 * scale, y1 * scale, x2 * scale, y2 * scale,
                  halfw * scale * stroke, parse(color))

    def ring(cx, cy, r_out, r_in, a0=0.0, a1=360.0):
        if shadow:
            dx, dy, da = shadow
            r.annulus((cx + dx) * scale, (cy + dy) * scale, r_out * scale,
                      r_in * scale, (23, 42, 63, da), a0, a1)
        r.annulus(cx * scale, cy * scale, r_out * scale, r_in * scale,
                  parse(color), a0, a1)

    def outline(x1, y1, x2, y2, radius, halfw=0.9):
        rr = Raster(size, size)
        if shadow:
            dx, dy, da = shadow
            rr.round_rect((x1 + dx) * scale, (y1 + dy) * scale,
                          (x2 + dx) * scale, (y2 + dy) * scale, radius * scale,
                          lambda x, y: (0, 0, 0, 0),
                          border=(23, 42, 63, da), border_w=halfw * 2 * scale)
            r.overlay(rr)
        rr = Raster(size, size)
        rr.round_rect(x1 * scale, y1 * scale, x2 * scale, y2 * scale,
                      radius * scale, lambda x, y: (0, 0, 0, 0),
                      border=parse(color), border_w=halfw * 2 * scale)
        r.overlay(rr)

    if name == "check":
        cap(4.8, 15.6, 9.3, 20.2, 1.6)
        cap(9.3, 20.2, 19.4, 6.6, 1.6)
    elif name in ("cross", "close"):
        cap(6.4, 6.4, 17.6, 17.6, 1.55)
        cap(17.6, 6.4, 6.4, 17.6, 1.55)
    elif name == "plus":
        cap(12, 5.0, 12, 19.0, 1.3)
        cap(5.0, 12, 19.0, 12, 1.3)
    elif name == "minus":
        cap(5.2, 12, 18.8, 12, 1.3)
    elif name == "chevron_right":
        cap(8.8, 5.4, 15.6, 12.0, 1.4)
        cap(15.6, 12.0, 8.8, 18.6, 1.4)
    elif name == "chevron_left":
        cap(15.2, 5.4, 8.4, 12.0, 1.4)
        cap(8.4, 12.0, 15.2, 18.6, 1.4)
    elif name == "chevrons_right":
        cap(5.4, 5.6, 11.6, 12.0, 1.3)
        cap(11.6, 12.0, 5.4, 18.4, 1.3)
        cap(12.4, 5.6, 18.6, 12.0, 1.3)
        cap(18.6, 12.0, 12.4, 18.4, 1.3)
    elif name == "chevrons_left":
        cap(18.6, 5.6, 12.4, 12.0, 1.3)
        cap(12.4, 12.0, 18.6, 18.4, 1.3)
        cap(11.6, 5.6, 5.4, 12.0, 1.3)
        cap(5.4, 12.0, 11.6, 18.4, 1.3)
    elif name == "gear":
        import math
        ring(12, 12.3, 7.2, 4.4)
        for k in range(8):
            ang = math.radians(k * 45)
            cap(12 + 6.2 * math.cos(ang), 12.3 + 6.2 * math.sin(ang),
                12 + 8.9 * math.cos(ang), 12.3 + 8.9 * math.sin(ang), 1.75)
    elif name == "clock":
        ring(12, 12, 9.4, 6.2)
        cap(12, 12, 12, 6.6, 1.4)
        cap(12, 12, 15.8, 14.2, 1.4)
    elif name == "snooze":
        ring(12, 12, 9.4, 6.2)
        cap(12, 12, 12, 6.7, 1.4)
        cap(12, 12, 15.5, 14.3, 1.4)
    elif name == "undo":
        import math
        cx0, cy0, rr = 12.0, 12.0, 8.8
        ring(cx0, cy0, rr, rr - 2.4, a0=130.0, a1=420.0)
        theta = math.radians(60)
        px = cx0 + rr * math.cos(theta)
        py = cy0 + rr * math.sin(theta)
        tx, ty = -math.sin(theta), math.cos(theta)
        nx, ny = math.cos(theta), math.sin(theta)
        apex = (px + tx * 4.6, py + ty * 4.6)
        b1 = (px - tx * 3.0 + nx * 3.2, py - ty * 3.0 + ny * 3.2)
        b2 = (px - tx * 3.0 - nx * 3.2, py - ty * 3.0 - ny * 3.2)
        cap(apex[0], apex[1], b1[0], b1[1], 1.7)
        cap(apex[0], apex[1], b2[0], b2[1], 1.7)
        cap(b1[0], b1[1], b2[0], b2[1], 1.7)
    elif name == "search":
        ring(10.4, 10.4, 8.5, 5.5)
        cap(15.4, 15.4, 20.0, 20.0, 1.75)
    elif name == "bell":
        ring(12, 11.0, 7.0, 4.8, a0=180.0, a1=360.0)
        cap(4.9, 11.2, 4.2, 15.4, 1.25)
        cap(19.1, 11.2, 19.8, 15.4, 1.25)
        cap(2.9, 16.2, 21.1, 16.2, 1.3)
        cap(10.5, 18.8, 13.5, 18.8, 1.2)
    elif name == "calendar":
        outline(3.6, 6.4, 20.4, 21.2, 3.0, halfw=0.9)
        cap(8.2, 3.4, 8.2, 8.0, 1.1)
        cap(15.8, 3.4, 15.8, 8.0, 1.1)
        cap(3.6, 11.0, 20.4, 11.0, 1.0)
        cap(8.0, 15.4, 8.0, 15.4, 1.3)
        cap(12.0, 15.4, 12.0, 15.4, 1.3)
        cap(16.0, 15.4, 16.0, 15.4, 1.3)
    elif name == "hash":
        cap(9.6, 4.4, 7.6, 19.6, 1.1)
        cap(16.8, 4.4, 14.8, 19.6, 1.1)
        cap(4.8, 9.2, 19.6, 9.2, 1.1)
        cap(4.6, 15.0, 19.8, 15.0, 1.1)
    elif name == "trash":
        outline(6.6, 9.0, 17.4, 21.4, 2.4, halfw=0.95)
        cap(3.6, 6.6, 20.4, 6.6, 1.2)
        ring(12, 6.2, 3.4, 1.2, a0=180.0, a1=360.0)
        cap(10.6, 12.0, 10.6, 18.2, 0.9)
        cap(13.4, 12.0, 13.4, 18.2, 0.9)
    elif name == "pin":
        cap(12, 13.6, 12, 20.8, 1.2)
        ring(12, 9.6, 5.6, 3.5)
    elif name == "copy":
        # «два листа со смещением» — значок копирования с форумов:
        # задний лист сверху-справа, передний снизу-слева
        outline(10.4, 3.4, 20.6, 13.6, 2.2, halfw=1.0)
        outline(3.4, 10.4, 13.6, 20.6, 2.2, halfw=1.0)
    elif name == "power":
        # «выход из программы»: кольцо с разрывом сверху и вертикальная
        # ножка — как кнопка питания на корпусе прибора
        ring(12, 12.6, 7.8, 5.2, a0=300.0, a1=240.0)
        cap(12, 3.2, 12, 10.6, 1.35)
    elif name == "eye":
        # «глаза» — отслеживание изменений встречи: широкий миндальный
        # контур из двух дуг-век, сходящихся у острых уголков, и зрачок.
        # Верхнее веко — дуга окружности с центром ниже, нижнее — выше
        ring(12, 18.12, 11.6, 9.8, a0=214.8, a1=325.2)
        ring(12, 5.88, 11.6, 9.8, a0=34.8, a1=145.2)
        r.circle(12 * scale, 12 * scale, 2.2 * scale,
                 lambda _x, _y: parse(color))
    elif name == "eye_off":
        # перечёркнутый глаз — отслеживание снято
        ring(12, 18.12, 11.6, 9.8, a0=214.8, a1=325.2)
        ring(12, 5.88, 11.6, 9.8, a0=34.8, a1=145.2)
        r.circle(12 * scale, 12 * scale, 2.2 * scale,
                 lambda _x, _y: parse(color))
        cap(4.2, 19.8, 19.8, 4.2, 1.3)
    return r


def pill(width, height, style, state="normal"):
    """Скруглённая «таблетка»: выбранная метка времени, чип, вкладка.

    Градиенты плавные, многостоповые — цвет перетекает без швов,
    как вечернее небо. У выбранной метки нет яркого блика поверх
    текста: только лёгкая подсветка верхних трёх-четырёх пикселей.
    """
    width, height = int(width), int(height)
    r = Raster(width, height)
    radius = max(2.0, height / 2.0)
    if style == "accent":
        sets = {"normal": [(0.0, "#5FABE8"), (0.34, "#4798DC"),
                           (0.68, "#3585CB"), (1.0, "#2B74B4")],
                "hover":   [(0.0, "#74B8EF"), (0.34, "#58A6E3"),
                            (0.68, "#4292D6"), (1.0, "#3483C4")]}
        stops = [(p, parse(c)) for p, c in
                 sets.get(state, sets["normal"])]
        r.round_rect(0.5, 0.5, width - 0.5, height - 0.5, radius,
                     lambda x, y: gfx.gradient_at(stops, y / height),
                     border="#2A67A0")
        # едва заметная подсветка у верхнего края — плавно гаснет
        for y in range(min(4, height)):
            t = y / max(1, min(4, height))
            a = round(30 * (1 - t) ** 1.6)
            if a:
                for x in range(width):
                    d = _rr_dist(x, y, 1.2, 1.4, width - 1.2, height - 1.4,
                                 radius)
                    if d < 0:
                        r.tint(x, y, 1.0, (255, 255, 255, a))
    elif style == "soft":
        fills = {"normal": ("#F2F8FD", "#E8F2FB", "#DCEAF8"),
                 "hover": ("#F7FBFE", "#E3F1FB", "#CCE4F8"),
                 "selected": ("#E7F2FB", "#D2E7F8", "#BEDCF5")}
        top, middle, bottom = fills.get(state, fills["normal"])
        r.round_rect(0.5, 0.5, width - 0.5, height - 0.5, radius,
                     lambda x, y: gfx.gradient_at(
                         [(0, parse(top)), (0.55, parse(middle)),
                          (1, parse(bottom))], y / height),
                     border="#9FC0DC")
        for y in range(min(3, height)):
            a = round(50 * (1 - y / max(1, min(3, height))) ** 1.5)
            if a:
                for x in range(width):
                    d = _rr_dist(x, y, 1.2, 1.4, width - 1.2, height - 1.4,
                                 radius)
                    if d < 0:
                        r.tint(x, y, 1.0, (255, 255, 255, a))
    elif style == "white":
        fills = {"normal": ("#FFFFFF", "#F6FAFD", "#EEF5FB"),
                 "hover": ("#FFFFFF", "#F3F9FE", "#E4F0FA"),
                 "selected": ("#FFFFFF", "#FAFCFE", "#F5FAFE")}
        top, middle, bottom = fills.get(state, fills["normal"])
        r.round_rect(0.5, 0.5, width - 0.5, height - 0.5, radius,
                     lambda x, y: gfx.gradient_at(
                         [(0, parse(top)), (0.55, parse(middle)),
                          (1, parse(bottom))], y / height),
                     border="#AFCCe6".upper())
        for y in range(min(3, height)):
            a = round(60 * (1 - y / max(1, min(3, height))) ** 1.5)
            if a:
                for x in range(width):
                    d = _rr_dist(x, y, 1.2, 1.4, width - 1.2, height - 1.4,
                                 radius)
                    if d < 0:
                        r.tint(x, y, 1.0, (255, 255, 255, a))
    return r


def _rr_dist(px, py, x1, y1, x2, y2, radius):
    qx = x1 + radius if px < x1 + radius else (x2 - radius if px > x2 - radius
                                               else px)
    qy = y1 + radius if py < y1 + radius else (y2 - radius if py > y2 - radius
                                               else py)
    return ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5 - radius


def tag_pill(width, height, name, state="normal"):
    """Цветная метка тега — плавный градиент, лёгкий блик."""
    base, dark = tag_colors(name)
    light = mix(parse(base), (255, 255, 255), 0.80 if state == "normal"
                else 0.60)
    r = Raster(width, height)
    radius = height / 2.0
    middle = mix(light, parse(base), 0.24)
    stops = [(0, light), (0.55, middle), (1, mix(light, parse(base), 0.45))]
    r.round_rect(0.5, 0.5, width - 0.5, height - 0.5, radius,
                 lambda x, y: gfx.gradient_at(stops, y / height),
                 border=mix(parse(dark), light, 0.30))
    for y in range(min(3, height)):
        a = round(55 * (1 - y / max(1, min(3, height))) ** 1.5)
        if a:
            for x in range(width):
                d = _rr_dist(x, y, 1.0, 1.6, width - 1.0, height - 1.4, radius)
                if d < 0:
                    r.tint(x, y, 1.0, (255, 255, 255, a))
    return r


def tab_bg(width, height, state):
    """Фон вкладки-«папки»: скруглены только верхние углы."""
    width, height = int(width), int(height)
    extra = 5
    r = Raster(width, height + extra)
    sets = {"normal": ("#F2F8FD", "#E8F1FA", "#DCE9F8", "#B7CFE8"),
            "hover": ("#F8FCFE", "#EDF5FC", "#E0EFFA", "#A9C4DE"),
            "active": ("#FFFFFF", "#F9FCFE", "#F2F8FD", "#AFCCe6".upper())}
    top, upper, lower, border = sets.get(state, sets["normal"])
    stops = [(0, parse(top)), (0.5, parse(upper)),
             (1, parse(lower))]
    r.round_rect(0.5, 0.5, width - 0.5, height + extra, 7.0,
                 lambda x, y: gfx.gradient_at(
                     stops, y / max(1, height + extra - 1)),
                 border=border)
    if state == "active":
        # лёгкая полоска света у верхнего края активной вкладки
        for y in range(1, min(4, height)):
            a = round(90 * (1 - (y - 1) / 3.0) ** 1.5)
            if a:
                for x in range(width):
                    d = _rr_dist(x, y, 1.5, 1.2, width - 1.5,
                                 height + extra, 7.0)
                    if d < 0:
                        r.tint(x, y, 1.0, (255, 255, 255, a))
    cropped = Raster(width, height)
    cropped.buf = [row[:] for row in r.buf[:height]]
    return cropped


def flat_hover(size):
    """Подсветка плоской иконки: мягкий скруглённый квадрат."""
    r = Raster(size, size)
    r.round_rect(1.0, 1.0, size - 1.0, size - 1.0, 5.0,
                 lambda x, y: (255, 255, 255, 82))
    r.round_rect(1.0, 1.0, size - 1.0, size - 1.0, 5.0,
                 lambda x, y: (0, 0, 0, 0), border=(31, 58, 91, 60))
    return r


def vista_button(width, height, state, primary=False):
    """Кнопка настроек в духе Windows Vista — с плавным градиентом."""
    width, height = int(width), int(height)
    r = Raster(width, height)
    if primary:
        sets = {"normal": [(0, "#7CBCED"), (0.5, "#4797D9"), (1, "#2E77BB")],
                "hover": [(0, "#8FC8F2"), (0.5, "#58A6E3"), (1, "#3483C4")],
                "pressed": [(0, "#6FB5E4"), (0.5, "#4386C1"), (1, "#2A6DA9")]}
        border = "#265D8F"
    else:
        sets = {"normal": [(0, "#FAFCFF"), (0.5, "#E6F0FA"), (1, "#C3DCEF")],
                "hover": [(0, "#FDFEFF"), (0.5, "#EBF5FD"), (1, "#C9E3F7")],
                "pressed": [(0, "#DCE9F6"), (0.5, "#C7DAEC"), (1, "#A3BFD8")]}
        border = "#7295B8"
    stops = [(p, parse(c)) for p, c in sets.get(state, sets["normal"])]
    r.round_rect(0.5, 0.5, width - 0.5, height - 0.5, 4.0,
                 lambda x, y: gfx.gradient_at(stops, y / height),
                 border=border)
    for y in range(min(3, height)):
        a = round(72 * (1 - y / max(1, min(3, height))) ** 1.6)
        if a:
            for x in range(width):
                d = _rr_dist(x, y, 1.8, 1.5, width - 1.8, height - 0.5, 4.0)
                if d < 0:
                    r.tint(x, y, 1.0, (255, 255, 255,
                                       a if state != "pressed" else int(a * 0.45)))
    if state == "pressed":
        for y in range(max(0, height - 3), height - 1):
            for x in range(width):
                d = _rr_dist(x, y, 0.5, height - 3.4, width - 0.5,
                             height - 0.5, 3.0)
                if d < 0:
                    r.tint(x, y, 1.0, (31, 58, 91, 46))
    return r


def header_strip(width, height, kind="panel"):
    """Полоса заголовка окна со светлым градиентом Aero.

    Светлая гамма согласована с тёмными иконками шапки (стиль Vista:
    тёмные значки на стекле) и фоном кнопок glass_top — квадраты
    кнопок не выделяются на полосе.
    """
    width, height = int(width), int(height)
    r = Raster(width, height)
    if kind == "overdue":
        stops = [(0, "#FDF6F4"), (0.38, "#F9E9E4"), (0.74, "#F5DBD3"),
                 (1, "#F1D0C5")]
        line = "#DFA694"
    else:
        stops = [(0, "#F2F9FE"), (0.38, "#E9F3FC"), (0.74, "#DEEDFA"),
                 (1, "#D3E7F8")]
        line = "#AECCE6"
    full = [(p, parse(c)) for p, c in stops]
    for y in range(height):
        c = gfx.gradient_at(full, y / max(1, height - 1))
        for x in range(width):
            r.buf[y][x][0], r.buf[y][x][1], r.buf[y][x][2], r.buf[y][x][3] = \
                c[0], c[1], c[2], 255
    r.fill(line, 0, height - 1)
    for x in range(width):
        r.tint(x, 0, 0.8, (255, 255, 255, 150))
    return r


def body_strip(width, height, top="#F6FBFF", bottom="#E7F1FB"):
    """Фон средней части окна (лёгкий плавный градиент)."""
    width, height = int(width), int(height)
    r = Raster(width, height)
    top_c, bottom_c = parse(top), parse(bottom)
    middle = mix(top_c, bottom_c, 0.5)
    r.vgrad([(0, top_c), (0.5, middle), (1, bottom_c)])
    return r


def footer_strip(width, height):
    width, height = int(width), int(height)
    r = Raster(width, height)
    top_c, bottom_c = parse("#E7F2FC"), parse("#CFE4F6")
    middle = mix(top_c, bottom_c, 0.5)
    r.vgrad([(0, top_c), (0.5, middle), (1, bottom_c)])
    r.fill("#A8C8E4", 0, 0)
    return r


def corner(size, where, border, inner_color):
    """Уголок окна: снаружи «прозрачный» цвет, кайма, внутри — заливка."""
    r = Raster(size, size)
    r.fill(outside_color())
    rad = size - 1.0
    centers = {"tl": (rad + 0.5, rad + 0.5), "tr": (-0.5, rad + 0.5),
               "bl": (rad + 0.5, -0.5), "br": (-0.5, -0.5)}
    cx, cy = centers[where]
    inner = parse(inner_color)
    b = parse(border)
    for y in range(size):
        for x in range(size):
            d = ((x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2) ** 0.5 - rad
            cov = gfx._clamp(0.5 - d)
            if cov > 0:
                r.blend(x, y, cov, inner)
            ring_c = gfx._clamp(0.5 - abs(d + 0.5))
            if ring_c > 0:
                r.blend(x, y, ring_c, b)
    return r


def brow_strip(width, height, state):
    """Бровка у края экрана: стеклянная полоска с ручкой-шевроном."""
    width, height = int(width), int(height)
    r = Raster(width, height)
    if state == "hover":
        stops = [(0, "#EAF5FF"), (0.55, "#C3E1F8"), (1, "#96C2EC")]
        edge = "#FFFFFF"
        icon_color = "#0C477F"
    else:
        stops = [(0, "#F2F9FE"), (0.55, "#CFE6F8"), (1, "#A6CBEF")]
        edge = "#E9F3FB"
        icon_color = "#2E77BB"
    r.vgrad([(p, parse(c)) for p, c in stops])
    out = parse(outside_color())
    rad = 7.0
    # кайма контура
    for y in range(height):
        for x in range(width):
            if x == width - 1 or y == 0 or y == height - 1:
                r.blend(x, y, 0.9, parse(edge))
    # вырез левых углов
    for y in range(height):
        for x in range(min(9, width)):
            cut = 0.0
            if y < rad:
                d = ((x + 0.5 - rad) ** 2 + (y + 0.5 - rad) ** 2) ** 0.5 - rad
                cut = max(cut, gfx._clamp(0.5 + d))
            if y >= height - rad:
                d = ((x + 0.5 - rad) ** 2
                     + (y + 0.5 - (height - rad)) ** 2) ** 0.5 - rad
                cut = max(cut, gfx._clamp(0.5 + d))
            if cut > 0:
                px = r.buf[y][x]
                px[3] = round(px[3] * (1 - cut))
                if cut > 0.99:
                    px[0], px[1], px[2] = out[0], out[1], out[2]
    # дуга каймы у скруглений
    for y in range(height):
        for x in range(min(9, width)):
            if y < rad:
                d = ((x + 0.5 - rad) ** 2 + (y + 0.5 - rad) ** 2) ** 0.5 - rad
                ring_c = gfx._clamp(0.5 - abs(d + 0.5))
                if ring_c > 0 and d > -1.6:
                    r.blend(x, y, ring_c, parse(edge))
            if y >= height - rad:
                d = ((x + 0.5 - rad) ** 2
                     + (y + 0.5 - (height - rad)) ** 2) ** 0.5 - rad
                ring_c = gfx._clamp(0.5 - abs(d + 0.5))
                if ring_c > 0 and d > -1.6:
                    r.blend(x, y, ring_c, parse(edge))
    # шеврон-ручка
    icon = draw_icon("chevrons_left", 12, icon_color)
    r.blit(icon, (width - icon.w) // 2 - 1, (height - icon.h) // 2)
    # мягкий блик
    for y in range(height):
        t = 1.0 - abs(y - height / 2) / (height / 2)
        a = round(110 * t ** 2)
        if a:
            r.tint(1, y, 0.85, (255, 255, 255, a))
    return r


# ---------------------------------------------------------------- кэш

class Assets:
    """Кэш картинок: сначала папка ассетов, затем кэш данных, затем рендер."""

    def __init__(self, root, bundled_dir, cache_dir):
        self.root = root
        self.bundled = bundled_dir
        self.cache = cache_dir
        self.mem = {}
        os.makedirs(cache_dir, exist_ok=True)

    def image(self, key, builder):
        img = self.mem.get(key)
        if img is not None:
            return img
        path = None
        if self.bundled:
            alt = os.path.join(self.bundled, key + ".png")
            if os.path.isfile(alt):
                path = alt
        if path is None:
            path = os.path.join(self.cache, key + ".png")
            if not os.path.isfile(path):
                raster = builder()
                raster.png(path)
        import tkinter
        img = tkinter.PhotoImage(master=self.root, file=path)
        self.mem[key] = img
        return img

    def preload(self, jobs):
        for key, builder in jobs:
            self.image(key, builder)
