# -*- coding: utf-8 -*-
"""Элементы интерфейса: глянцевые кнопки, метки, вкладки, теги, подсказки.

Внешний вид рисует модуль assets (пиксельные PNG-ассеты), здесь — поведение:
наведение, нажатие, выбор, всплывающие подсказки.
"""
import tkinter as tk
import tkinter.font as tkfont

import assets as assets_mod
import theme

GLASS = theme.COLORS

# Кэш картинок приложения; подключается из main.App через set_assets.
ASSETS = None


def set_assets(store):
    global ASSETS
    ASSETS = store


def _image(key, builder):
    if ASSETS is None:
        raise RuntimeError("Кэш картинок не подключён: widgets.set_assets()")
    return ASSETS.image(key, builder)


def _bucket(width):
    """Округление ширины метки до кратного размера — меньше картинок."""
    return max(24, ((int(width) + 7) // 8) * 8)


def measure_text(text, size=9, bold=False):
    """Ширина строки текста в текущем шрифте приложения."""
    f = tkfont.Font(family=theme.FONT_FAMILY, size=size,
                    weight="bold" if bold else "normal")
    return f.measure(text)


def fit_wraplength(widget, safety=6, floor=60):
    """Перенос длинного текста по ФАКТИЧЕСКОЙ ширине виджета.

    Оценка по настройкам ширины панели не видит полосы прокрутки
    и колонки-соседа (время встречи, кружок приоритета): заголовок
    получал меньше места, чем обещал wraplength, и последняя буква
    срезалась краем карточки. Здесь ширина переноса подгоняется
    к настоящей ширине метки при каждой смене геометрии — длинное
    название честно переносится на вторую строку. Возвращает
    функцию-обработчик (ею можно подогнать перенос сразу).
    """

    def on_configure(_event=None):
        try:
            width = widget.winfo_width()
        except tk.TclError:
            return
        if width >= floor:          # мельче — геометрия ещё не готова
            widget.configure(wraplength=max(24, width - safety))

    widget.bind("<Configure>", on_configure, add="+")
    return on_configure


def pack_chip_rows(parent, bg, items, avail, label_text=None,
                   label_color=None, row_pady=(6, 0), row_gap=2):
    """Пакует тонкие метки времени в одну или несколько строк.

    items: список (text, key, command, tooltip). avail — точная внутренняя
    ширина строки в пикселях; арифметика учитывает паддинги, поэтому
    последняя метка никогда не вылезает за край.
    """
    rows = []
    row = tk.Frame(parent, bg=bg)
    row.pack(fill="x", padx=8, pady=row_pady)
    rows.append(row)
    used = 0
    if label_text:
        tk.Label(row, text=label_text, font=theme.font(9), bg=bg,
                 fg=label_color or GLASS["text_soft"]).pack(
            side="left", padx=(0, 6))
        used = measure_text(label_text) + 8
    chips = []
    for text, key, command, tooltip in items:
        chip_w = measure_text(text) + 16
        if used + chip_w + 2 > avail and used > 0:
            row = tk.Frame(parent, bg=bg)
            row.pack(fill="x", padx=8, pady=(row_gap, 0))
            rows.append(row)
            used = 0
        chip = TextChip(row, text, key=key, bg=bg, command=command,
                        tooltip=tooltip)
        chip.pack(side="left", padx=2)
        used += chip.chip_w + 4
        chips.append(chip)
    return chips


class Tooltip:
    """Всплывающая подсказка при наведении курсора.

    Текст живёт в компактном прямоугольнике: длинные пояснения
    переносятся по строкам, окно не дальше края экрана. Повторный
    attach (смена подсказки у кнопки копирования или «глаз») только
    обновляет текст — биндинги наведения не плодятся и не затирают
    чужие (ховер кнопок работает вместе с подсказкой).
    """

    WIDTH = 250                # максимум ширины прямоугольника подсказки

    @staticmethod
    def attach(widget, text, delay=450):
        if not text:
            return
        widget._nap_tip_text = text
        widget._nap_tip_delay = delay
        if getattr(widget, "_nap_tip_bound", False):
            return          # биндинги уже стоят — текст обновится сам
        widget._nap_tip_bound = True
        # add="+": подсказка ПОДКЛАДЫВАЕТСЯ к биндингам самого виджета
        # (ховер у кнопок), а не заменяет их
        widget.bind("<Enter>", lambda e: Tooltip._schedule(widget), add="+")
        widget.bind("<Leave>", lambda e: Tooltip._hide(widget), add="+")
        widget.bind("<ButtonPress>", lambda e: Tooltip._hide(widget), add="+")

    @staticmethod
    def _schedule(widget):
        Tooltip._hide(widget)
        widget._nap_tip_job = widget.after(
            widget._nap_tip_delay, lambda: Tooltip._show(widget))

    @staticmethod
    def _show(widget):
        Tooltip._hide(widget)
        try:
            if not widget.winfo_exists():
                return
            root_x = widget.winfo_rootx()
            root_y = widget.winfo_rooty()
            width = widget.winfo_width()
            height = widget.winfo_height()
        except tk.TclError:
            return
        screen_w = widget.winfo_screenwidth()
        screen_h = widget.winfo_screenheight()
        x = root_x + width + 8
        y = root_y + height // 2 - 10
        if x + Tooltip.WIDTH + 8 > screen_w:
            x = max(4, root_x - Tooltip.WIDTH - 16)
        tip = tk.Toplevel(widget)
        tip.withdraw()
        tip.overrideredirect(True)
        tip.attributes("-topmost", True)
        # компактный прямоугольник: длинный текст переносится,
        # короткий оставляет окно маленьким
        label = tk.Label(tip, text=widget._nap_tip_text, font=theme.font(9),
                         bg=GLASS["tooltip_bg"], fg=GLASS["text"],
                         justify="left", wraplength=Tooltip.WIDTH - 16,
                         padx=8, pady=4, highlightthickness=1,
                         highlightbackground=GLASS["tooltip_border"])
        label.pack(fill="both", expand=True)
        tip.update_idletasks()      # настоящий размер до показа на экране
        w = tip.winfo_reqwidth()
        h = tip.winfo_reqheight()
        x = max(4, min(x, screen_w - w - 6))
        y = max(4, min(y, screen_h - h - 6))
        tip.wm_geometry("+{0}+{1}".format(x, y))
        tip.deiconify()
        widget._nap_tip_win = tip

    @staticmethod
    def _hide(widget):
        job = getattr(widget, "_nap_tip_job", None)
        if job is not None:
            try:
                widget.after_cancel(job)
            except Exception:
                pass
            widget._nap_tip_job = None
        win = getattr(widget, "_nap_tip_win", None)
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
            widget._nap_tip_win = None


class PriorityDot(tk.Canvas):
    """Круглая кнопка приоритета: глянцевая, с ореолом при выборе."""

    def __init__(self, master, priority, selected=False, size=18,
                 command=None, tooltip=None, bg=None):
        self.priority = priority
        self.selected = selected
        self.size = size
        self.hover = False
        self._img = None
        super().__init__(master, width=size, height=size,
                         highlightthickness=0,
                         bg=bg if bg is not None else master["bg"])
        self.command = command
        if command is not None:
            self.bind("<Button-1>", lambda e: command(priority))
            self.configure(cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.draw()
        Tooltip.attach(self, tooltip)

    def set_selected(self, selected):
        if self.selected != selected:
            self.selected = selected
            self.draw()

    def _set_hover(self, hover):
        if self.hover != hover:
            self.hover = hover
            self.draw()

    def draw(self):
        state = "on" if self.selected else ("hover" if self.hover else "off")
        key = "dot_{0}_{1}_{2}".format(self.priority, state, self.size)
        self._img = _image(
            key, lambda: assets_mod.glossy_dot(self.priority, state, self.size))
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self._img)


class TextChip(tk.Canvas):
    """Тонкая метка-кнопка времени: тихий текст, выбор — синяя «пилюля».

    Именно такой элемент просили: тонкий читаемый текст, а после выбора
    он заливается цветом, показывая, что время применилось.
    """

    HEIGHT = 20
    W_PAD = 8                  # внутренние поля слева/справа

    def __init__(self, master, text, key=None, selected=False, command=None,
                 size=9, bg=None, tooltip=None):
        self.font = tkfont.Font(family=theme.FONT_FAMILY, size=size)
        self.key = key
        self.selected = selected
        self.hover = False
        self.bg = bg if bg is not None else master["bg"]
        self.text = text
        self.w_pad = self.W_PAD
        self.chip_w = self.font.measure(text) + self.w_pad * 2
        super().__init__(master, width=self.chip_w, height=self.HEIGHT,
                         highlightthickness=0, bg=self.bg)
        self.command = command
        if command is not None:
            self.bind("<Button-1>", lambda e: command(key))
            self.configure(cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self._img = None
        Tooltip.attach(self, tooltip)
        self.draw()

    def set_selected(self, selected):
        if self.selected != selected:
            self.selected = selected
            self.draw()

    def _set_hover(self, hover):
        if self.hover != hover:
            self.hover = hover
            self.draw()

    def draw(self):
        self.delete("all")
        state = "hover" if self.hover else "normal"
        if self.selected:
            key = "pill_accent_{0}x{1}".format(self.chip_w, self.HEIGHT)
            self._img = _image(
                key, lambda: assets_mod.pill(self.chip_w, self.HEIGHT,
                                             "accent", "normal"))
            self.create_image(0, 0, anchor="nw", image=self._img)
            # лёгкая тень под текстом — белый не «теряется» на синем
            self.create_text(self.chip_w // 2, self.HEIGHT // 2 + 1,
                             text=self.text, font=self.font,
                             fill="#1E5A96")
            fill = GLASS["white"]
        else:
            fill = GLASS["text_hover"] if self.hover else GLASS["text_quiet"]
            self._img = None
            if self.hover:
                key = "pill_soft_hover_{0}x{1}".format(self.chip_w, self.HEIGHT)
                self._img = _image(
                    key, lambda: assets_mod.pill(self.chip_w, self.HEIGHT,
                                                 "soft", "hover"))
                self.create_image(0, 0, anchor="nw", image=self._img)
        self.create_text(self.chip_w // 2, self.HEIGHT // 2, text=self.text,
                         font=self.font, fill=fill)


class PillChip(tk.Canvas):
    """Скруглённая метка с фоном: фильтры, счётчики, маленькие вкладки."""

    def __init__(self, master, text, key=None, selected=False, command=None,
                 size=9, style="soft", bg=None, tooltip=None, height=22):
        self.font = tkfont.Font(family=theme.FONT_FAMILY, size=size)
        self.key = key
        self.selected = selected
        self.hover = False
        self.style = style
        self.bg = bg if bg is not None else master["bg"]
        self.text = text
        self.height = height
        width = self.font.measure(text) + 22
        self.chip_w = _bucket(width)
        super().__init__(master, width=self.chip_w, height=height,
                         highlightthickness=0, bg=self.bg)
        self.command = command
        if command is not None:
            self.bind("<Button-1>", lambda e: command(key))
            self.configure(cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self._img = None
        Tooltip.attach(self, tooltip)
        self.draw()

    def set_selected(self, selected):
        if self.selected != selected:
            self.selected = selected
            self.draw()

    def set_text(self, text):
        if self.text == text:
            return
        self.text = text
        width = self.font.measure(text) + 22
        self.chip_w = _bucket(width)
        self.configure(width=self.chip_w)
        self.draw()

    def _set_hover(self, hover):
        if self.hover != hover:
            self.hover = hover
            self.draw()

    def _state(self):
        if self.selected:
            return "selected"
        return "hover" if self.hover else "normal"

    def draw(self):
        self.delete("all")
        style = "accent" if (self.selected and self.style == "accent") \
            else self.style
        state = self._state()
        key = "pill_{0}_{1}_{2}x{3}".format(style, state, self.chip_w,
                                           self.height)
        self._img = _image(
            key, lambda: assets_mod.pill(self.chip_w, self.height,
                                         style, state))
        self.create_image(0, 0, anchor="nw", image=self._img)
        if style == "accent":
            self.create_text(self.chip_w // 2, self.height // 2 + 1,
                             text=self.text, font=self.font, fill="#1E5A96")
            fill = GLASS["white"]
        elif self.selected:
            fill = GLASS["title_text"]
        elif self.hover:
            fill = GLASS["title_text"]
        else:
            fill = GLASS["text_soft"]
        self.create_text(self.chip_w // 2, self.height // 2, text=self.text,
                         font=self.font, fill=fill)


class TabChip(tk.Canvas):
    """Вкладка-«папка» в духе Vista: Активные / Завершённые / Тэги."""

    HEIGHT = 26

    def __init__(self, master, text, key=None, selected=False, command=None,
                 size=10, bg=None):
        self._font_normal = tkfont.Font(family=theme.FONT_FAMILY, size=size)
        self._font_bold = tkfont.Font(family=theme.FONT_FAMILY, size=size,
                                      weight="bold")
        self.font = self._font_bold if selected else self._font_normal
        self.key = key
        self.selected = selected
        self.hover = False
        self.bg = bg if bg is not None else master["bg"]
        self.text = text
        self.chip_w = _bucket(self.font.measure(text) + 26)
        super().__init__(master, width=self.chip_w, height=self.HEIGHT,
                         highlightthickness=0, bg=self.bg)
        self.command = command
        if command is not None:
            self.bind("<Button-1>", lambda e: command(key))
            self.configure(cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self._img = None
        self.draw()

    def set_text(self, text):
        if self.text == text:
            # текст не изменился — перерисовка не нужна: лишние
            # перерисовки всего ряда вкладок мерцают при каждом
            # обновлении списка
            return
        self.text = text
        self.chip_w = _bucket(self.font.measure(text) + 26)
        self.configure(width=self.chip_w)
        self.draw()

    def set_selected(self, selected):
        if self.selected != selected:
            self.selected = selected
            self.font = self._font_bold if selected else self._font_normal
            self.chip_w = _bucket(self.font.measure(self.text) + 26)
            self.configure(width=self.chip_w)
            self.draw()

    def _set_hover(self, hover):
        if self.hover != hover:
            self.hover = hover
            self.draw()

    def draw(self):
        self.delete("all")
        state = "active" if self.selected else \
            ("hover" if self.hover else "normal")
        key = "tab_{0}_{1}x{2}".format(state, self.chip_w, self.HEIGHT)
        self._img = _image(
            key, lambda: assets_mod.tab_bg(self.chip_w, self.HEIGHT, state))
        self.create_image(0, 0, anchor="nw", image=self._img)
        fill = GLASS["title_text"] if self.selected else \
            (GLASS["text_hover"] if self.hover else GLASS["text_soft"])
        self.create_text(self.chip_w // 2, self.HEIGHT // 2 + 2,
                         text=self.text, font=self.font, fill=fill)


class OrbButton(tk.Canvas):
    """Глянцевый шар-кнопка: галочка, крестик, перенос, добавление.

    Внутренний значок можно переопределить параметром icon — так
    кнопки с разными функциями не выглядят одинаково: «добавить»
    носит плюс, «перенести» — часы.
    """

    def __init__(self, master, kind, size=24, command=None, tooltip=None,
                 bg=None, armed=False, icon=None):
        self.kind = kind
        self.icon = icon
        self.size = size
        self.armed = armed
        self.hover = False
        self._img = None
        super().__init__(master, width=size, height=size,
                         highlightthickness=0,
                         bg=bg if bg is not None else master["bg"])
        self.command = command
        if command is not None:
            self.bind("<Button-1>", lambda e: command())
            self.configure(cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        Tooltip.attach(self, tooltip)
        self.draw()

    def set_armed(self, armed):
        if self.armed != armed:
            self.armed = armed
            self.draw()

    def _set_hover(self, hover):
        if self.hover != hover:
            self.hover = hover
            self.draw()

    def draw(self):
        state = "armed" if self.armed else \
            ("hover" if self.hover else "normal")
        eff = self.icon or assets_mod.ORBS[self.kind]["icon"]
        key = "orb_{0}_{1}_{2}_{3}".format(self.kind, eff, state, self.size)
        self._img = _image(
            key, lambda: assets_mod.glossy_orb(self.kind, state, self.size,
                                               icon=self.icon))
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self._img)


class FlatButton(tk.Canvas):
    """Плоская иконка-кнопка для заголовка: плюс, шестерёнка, сворачивание."""

    def __init__(self, master, icon, size=28, icon_size=16, color=None,
                 command=None, tooltip=None, bg=None):
        self.icon = icon
        self.size = size
        self.icon_size = icon_size
        self.color = color or GLASS["title_text"]
        self.hover = False
        self._img = None
        self._hover_img = None
        super().__init__(master, width=size, height=size,
                         highlightthickness=0,
                         bg=bg if bg is not None else master["bg"])
        self.command = command
        if command is not None:
            self.bind("<Button-1>", lambda e: command())
            self.configure(cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        Tooltip.attach(self, tooltip)
        self.draw()

    def set_icon(self, icon):
        if self.icon != icon:
            self.icon = icon
            self.draw()

    def _set_hover(self, hover):
        if self.hover != hover:
            self.hover = hover
            self.draw()

    def draw(self):
        self.delete("all")
        if self.hover:
            key = "flathover_{0}".format(self.size)
            self._hover_img = _image(
                key, lambda: assets_mod.flat_hover(self.size))
            self.create_image(0, 0, anchor="nw", image=self._hover_img)
        color = theme.mix("#17365D", "#2E77BB", 0.55) if self.hover \
            else self.color
        ckey = "ic_{0}_{1}_{2}".format(self.icon, self.icon_size,
                                       color.lstrip("#"))
        self._img = _image(
            ckey, lambda: assets_mod.draw_icon(self.icon, self.icon_size,
                                               color))
        off = (self.size - self.icon_size) // 2
        self.create_image(off, off, anchor="nw", image=self._img)


class CopyButton(tk.Canvas):
    """Значок-«два листа»: один щелчок — текст в буфере обмена.

    Стоит рядом с именем комнаты (в карточке и уведомлении): щелчок
    кладёт имя целиком в буфер, чтобы вставить его в приложение
    Диона руками. Значок на пару секунд становится галочкой,
    подсказка меняется на «скопировано» — и всё возвращается само.
    """

    REVERT_MS = 2200          # сколько держится галочка «скопировано»

    def __init__(self, master, text, size=20, icon_size=12, color=None,
                 bg=None, tooltip=None, copied_tip=None):
        self.copy_value = "" if text is None else str(text)
        self.icon = "copy"
        self.size = size
        self.icon_size = icon_size
        self.color = color or GLASS["accent"]
        self.hover = False
        self._img = None
        self._tooltip = tooltip
        self._copied_tip = copied_tip
        self._revert_job = None
        super().__init__(master, width=size, height=size,
                         highlightthickness=0,
                         bg=bg if bg is not None else master["bg"])
        self.command = self._copy_now
        self.bind("<Button-1>", lambda e: self._copy_now())
        self.configure(cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        Tooltip.attach(self, tooltip)
        self.draw()

    def copy_text(self):
        """Текст, который щелчок положит в буфер обмена."""
        return self.copy_value

    def _copy_now(self):
        try:
            self.clipboard_clear()
            self.clipboard_append(self.copy_value)
        except tk.TclError:
            pass                # буфер недоступен — значок всё равно ответит
        self._cancel_revert()
        self.icon = "check"
        Tooltip.attach(self, self._copied_tip or self._tooltip)
        self._revert_job = self.after(self.REVERT_MS, self._revert)
        self.draw()

    def _revert(self):
        """Вернуть значок-«листы» и прежнюю подсказку.

        Безопасен и после уничтожения кнопки: окно ушло — просто
        ничего не делаем, расписание само исчезло вместе с ним.
        """
        self._revert_job = None
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self.icon = "copy"
        Tooltip.attach(self, self._tooltip)
        self.draw()

    def _cancel_revert(self):
        if self._revert_job is not None:
            try:
                self.after_cancel(self._revert_job)
            except Exception:
                pass
            self._revert_job = None

    def _set_hover(self, hover):
        if self.hover != hover:
            self.hover = hover
            self.draw()

    def draw(self):
        self.delete("all")
        color = theme.mix(self.color, "#17365D", 0.35) if self.hover \
            else self.color
        ckey = "ic_{0}_{1}_{2}".format(self.icon, self.icon_size,
                                       color.lstrip("#"))
        self._img = _image(
            ckey, lambda: assets_mod.draw_icon(self.icon, self.icon_size,
                                               color))
        off = (self.size - self.icon_size) // 2
        self.create_image(off, off, anchor="nw", image=self._img)


class EyeButton(tk.Canvas):
    """Кнопка-«глаза» в строке «Комната:»: следить ли за встречей.

    Открытый глаз — за встречей следят: если её перенесут, сменят
    комнату или удалят — придёт уведомление. Перечёркнутый глаз —
    не следят. Щелчок переключает; set_tracked меняет вид сразу,
    без пересборки карточки; подсказка следует состоянию.
    """

    def __init__(self, master, tracked, command=None, tooltip_on=None,
                 tooltip_off=None, size=20, icon_size=12, color=None,
                 bg=None):
        self.tracked = bool(tracked)
        self.icon = "eye" if self.tracked else "eye_off"
        self.size = size
        self.icon_size = icon_size
        self.hover = False
        self._img = None
        self._tooltip_on = tooltip_on
        self._tooltip_off = tooltip_off
        super().__init__(master, width=size, height=size,
                         highlightthickness=0,
                         bg=bg if bg is not None else master["bg"])
        self.command = command
        if command is not None:
            self.bind("<Button-1>", lambda e: command())
            self.configure(cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        Tooltip.attach(self, self._tip_text())
        self.draw()

    def _tip_text(self):
        # за встречей следят — подсказка «on»; сняли — «off»
        return self._tooltip_on if self.tracked else self._tooltip_off

    def set_tracked(self, tracked):
        """Сменить состояние глазами: вид и подсказка — сразу."""
        tracked = bool(tracked)
        if self.tracked != tracked:
            self.tracked = tracked
            self.icon = "eye" if tracked else "eye_off"
            Tooltip.attach(self, self._tip_text())
            self.draw()

    def _set_hover(self, hover):
        if self.hover != hover:
            self.hover = hover
            self.draw()

    def draw(self):
        self.delete("all")
        if self.tracked:
            color = GLASS["accent"] if self.hover else GLASS["text_soft"]
        else:
            # не следят — значок блёкнет, но остаётся заметным
            color = GLASS["text_soft"] if self.hover else GLASS["text_quiet"]
        ckey = "ic_{0}_{1}_{2}".format(self.icon, self.icon_size,
                                       color.lstrip("#"))
        self._img = _image(
            ckey, lambda: assets_mod.draw_icon(self.icon, self.icon_size,
                                               color))
        off = (self.size - self.icon_size) // 2
        self.create_image(off, off, anchor="nw", image=self._img)


class VistaButton(tk.Canvas):
    """Кнопка настроек с градиентом Vista и мягким глянцем."""

    HEIGHT = 27

    def __init__(self, master, text, command=None, primary=False,
                 size=9, bg=None, tooltip=None, padx=14):
        self.font = tkfont.Font(family=theme.FONT_FAMILY, size=size)
        self.text = text
        self.primary = primary
        self.state = "normal"
        self.padx = padx
        self._img = None
        width = _bucket(self.font.measure(text) + padx * 2)
        super().__init__(master, width=width, height=self.HEIGHT,
                         highlightthickness=0,
                         bg=bg if bg is not None else master["bg"])
        self.command = command
        if command is not None:
            self.bind("<Button-1>", self._on_press)
            self.bind("<ButtonRelease-1>", self._on_release)
            self.bind("<Leave>", lambda e: self._set_state("normal"))
            self.configure(cursor="hand2")
        Tooltip.attach(self, tooltip)
        self.draw()

    def _on_press(self, _event):
        self._set_state("pressed")
        if self.command is not None:
            self.command()

    def _on_release(self, _event):
        self._set_state("normal")

    def _set_state(self, state):
        if self.state != state:
            self.state = state
            self.draw()

    def draw(self):
        self.delete("all")
        width = int(self.cget("width"))
        key = "vista_{0}_{1}x{2}{3}".format(self.state, width, self.HEIGHT,
                                            "_p" if self.primary else "")
        self._img = _image(
            key, lambda: assets_mod.vista_button(width, self.HEIGHT,
                                                 self.state, self.primary))
        self.create_image(0, 0, anchor="nw", image=self._img)
        fill = GLASS["white"] if self.primary else "#123A63"
        self.create_text(width // 2, self.HEIGHT // 2, text=self.text,
                         font=self.font, fill=fill)


class TagPill(tk.Canvas):
    """Цветная метка тега: клик фильтрует список по тегу."""

    HEIGHT = 18

    def __init__(self, master, tag, command=None, size=9, bg=None,
                 tooltip=None):
        self.font = tkfont.Font(family=theme.FONT_FAMILY, size=size)
        self.tag = tag
        self.hover = False
        self.bg = bg if bg is not None else master["bg"]
        self.text = "#" + tag
        self.chip_w = _bucket(self.font.measure(self.text) + 20)
        super().__init__(master, width=self.chip_w, height=self.HEIGHT,
                         highlightthickness=0, bg=self.bg)
        self.command = command
        if command is not None:
            self.bind("<Button-1>", lambda e: command(tag))
            self.configure(cursor="hand2")
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self._img = None
        Tooltip.attach(self, tooltip)
        self.draw()

    def _set_hover(self, hover):
        if self.hover != hover:
            self.hover = hover
            self.draw()

    def draw(self):
        self.delete("all")
        state = "hover" if self.hover else "normal"
        safe = "".join(ch if ch.isalnum() else "_" for ch in self.tag)[:24]
        key = "tag_{0}_{1}_{2}x{3}".format(safe, state, self.chip_w,
                                           self.HEIGHT)
        self._img = _image(
            key, lambda: assets_mod.tag_pill(self.chip_w, self.HEIGHT,
                                            self.tag, state))
        self.create_image(0, 0, anchor="nw", image=self._img)
        _base, dark = assets_mod.tag_colors(self.tag)
        self.create_text(self.chip_w // 2, self.HEIGHT // 2, text=self.text,
                         font=self.font, fill=dark)


class IconLabel(tk.Canvas):
    """Простая иконка без клика (лупа у поиска и тому подобное)."""

    def __init__(self, master, icon, size=14, color=None, bg=None):
        self.icon = icon
        self.size = size
        self.color = color or GLASS["search_icon"]
        self._img = None
        super().__init__(master, width=size + 2, height=size + 2,
                         highlightthickness=0,
                         bg=bg if bg is not None else master["bg"])
        self.draw()

    def draw(self):
        self.delete("all")
        key = "ic_{0}_{1}_{2}".format(self.icon, self.size,
                                      self.color.lstrip("#"))
        self._img = _image(
            key, lambda: assets_mod.draw_icon(self.icon, self.size,
                                              self.color))
        self.create_image(1, 1, anchor="nw", image=self._img)


class LinkLabel(tk.Label):
    """Ссылка: синий текст, подчёркивание при наведении."""

    def __init__(self, master, text, command=None, **kwargs):
        self._base_font = kwargs.pop("font", theme.font(9))
        super().__init__(master, text=text, font=self._base_font,
                         fg=GLASS["accent"], cursor="hand2",
                         activeforeground=GLASS["accent_hover"], **kwargs)
        self.command = command
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        if command is not None:
            self.bind("<Button-1>", lambda e: command())

    def _hover(self, state):
        self.configure(fg=GLASS["accent_hover"] if state else GLASS["accent"])


class PlaceholderEntry(tk.Entry):
    """Поле ввода с серой подсказкой, исчезающей при фокусе."""

    def __init__(self, master, placeholder="", **kwargs):
        self._placeholder = placeholder
        kwargs.setdefault("insertbackground", GLASS["text"])
        super().__init__(master, **kwargs)
        self._normal_color = self.cget("fg")
        self._empty_color = "#8AA3BC"
        self._orig_border = self.cget("highlightbackground")
        self._showing = False
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        self._on_focus_out()

    def _on_focus_in(self, _event=None):
        if self._showing:
            self.delete(0, "end")
            self.configure(fg=self._normal_color)
            self._showing = False

    def _on_focus_out(self, _event=None):
        if not self.get().strip():
            self.delete(0, "end")
            self.insert(0, self._placeholder)
            self.configure(fg=self._empty_color)
            self._showing = True

    def value(self):
        return "" if self._showing else self.get().strip()

    def set_value(self, text=""):
        self._showing = True
        self._on_focus_in()
        self.delete(0, "end")
        if text:
            self.insert(0, text)
        else:
            self._on_focus_out()

    def flash(self):
        """Кратко подсветить рамку красным — текст обязателен."""
        self.configure(highlightbackground="#D9534F")
        self.after(900, lambda: self.configure(highlightbackground=self._orig_border))
