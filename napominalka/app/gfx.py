# -*- coding: utf-8 -*-
"""Растеризатор элементов интерфейса: гладкие градиенты без внешних библиотек.

Всё рисование выполняется на уровне пикселей в чистом Python: coverage-
функции дают аналитическое сглаживание краёв (никаких «лесенок»), затем
изображение кодируется в PNG силами стандартного модуля zlib. Готовые
картинки кэшируются на диск, поэтому первый запуск рисует ассеты один раз,
а дальше они подгружаются мгновенно.
"""
import os
import struct
import zlib

# ---------------------------------------------------------------- цвета

def parse(color):
    """'#RRGGBB' или (r, g, b[, a]) -> (r, g, b, a)."""
    if isinstance(color, str):
        color = color.strip().lstrip("#")
        r, g, b = int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)
        a = int(color[6:8], 16) if len(color) >= 8 else 255
        return (r, g, b, a)
    color = tuple(int(c) for c in color)
    if len(color) == 3:
        return color + (255,)
    return color


def hex4(color):
    """(r, g, b, a) -> '#RRGGBBAA' / '#RRGGBB'."""
    r, g, b, a = color
    if a >= 255:
        return "#{0:02X}{1:02X}{2:02X}".format(r, g, b)
    return "#{0:02X}{1:02X}{2:02X}{3:02X}".format(r, g, b, a)


def mix(a, b, share):
    """Смешение двух цветов (учитывает альфу, работает на непрозрачных)."""
    ar, ag, ab, aa = a if len(a) == 4 else a + (255,)
    br, bg, bb, ba = b if len(b) == 4 else b + (255,)
    share = max(0.0, min(1.0, share))
    return (round(ar + (br - ar) * share),
            round(ag + (bg - ag) * share),
            round(ab + (bb - ab) * share),
            round(aa + (ba - aa) * share))


def with_alpha(color, alpha):
    """Цвет с заменённой альфой: '#RRGGBB' или кортеж + новая альфа."""
    r, g, b, _a = parse(color)
    alpha = max(0, min(255, int(alpha)))
    return (r, g, b, alpha)


def gradient_at(stops, t):
    """Многостоповый градиент: stops = [(позиция 0..1, (r,g,b)), ...]."""
    if not stops:
        return (0, 0, 0, 255)
    if t <= stops[0][0]:
        return stops[0][1] + (255,) if len(stops[0][1]) == 3 else stops[0][1]
    if t >= stops[-1][0]:
        return stops[-1][1] + (255,) if len(stops[-1][1]) == 3 else stops[-1][1]
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        if p0 <= t <= p1:
            share = 0.0 if p1 <= p0 else (t - p0) / (p1 - p0)
            return mix(c0 + (255,) if len(c0) == 3 else c0,
                      c1 + (255,) if len(c1) == 3 else c1, share)
    return stops[-1][1] + (255,)


# ---------------------------------------------------------------- холст

def _clamp(v):
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


