# -*- coding: utf-8 -*-
"""Оформление в духе Windows Vista (Aero): цвета, шрифты, градиенты.

Картинки-ассеты рисует модуль assets; здесь — общие цвета и шрифты.
"""
import tkinter as tk


def _pick_family():
    """Семейство шрифта: Segoe UI на Windows, адекватная замена в других ОС."""
    candidates = ["Segoe UI", "Noto Sans", "DejaVu Sans", "Liberation Sans"]
    try:
        root = tk._default_root
        if root is not None:
            import tkinter.font as tkfont
            families = set(tkfont.families())
            for name in candidates:
                if name in families:
                    return name
    except Exception:
        pass
    return "Segoe UI"


FONT_FAMILY = "Segoe UI"


def refresh_family():
    """Перевыбрать шрифт после создания корневого окна."""
    global FONT_FAMILY
    FONT_FAMILY = _pick_family()
    return FONT_FAMILY


def font(size=10, bold=False, italic=False, overstrike=False):
    """Кортеж-описание шрифта для tkinter."""
    spec = [FONT_FAMILY, size]
    if bold:
        spec.append("bold")
    if italic:
        spec.append("italic")
    if overstrike:
        spec.append("overstrike")
    return tuple(spec)


COLORS = {
    # окно
    "border": "#5E86AC",            # рамка Aero-окон
    "hair": "#F6FBFF",              # внутренняя светлая линия
    # фон панели
    "glass_top": "#F6FBFF",
    "glass_mid": "#E7F1FB",
    "glass_bottom": "#CFE4F6",
    # текст
    "title_text": "#0F2D4C",
    "text": "#17365D",
    "text_soft": "#5C7186",
    "text_quiet": "#96A3AF",        # невыбранные метки времени
    "text_hover": "#44586C",
    # акценты
    "accent": "#2E77BB",
    "accent_hover": "#1F62A0",
    "accent_soft": "#DCEBF9",
    "white": "#FFFFFF",
    # карточки
    "card_border": "#B9D2EA",
    "card_overdue_bg": "#FFF4F2",
    "card_overdue_border": "#E5A99C",
    "done_bg": "#F0F6FB",
    "cancel_bg": "#FBEAEA",
    # приоритеты/статусы
    "danger": "#C0392B",
    "done_green": "#2E7D32",
    "cancel_red": "#C62828",
    # «встреча началась»/просроченное: мигающая рамка карточки
    "alarm_red": "#E23429",
    # «встреча изменена»: рамка карточки переливается зелёным-жёлтым-красным
    "blink_green": "#3FA23F",
    "blink_yellow": "#F0C419",
    # «новая встреча»: мигающая рамка карточки
    "blink_blue": "#2E77BB",
    # кнопка выхода в шапке — нежно-алый
    "exit_soft": "#E56A5F",
    # поля ввода
    "input_bg": "#F2F8FD",
    "entry_border": "#9DBBDB",
    "chip_hover": "#D8E9F8",
    "chip_bg": "#EDF5FC",
    "search_icon": "#7D8A97",
    # теги
    "tag_text": "#17365D",
    # подсказки
    "tooltip_bg": "#FFFFE1",
    "tooltip_border": "#D9C36A",
}

PRIORITY_COLORS = {
    "low":    {"dim": "#A8D4A7", "bright": "#45C245"},
    "medium": {"dim": "#EBD59A", "bright": "#F5CF35"},
    "high":   {"dim": "#E2A9A4", "bright": "#E8443A"},
}


def mix(color_a, color_b, share):
    """Смешение двух цветов: share=0 — первый, 1 — второй."""
    share = max(0.0, min(1.0, share))
    a = (int(color_a[1:3], 16), int(color_a[3:5], 16), int(color_a[5:7], 16))
    b = (int(color_b[1:3], 16), int(color_b[3:5], 16), int(color_b[5:7], 16))
    out = tuple(round(x + (y - x) * share) for x, y in zip(a, b))
    return "#{0:02X}{1:02X}{2:02X}".format(*out)


def paint_gradient(canvas, x1, y1, x2, y2, color_a, color_b, tags=None):
    """Вертикальный градиент из полос высотой в один пиксель (запасной
    путь для больших фонов без ассетов)."""
    height = y2 - y1
    if height <= 0 or x2 <= x1:
        return
    steps = min(max(height, 1), 256)
    for step in range(steps):
        share = step / max(steps - 1, 1)
        color = mix(color_a, color_b, share)
        yy = y1 + int(step * height / steps)
        yy2 = y1 + int((step + 1) * height / steps)
        if yy2 <= yy:
            yy2 = yy + 1
        canvas.create_rectangle(x1, yy, x2, yy2, fill=color, width=0,
                                outline=color, tags=tags)


def round_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    """Скруглённый прямоугольник как сглаженный многоугольник (запасной
    путь; основные скругления рисует модуль assets)."""
    points = [x1 + radius, y1,
              x2 - radius, y1,
              x2, y1,
              x2, y1 + radius,
              x2, y2 - radius,
              x2, y2,
              x2 - radius, y2,
              x1 + radius, y2,
              x1, y2,
              x1, y2 - radius,
              x1, y1 + radius,
              x1, y1]
    return canvas.create_polygon(points, smooth=True, **kwargs)