class Raster:
    """Прямоугольник RGBA-пикселей с попиксельным смешиванием."""

    def __init__(self, w, h, fill=None):
        self.w, self.h = int(w), int(h)
        base = (0, 0, 0, 0)
        if fill is not None:
            base = parse(fill)
        self.buf = [[list(base) for _ in range(self.w)] for _ in range(self.h)]

    # --- примитивы покрытия ---

    @staticmethod
    def _cov(dist):
        """Аналитическое покрытие пикселя по знаковому расстоянию."""
        return _clamp(0.5 - dist)

    def blend(self, x, y, cov, color):
        if cov <= 0.002 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        if cov > 0.998:
            self.buf[y][x][0], self.buf[y][x][1], self.buf[y][x][2], \
                self.buf[y][x][3] = color
            return
        r, g, b, a = color
        a = a * cov
        d = self.buf[y][x]
        da = d[3]
        out_a = a + da * (255 - a) / 255.0
        if out_a <= 0:
            return
        d[0] = round((r * a + d[0] * da * (255 - a) / 255.0) / out_a)
        d[1] = round((g * a + d[1] * da * (255 - a) / 255.0) / out_a)
        d[2] = round((b * a + d[2] * da * (255 - a) / 255.0) / out_a)
        d[3] = round(out_a)

    def tint(self, x, y, cov, color):
        """Подмешать цвет поверх непрозрачного фона, не трогая альфу.

        В отличие от blend, пиксель не заменяется полупрозрачным белым —
        глянцевые блики плавно растворяются в градиенте под ними.
        """
        if cov <= 0.002 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        r, g, b, a = color
        share = (a * cov) / 255.0
        if share <= 0:
            return
        share = 1.0 if share > 0.998 else share
        d = self.buf[y][x]
        d[0] = round(r * share + d[0] * (1.0 - share))
        d[1] = round(g * share + d[1] * (1.0 - share))
        d[2] = round(b * share + d[2] * (1.0 - share))

    def fill(self, color, x1=0, y1=0, x2=None, y2=None):
        x2 = self.w if x2 is None else min(x2, self.w)
        y2 = self.h if y2 is None else min(y2, self.h)
        r, g, b, a = parse(color)
        for y in range(max(0, y1), y2):
            row = self.buf[y]
            for x in range(max(0, x1), x2):
                row[x][0], row[x][1], row[x][2], row[x][3] = r, g, b, a

    def shade(self, color, x1=0, y1=0, x2=None, y2=None):
        """Полупрозрачная заливка поверх (умножение альфы)."""
        x2 = self.w if x2 is None else min(x2, self.w)
        y2 = self.h if y2 is None else min(y2, self.h)
        r, g, b, a = parse(color)
        for y in range(max(0, y1), y2):
            for x in range(max(0, x1), x2):
                self.blend(x, y, 1.0, (r, g, b, a))

    def vgrad(self, stops, x1=0, y1=0, x2=None, y2=None, alpha=255):
        """Вертикальный градиент в прямоугольнике."""
        x2 = self.w if x2 is None else min(x2, self.w)
        y2 = self.h if y2 is None else min(y2, self.h)
        hh = max(1, y2 - y1 - 1)
        for y in range(max(0, y1), y2):
            c = gradient_at(stops, (y - y1) / hh)
            r, g, b = c[0], c[1], c[2]
            row = self.buf[y]
            for x in range(max(0, x1), x2):
                row[x][0], row[x][1], row[x][2], row[x][3] = r, g, b, alpha

    def round_rect(self, x1, y1, x2, y2, radius, color_fn, border=None,
                   border_w=1.0):
        """Скруглённый прямоугольник; color_fn(x, y) -> цвет."""
        x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
        radius = max(0.0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
        cxx = x2 - radius
        cyy = y2 - radius
        for y in range(max(0, int(y1) - 1), min(self.h, int(y2) + 2)):
            for x in range(max(0, int(x1) - 1), min(self.w, int(x2) + 2)):
                px, py = x + 0.5, y + 0.5
                qx = x1 + radius if px < x1 + radius else \
                     (cxx if px > cxx else px)
                qy = y1 + radius if py < y1 + radius else \
                     (cyy if py > cyy else py)
                d = ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5 - radius
                cov = self._cov(d)
                if cov > 0:
                    self.blend(x, y, cov, color_fn(x, y))
        if border:
            bcol = parse(border)
            for y in range(max(0, int(y1) - 1), min(self.h, int(y2) + 2)):
                for x in range(max(0, int(x1) - 1), min(self.w, int(x2) + 2)):
                    px, py = x + 0.5, y + 0.5
                    qx = x1 + radius if px < x1 + radius else \
                         (cxx if px > cxx else px)
                    qy = y1 + radius if py < y1 + radius else \
                         (cyy if py > cyy else py)
                    d = ((px - qx) ** 2 + (py - qy) ** 2) ** 0.5 - radius
                    ring_c = _clamp(0.5 + border_w / 2 - abs(d + border_w / 2)) \
                        if d > -border_w - 0.6 else 0.0
                    if ring_c > 0:
                        self.blend(x, y, ring_c, bcol)

    def circle(self, cx, cy, r, color_fn, ring=None, ring_w=1.0):
        """Круг; ring -> цвет внешней каймы толщиной ring_w."""
        for y in range(max(0, int(cy - r) - 1), min(self.h, int(cy + r) + 2)):
            for x in range(max(0, int(cx - r) - 1), min(self.w, int(cx + r) + 2)):
                d = ((x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2) ** 0.5 - r
                cov = self._cov(d)
                if cov > 0:
                    self.blend(x, y, cov, color_fn(x, y))
                if ring is not None and d > -ring_w - 0.6:
                    ring_c = _clamp(0.5 + ring_w / 2 - abs(d + ring_w / 2))
                    if ring_c > 0:
                        self.blend(x, y, ring_c, parse(ring))

    def annulus(self, cx, cy, r_out, r_in, color, a0=0.0, a1=360.0):
        """Кольцо (обводка круга), при a0/a1 — дуга (градусы, 0 = справа).

        Дуга без перехода через ноль — от a0 до a1 по часовой стрелке
        (в экранных координатах); с переходом — через 360°. Раньше дуга
        вида 191°…349° ошибочно замыкалась в почти полный круг: точки
        ниже начала попадали в дугу через запасную ветку для перехода.
        """
        import math
        r, g, b, a = parse(color)
        r_out, r_in = float(r_out), float(r_in)
        span = (a1 - a0) % 360.0 or 360.0
        start = a0 % 360.0
        end = a1 % 360.0
        for y in range(max(0, int(cy - r_out) - 1), min(self.h, int(cy + r_out) + 2)):
            for x in range(max(0, int(cx - r_out) - 1), min(self.w, int(cx + r_out) + 2)):
                px, py = x + 0.5 - cx, y + 0.5 - cy
                d = (px * px + py * py) ** 0.5
                cov = _clamp(0.5 + (r_out - d)) * _clamp(0.5 + (d - r_in))
                if cov <= 0:
                    continue
                if span < 360.0:
                    ang = math.degrees(math.atan2(py, px)) % 360.0
                    if start <= end:
                        inside = start <= ang <= end
                    else:
                        inside = ang >= start or ang <= end
                    # мягкая граница по углу (±1°)
                    if not inside:
                        edge = min(abs(ang - start), abs(ang - end),
                                   abs(ang + 360.0 - end),
                                   abs(ang + 360.0 - start))
                        cov *= _clamp(1.0 - edge)
                        if cov <= 0:
                            continue
                self.blend(x, y, cov, (r, g, b, a))

    def capsule(self, x1, y1, x2, y2, halfw, color):
        """Отрезок со скруглёнными концами — основа векторных иконок."""
        r, g, b, a = parse(color)
        x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
        halfw = float(halfw)
        dx, dy = x2 - x1, y2 - y1
        length = (dx * dx + dy * dy) ** 0.5
        if length < 1e-9:
            self.circle((x1 + x2) / 2, (y1 + y2) / 2, halfw, lambda _x, _y: color)
            return
        ux, uy = dx / length, dy / length
        for y in range(max(0, int(min(y1, y2) - halfw - 1)),
                       min(self.h, int(max(y1, y2) + halfw + 2))):
            for x in range(max(0, int(min(x1, x2) - halfw - 1)),
                           min(self.w, int(max(x1, x2) + halfw + 2))):
                px, py = x + 0.5 - x1, y + 0.5 - y1
                t = px * ux + py * uy
                t = 0.0 if t < 0 else (length if t > length else t)
                qx, qy = x1 + ux * t, y1 + uy * t
                d = ((x + 0.5 - qx) ** 2 + (y + 0.5 - qy) ** 2) ** 0.5 - halfw
                cov = self._cov(d)
                if cov > 0:
                    self.blend(x, y, cov, (r, g, b, a))

    # --- PNG ---

    def blit(self, src, dx=0, dy=0):
        """Наложить другой растр (source-over)."""
        for y in range(src.h):
            ty = y + dy
            if ty < 0 or ty >= self.h:
                continue
            for x in range(src.w):
                tx = x + dx
                if tx < 0 or tx >= self.w:
                    continue
                s = src.buf[y][x]
                if s[3] > 0:
                    self.blend(tx, ty, 1.0, (s[0], s[1], s[2], s[3]))

    def overlay(self, src):
        self.blit(src, 0, 0)

    def png(self, path=None):
        raw = bytearray()
        for row in self.buf:
            line = bytearray([0])
            for px in row:
                line += bytes((px[0], px[1], px[2], px[3]))
            raw += line
        chunk = lambda name, data: struct.pack(">I", len(data)) + name + data \
            + struct.pack(">I", zlib.crc32(name + data) & 0xFFFFFFFF)
        head = struct.pack(">IIBBBBB", self.w, self.h, 8, 6, 0, 0, 0)
        data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
                + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
                + chunk(b"IEND", b""))
        if path:
            with open(path, "wb") as handle:
                handle.write(data)
        return data
