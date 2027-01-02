# -*- coding: utf-8 -*-
"""Календарь-пикер «Периода» и «Периодичности».

Режим «Периода» (по умолчанию) — ДВЕ даты, С и ПО.
Открывается значком-календарём у строки «Период:». Первым щелчком
пользователь отмечает любую из двух дат — начало или конец, порядок
не важен: ПО запоминает первый выбор, пока он листает год («‹‹» и
«››») или месяц («‹» и «›»). ЛЮБОЙ щелчок по другой дате — и
выбор начинается заново: нажатая дата становится первым концом
нового периода, прежний промежуток уходит целиком — период всегда
остаётся чем-то единым. Так ошибку в начале или конце не нужно
править, закрывая календарь: две новые даты — и новый период готов,
без повторного открытия. Период всегда считается от меньшей даты
к большей включительно; повторный щелчок по той же дате ничего
не меняет — случайное нажатие не теряет выбор.

Режим «Периодичности» (single=True) — ОДНА дата: тот же самый
календарь, ничего нового не выдумано. Красной строкой его просит
«Выберите первый день» — первый день повторяющегося напоминания;
щелчок по дате выбирает её (повторный щелчок по другой дате просто
меняет выбор), время ставится теми же меню часов и минут,
кнопка «Выбрать» подтверждает. Итог строки — «Выбрано: <дата>,
<время>». Календарь-периодичность выбирает только день недели
и время — неделю за неделей напоминание придёт в выбранный день
независимо от даты на щелчке.

Окно — одно целое с приложением: без заголовка и рамки диспетчера
окон, его нельзя перетащить мышкой — оно вырастает из панели,
как меню, прямо у курсора, и держится там, где открылось.

Время подставляется сразу текущим — часами и минутами с часов
компьютера. Щелчок по полю «часы» открывает вертикальное меню:
часы от 1 до 23 включительно, видно ШЕСТЬ значений, остальные
прокручиваются колесом мыши; выбранный час ставит минуты «00» —
начало часа. Щелчок по полю «минуты» даёт такое же меню с минутами
по десяткам: 10, 20, 30, 40, 50, 00. Свои значения вводятся
и с клавиатуры и обрабатываются логично: например, «04:52»
останется 04:52. Кнопок-шагов «+» и «−» больше нет. Время —
это момент напоминания в ПЕРВЫЙ день периода, а если оно к моменту
выбора уже прошло — напоминание придёт ЗАВТРА в то же время:
уведомление «в ту же секунду» не всплывает. Пока период идёт,
задача напоминает каждый день в выбранное время до конца периода
включительно; строка выбора показывает время у обоих концов:
«Выбрано: с 23 июня 2026 г., 14:30 по 15 октября 2029 г., 14:30».
"""
import calendar as _cal
import datetime as _dt
import time
import tkinter as tk

import scheduler
import texts
import theme
import util
from widgets import FlatButton, Tooltip, VistaButton

GLASS = theme.COLORS
BG = "#F6FBFF"

_WEEKDAYS = texts.PICKER_WEEKDAYS            # пн … вс
_MINUTES = texts.PICKER_MINUTES              # 10 20 30 40 50 00


def wall_now():
    """«Стенное» сейчас по поясу показа — datetime без зоны."""
    zone = util.display_zone_min() * 60
    return _dt.datetime.fromtimestamp(
        time.time() + zone, _dt.timezone.utc).replace(tzinfo=None)


def typed_time_value(raw, low, high):
    """Ввод с клавиатуры в поле «часы»/«минуты» — логичная обработка.

    Берутся только цифры, полю хватает последних двух («149» → «49»),
    результат ограничивается диапазоном: «25» часов — 23, «99» минут —
    59, «04» — честные четыре. Пусто или не цифры — None: прежнее
    значение остаётся, поле поправится, когда из него уйдут.
    """
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if not digits:
        return None
    return max(low, min(high, int(digits[-2:])))


def field_digits(raw):
    """Только цифры поля, не длиннее двух — последние."""
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    return digits[-2:]


def _day_label(date):
    """«23 июня 2026 г.» — календарная дата без времени."""
    return util.human_day(
        _dt.datetime(date.year, date.month, date.day,
                     12, 0).replace(tzinfo=_dt.timezone.utc).timestamp()
        - util.display_zone_min() * 60).lower()


class _TimeMenu(tk.Toplevel):
    """Вертикальное меню часов/минут: ШЕСТЬ видимых строк, остальное
    прокручивается колесом мыши.

    Появляется сразу, как курсор поставлен в поле: текущее значение
    подсвечено и стоит первой видимой строкой. Щелчок по строке
    выбирает значение; Escape или щелчок мимо закрывают меню.
    """

    VISIBLE = 6

    def __init__(self, master, entry, values, current, on_pick):
        super().__init__(master)
        self.withdraw()
        self.overrideredirect(True)
        self.configure(bg=GLASS["entry_border"])
        self._values = list(values)      # пары (значение, подпись)
        self._current = current
        self._top = 0                   # индекс первой видимой строки
        self._on_pick = on_pick
        self._rows = []
        body = tk.Frame(self, bg=GLASS["white"], padx=1, pady=1)
        body.pack(fill="both", expand=True)
        for _position in range(self.VISIBLE):
            row = tk.Label(body, text="", font=theme.font(10), width=4,
                           height=1, bg=GLASS["white"], fg=GLASS["text"],
                           cursor="hand2")
            row.pack(fill="x")
            row.bind("<Button-1>", lambda e, r=row: self._click(r))
            row.bind("<Enter>", lambda e, r=row: self._hover(r, True))
            row.bind("<Leave>", lambda e, r=row: self._hover(r, False))
            self._rows.append(row)
        # колесо мыши над меню прокручивает список; на Windows колесо —
        # <MouseWheel> со знаком, на Linux/X11 — четвёртая и пятая кнопки
        for widget in (self, body) + tuple(self._rows):
            widget.bind("<Button-4>", lambda e: self._scroll(-1))
            widget.bind("<Button-5>", lambda e: self._scroll(1))
            widget.bind("<MouseWheel>", self._wheel)
        self._jump_to(current)
        self._render()

        self.update_idletasks()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        x = entry.winfo_rootx()
        y = entry.winfo_rooty() + entry.winfo_height() + 2
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        if y + height > screen_h - 4:
            # снизу не влезло — меню раскрывается над полем
            y = max(4, entry.winfo_rooty() - height - 2)
        x = max(4, min(x, screen_w - width - 4))
        self.geometry("+{0}+{1}".format(x, y))
        self.attributes("-topmost", True)
        self.deiconify()

    # ---------- вид ----------
    def row_texts(self):
        """Подписи видимых строк — для сверки и тестов."""
        return [str(row.cget("text")) for row in self._rows]

    def _jump_to(self, value):
        """Прокрутка: нужное значение — первая видимая строка."""
        for index, (item, _label) in enumerate(self._values):
            if item == value:
                limit = max(0, len(self._values) - self.VISIBLE)
                self._top = min(index, limit)
                return

    def set_current(self, value):
        """Клавиатура изменила значение — подсветить и подвести."""
        self._current = value
        self._jump_to(value)
        self._render()

    def _render(self):
        for position, row in enumerate(self._rows):
            index = self._top + position
            if index < len(self._values):
                value, label = self._values[index]
            else:
                value, label = None, ""
            if value is not None and value == self._current:
                row.configure(text=label, bg=GLASS["accent"],
                              fg=GLASS["white"],
                              font=theme.font(10, bold=True))
            else:
                row.configure(text=label, bg=GLASS["white"],
                              fg=GLASS["text"], font=theme.font(10))

    def _scroll(self, delta):
        limit = max(0, len(self._values) - self.VISIBLE)
        top = max(0, min(limit, self._top + delta))
        if top != self._top:
            self._top = top
            self._render()

    def _wheel(self, event):
        if event.delta:
            self._scroll(-int(event.delta / 120))

    def _hover(self, row, enter):
        try:
            value, _label = self._values[self._top + self._rows.index(row)]
        except (ValueError, IndexError):
            return
        if value == self._current:
            return
        try:
            row.configure(
                bg=GLASS["chip_hover"] if enter else GLASS["white"])
        except tk.TclError:
            pass

    def _click(self, row):
        """Щелчок по строке меню — выбрано это значение."""
        try:
            value, _label = self._values[self._top + self._rows.index(row)]
        except (ValueError, IndexError):
            return
        if self._on_pick is not None:
            self._on_pick(value)


class DatePicker(tk.Toplevel):
    """Окно выбора периода: две даты мышью и время напоминания.

    single=False — период «С … ПО …» (две даты, щелчок callback
    получает пару меток (начало, конец)); single=True — «Периодичность»:
    тот же календарь на ОДНУ дату, callback получает метку якоря.
    """

    CELL = 30                     # клетка дня, пикс.
    WIDTH = 7 * CELL + 24
    MENU_CLOSE_MS = 150           # пауза, пока щелчок по строке меню дойдёт

    def __init__(self, app, anchor, on_pick, initial=None, single=False):
        super().__init__(app.root)
        self.app = app
        self.on_pick = on_pick
        self.single = bool(single)   # режим «Периодичности»: ОДНА дата
        self._anchor = None       # первая дата щелчка (запоминается)
        self._range = None        # готовый период: (дата_начала, дата_конца)
        self._single_day = None    # режим периодичности: выбранный день
        self._warn = False        # «Выбрать» без даты — красная строка
        self._time_menu = None    # открытое меню часов/минут
        self._time_field = None    # чьё меню открыто: "hour" | "minute"
        self._time_close_job = None
        self._pin_xy = None        # рассчитанная точка появления окна
        # календарь — часть приложения: пока он открыт, щелчки по его
        # датам и кнопкам не считаются «щелчком мимо», и панель под
        # ним не прячется
        try:
            app.register_picker(self)
        except AttributeError:
            pass
        now = wall_now()
        self._view_year = now.year
        self._view_month = now.month
        # время — сразу текущее: часы и минуты с часов компьютера,
        # без округления до десятков
        self._hour = max(0, min(23, now.hour))
        self._minute = now.minute
        self._cells = {}

        # окно — ЕДИНОЕ ЦЕЛОЕ С ПРИЛОЖЕНИЕМ: без заголовка и рамки
        # диспетчера окон, как панель и уведомления. Его нельзя
        # перетащить мышкой — календарь открывается у курсора,
        # как меню, и остаётся приложением, а не отдельным окном
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=GLASS["border"])
        import chrome
        self.chrome = chrome.Chrome(self, GLASS["border"], BG, BG)
        # заметка: без transient — корневое окно приложения всегда
        # спрятано (программа живёт в панели и в трее), а диалог
        # спрятанного хозяина на некоторых системах сам не показывается;
        # окно настроек по той же причине transient не использует
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: (self.close(), "break")[1])
        # щелчок по дате или кнопке календаря закрывает меню времени —
        # меню живёт, только пока поле времени в фокусе
        self.bind("<Button-1>", self._click_outside_menu, add="+")
        # открыть календарь «изменить период» можно с готовым выбором:
        # прежний период подсвечен сразу, время — как было выбрано
        self._load_initial(initial)
        self._build()
        self._show_month()
        self._sync_time_fields()
        self._update_summary()

        # окно появляется ПРЯМО У КУРСОРА — там, где щёлкнули по значку
        # календаря: чуть ниже курсора, а если снизу места не хватает
        # (значок в нижней части экрана) — раскрывается прямо НАД
        # курсором, к нему нижним краем. За края экрана окно не
        # вылезает и в дальний угол не улетает. Перетаскивать его
        # за «заголовок» невозможно: заголовка нет — окно без рамки,
        # как вся Напоминалка
        self.update_idletasks()
        width = self.winfo_reqwidth()
        height = self.winfo_reqheight()
        self._pin_xy = self._near_cursor(width, height, anchor)
        self.geometry("+{0}+{1}".format(*self._pin_xy))
        self.grab_set()
        self.focus_force()
        # только что показанное окно некоторые системы успевают
        # подвить по своим правилам менеджера окон — повторный
        # запрос возвращает календарь на место, к курсору
        self.after_idle(self._pin_geometry)

    def _load_initial(self, initial):
        """Открыть с готовым выбором — «изменить выбор» вместо пустого.

        В режиме периода initial — пара меток времени (начало, конец)
        из строки «Период:»; календарь раскрывается на месяц начала,
        обе даты подсвечены, время — то, что выбиралось в прошлый раз.
        В режиме «Периодичности» initial — ОДНА метка якоря: прежний
        день подсвечен, время прежнее — менять удобно, не заводя
        заново.
        """
        if not initial:
            return
        try:
            if self.single:
                moment = _dt.datetime.fromtimestamp(
                    float(initial) + util.display_zone_min() * 60,
                    _dt.timezone.utc)
            else:
                start_ts, end_ts = float(initial[0]), float(initial[1])
                if end_ts < start_ts:
                    start_ts, end_ts = end_ts, start_ts
                start = _dt.datetime.fromtimestamp(
                    start_ts + util.display_zone_min() * 60,
                    _dt.timezone.utc)
                end = _dt.datetime.fromtimestamp(
                    end_ts + util.display_zone_min() * 60,
                    _dt.timezone.utc)
                self._range = (start.date(), end.date())
                moment = start
            self._view_year = moment.year
            self._view_month = moment.month
            if self.single:
                self._single_day = moment.date()
            self._hour = max(0, min(23, moment.hour))
            self._minute = max(0, min(59, moment.minute))
        except (TypeError, ValueError, OverflowError):
            pass

    # ---------- появление у курсора ----------
    def _near_cursor(self, width, height, anchor):
        """Точка появления окна: прямо у курсора, НАД ним, если тесно.

        Отсчёт — от настоящей позиции указателя в момент щелчка
        по значку-календарю: календарь открывается прямо там, где
        нажали. Снизу окну не влезть, когда значок в нижней части
        экрана, — тогда календарь раскрывается НАД курсором, а не
        уезжает к дальнему краю экрана, как было раньше.
        """
        try:
            px = self.winfo_pointerx()
            py = self.winfo_pointery()
        except tk.TclError:
            px = py = -1
        if px < 0 or py < 0:
            # позиция указателя недоступна — берём сам значок
            try:
                px = anchor.winfo_rootx() + anchor.winfo_width() // 2
                py = anchor.winfo_rooty() + anchor.winfo_height() // 2
            except tk.TclError:
                px, py = 80, 80
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        margin = 6
        x = px
        y = py + margin
        if y + height > screen_h - 4:
            # снизу не влезло — прямо НАД курсором, нижним краем к нему
            y = py - height - margin
        x = max(4, min(x, screen_w - width - 4))
        y = max(4, min(y, screen_h - height - 4))
        return x, y

    def _pin_geometry(self):
        """Прикрепить окно к рассчитанной точке — контрольный повтор."""
        if self._pin_xy is None:
            return
        try:
            if not self.winfo_exists():
                return
            self.geometry("+{0}+{1}".format(*self._pin_xy))
        except tk.TclError:
            pass

    # ---------- каркас ----------
    def _build(self):
        body = tk.Frame(self, bg=BG, padx=10, pady=8)
        body.pack(fill="both", expand=True, padx=1, pady=1)

        # листание: год «‹‹» «››», месяц «‹» «›» — первая дата
        # выбранного периода при этом никуда не девается
        nav = tk.Frame(body, bg=BG)
        nav.pack(fill="x")
        FlatButton(nav, "chevrons_left", size=22, icon_size=12,
                   color=GLASS["text_soft"], command=self._year_back,
                   tooltip="Год назад", bg=BG).pack(side="left")
        FlatButton(nav, "chevron_left", size=22, icon_size=12,
                   color=GLASS["text_soft"], command=self._month_back,
                   tooltip="Месяц назад", bg=BG).pack(side="left")
        self._month_label = tk.Label(nav, text="", font=theme.font(11,
                                 bold=True), bg=BG, fg=GLASS["title_text"],
                                 width=16)
        self._month_label.pack(side="left", fill="x", expand=True)
        FlatButton(nav, "chevron_right", size=22, icon_size=12,
                   color=GLASS["text_soft"], command=self._month_fwd,
                   tooltip="Месяц вперёд", bg=BG).pack(side="left")
        FlatButton(nav, "chevrons_right", size=22, icon_size=12,
                   color=GLASS["text_soft"], command=self._year_fwd,
                   tooltip="Год вперёд", bg=BG).pack(side="left")

        # шапка недели
        week = tk.Frame(body, bg=GLASS["accent_soft"])
        week.pack(fill="x", pady=(8, 1))
        for index, name in enumerate(_WEEKDAYS):
            tk.Label(week, text=name, font=theme.font(8, bold=True),
                     bg=GLASS["accent_soft"], fg=GLASS["title_text"],
                     width=4).grid(row=0, column=index)

        # клетки месяца: шесть строк — любой месяц ложится ровно
        self.grid_frame = tk.Frame(body, bg=GLASS["card_border"])
        self.grid_frame.pack(fill="x")
        self._today = wall_now().date()

        # время: подставлено текущее; щелчок по полю открывает
        # вертикальное меню, свои значения вводятся с клавиатуры.
        # Это время напоминания в ПЕРВЫЙ день периода — или в
        # выбранный день периодичности
        time_row = tk.Frame(body, bg=BG)
        time_row.pack(fill="x", pady=(8, 0))
        tk.Label(time_row, text=texts.PICKER_TIME_LABEL, font=theme.font(10),
                 bg=BG, fg=GLASS["text"]).pack(side="left", padx=(0, 6))
        Tooltip.attach(time_row, texts.PICKER_RECUR_TIME_TIP
                       if self.single else texts.PICKER_TIME_TIP)
        self._hour_var = tk.StringVar(value="")
        self._minute_var = tk.StringVar(value="")
        self._hour_entry = self._time_entry(time_row, self._hour_var,
                                            "hour", self._on_hour_key)
        tk.Label(time_row, text=":", font=theme.font(10, bold=True),
                 bg=BG, fg=GLASS["text"]).pack(side="left")
        self._minute_entry = self._time_entry(time_row, self._minute_var,
                                              "minute", self._on_minute_key)
        Tooltip.attach(self._hour_entry, texts.PICKER_HOUR_TIP)
        Tooltip.attach(self._minute_entry, texts.PICKER_MINUTE_TIP)

        self._summary = tk.Label(body, text="", font=theme.font(9, bold=True),
                                 bg=BG, fg=GLASS["accent"], anchor="w",
                                 justify="left", wraplength=self.WIDTH + 40)
        self._summary.pack(fill="x", pady=(8, 0))

        buttons = tk.Frame(body, bg=BG)
        buttons.pack(fill="x", pady=(8, 0))
        VistaButton(buttons, texts.PICKER_CANCEL, command=self.close,
                    bg=BG).pack(side="right")
        VistaButton(buttons, texts.PICKER_APPLY, command=self._apply,
                    primary=True, bg=BG).pack(side="right", padx=(0, 8))

    def _time_entry(self, parent, var, which, on_key):
        """Поле «часы»/«минуты»: щелчок сразу открывает меню,
        клавиатура принимает свои значения."""
        entry = tk.Entry(parent, textvariable=var, width=2,
                         font=theme.font(10, bold=True), justify="center",
                         bg=GLASS["white"], fg=GLASS["text"], relief="flat",
                         highlightthickness=1,
                         highlightbackground=GLASS["entry_border"],
                         highlightcolor=GLASS["accent"])
        entry.pack(side="left", ipady=2)
        entry.bind("<FocusIn>", lambda e: self._on_time_focus(which))
        entry.bind("<Button-1>",
                   lambda e: self._on_time_click(which), add="+")
        entry.bind("<KeyRelease>", lambda e: on_key())
        entry.bind("<Return>", lambda e: (self._apply(), "break")[1])
        entry.bind("<FocusOut>", lambda e: self._on_time_blur())
        entry.bind("<Escape>", self._on_time_escape)
        # колесо мыши над полем прокручивает открытое меню
        entry.bind("<Button-4>", lambda e: self._menu_wheel(-1))
        entry.bind("<Button-5>", lambda e: self._menu_wheel(1))
        entry.bind("<MouseWheel>", self._menu_wheel_event)
        return entry

    # ---------- меню часов и минут ----------
    def _entry_for(self, which):
        return self._hour_entry if which == "hour" else self._minute_entry

    @staticmethod
    def _select_all(entry):
        try:
            entry.select_range(0, "end")
        except tk.TclError:
            pass

    def _on_time_focus(self, which):
        """Курсор встал в поле: выделить всё и СРАЗУ показать меню."""
        self._select_all(self._entry_for(which))
        self._open_time_menu(which)

    def _on_time_click(self, which):
        """Щелчок по полю: после постановки курсора — всё выделено,
        меню уже открыто."""
        entry = self._entry_for(which)
        entry.after_idle(lambda: self._select_all(entry))
        self._open_time_menu(which)

    def _on_time_blur(self):
        """Поле покинуто: значения — как положено, меню прикрывается;
        пауза даёт щелчку по строке меню успеть первым."""
        self._sync_time_fields()
        self._schedule_menu_close()

    def _on_time_escape(self, _event):
        """Esc при открытом меню закрывает только меню, не окно."""
        if self._time_menu is not None:
            self._close_time_menu()
            return "break"
        return None

    def _open_time_menu(self, which):
        """Вертикальное меню под полем: часы 1–23 или минуты-десятки."""
        if (self._time_menu is not None and self._time_field == which
                and self._time_menu.winfo_exists()):
            return                     # меню этого поля уже открыто
        self._close_time_menu()
        entry = self._entry_for(which)
        if which == "hour":
            # последовательность от 1 до 23 включительно
            values = [(hour, "{0:02d}".format(hour))
                      for hour in range(1, 24)]
            current = self._hour
            on_pick = self._pick_hour_from_menu
        else:
            # минуты по десяткам: 10 20 30 40 50 00
            values = [(int(label), label) for label in _MINUTES]
            current = self._minute
            on_pick = self._pick_minute_from_menu
        self._time_field = which
        self._time_menu = _TimeMenu(self, entry, values, current, on_pick)

    def _close_time_menu(self):
        job = self._time_close_job
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
            self._time_close_job = None
        menu, self._time_menu = self._time_menu, None
        self._time_field = None
        if menu is not None:
            try:
                menu.destroy()
            except tk.TclError:
                pass

    def _schedule_menu_close(self):
        if self._time_close_job is not None:
            try:
                self.after_cancel(self._time_close_job)
            except Exception:
                pass
        self._time_close_job = self.after(
            self.MENU_CLOSE_MS, self._menu_close_now)

    def _menu_close_now(self):
        self._time_close_job = None
        self._close_time_menu()

    def _menu_wheel(self, delta):
        if self._time_menu is not None:
            self._time_menu._scroll(delta)

    def _menu_wheel_event(self, event):
        if self._time_menu is not None and event.delta:
            self._time_menu._scroll(-int(event.delta / 120))

    def _click_outside_menu(self, event):
        """Щелчок по дате, кнопке листания — меню времени закрывается;
        сами поля времени и строки меню его не трогают."""
        if self._time_menu is None:
            return
        widget = event.widget
        if widget is self._hour_entry or widget is self._minute_entry:
            return
        self._close_time_menu()

    def _pick_hour_from_menu(self, value):
        """Час из меню: минуты ставятся «00» — начало часа."""
        self._hour = value
        self._minute = 0
        self._sync_time_fields()
        self._update_summary()
        self._close_time_menu()

    def _pick_minute_from_menu(self, value):
        self._minute = value
        self._sync_time_fields()
        self._update_summary()
        self._close_time_menu()

    # ---------- месяц ----------
    def _show_month(self):
        """Собрать клетки показанного месяца.

        Отмеченная первая дата, обе даты готового периода и день
        периодичности подсвечены даже тогда, когда пользователь ушёл
        листать другие месяцы: вернувшись, он увидит свой выбор.
        Дни внутри периода залиты мягким цветом — границы промежутка
        видны с одного взгляда.
        """
        self._month_label.configure(text="{0} {1}".format(
            texts.PICKER_MONTHS[self._view_month - 1].capitalize(),
            self._view_year))
        for child in self.grid_frame.winfo_children():
            child.destroy()
        self._cells = {}
        first_weekday, days = _cal.monthrange(self._view_year, self._view_month)
        today = self._today
        start_date, end_date = self._range if self._range else (None, None)
        for index in range(42):
            row, column = divmod(index, 7)
            day = index - first_weekday + 1
            if day < 1 or day > days:
                tk.Label(self.grid_frame, text="", bg=GLASS["white"],
                         width=4, height=1).grid(row=row, column=column)
                continue
            date = _dt.date(self._view_year, self._view_month, day)
            is_anchor = self._anchor == date or self._single_day == date
            is_edge = date in (start_date, end_date)
            inside = (start_date is not None and start_date < date < end_date)
            is_today = date == today
            if is_anchor or is_edge:
                bg = GLASS["accent"]
            elif inside:
                bg = GLASS["accent_soft"]
            else:
                bg = GLASS["white"]
            label = tk.Label(
                self.grid_frame, text=str(day), width=4, height=1,
                font=theme.font(9, bold=is_anchor or is_edge or is_today),
                bg=bg,
                fg=GLASS["white"] if is_anchor or is_edge
                else GLASS["accent"] if is_today else GLASS["text"],
                cursor="hand2")
            label.grid(row=row, column=column)
            label.bind("<Button-1>",
                       lambda e, d=date: self._pick_day(d))
            label.bind("<Enter>", lambda e, d=date, w=label:
                       self._hover_day(w, d, True))
            label.bind("<Leave>", lambda e, d=date, w=label:
                       self._hover_day(w, d, False))
            self._cells[date] = label

    def _hover_day(self, widget, date, enter):
        if self._anchor == date or self._single_day == date \
                or (self._range and date in self._range):
            return
        try:
            widget.configure(
                bg=GLASS["chip_hover"] if enter else GLASS["white"])
        except tk.TclError:
            pass

    def _pick_day(self, date):
        """Щелчок по дню — шаг выбора.

        Режим «Периодичности»: ЛЮБОЙ щелчок по дате выбирает ЕЁ —
        первый день повторяющегося напоминания. Передумать — щёлкните
        другую дату: выбор заменится, закрывать календарь не нужно.
        Повторный щелчок по той же дате ничего не меняет.

        Режим «Периода»: период всегда единый — щёлкнутая дата
        и следующая за ней вторая дата образуют НОВЫЙ промежуток,
        от меньшей даты к большей включительно. Ошибся в начале
        или в конце — не нужно закрывать календарь и открывать его
        заново: любой щелчок по другой дате тут же начинает выбор
        нового периода (прежний промежуток уходит целиком,
        «выкалывание» отдельных дат из готового периода невозможно).
        Первый щелчок запоминается при любом листании месяцев и лет.
        Повторный щелчок по той же дате ничего не меняет — случайное
        нажатие не теряет выбор.
        """
        self._close_time_menu()
        if self.single:
            self._single_day = date
        elif self._anchor is not None and date != self._anchor:
            # второй щелчок по другой дате — новый период готов
            self._range = (min(self._anchor, date),
                           max(self._anchor, date))
            self._anchor = None
        else:
            # первый щелчок — первая дата нового периода; прежний
            # готовый период (если был) уходит целиком
            self._anchor = date
            self._range = None
        self._warn = False
        self._show_month()
        self._update_summary()

    def _year_back(self):
        self._close_time_menu()
        self._view_year -= 1
        self._show_month()

    def _year_fwd(self):
        self._close_time_menu()
        self._view_year += 1
        self._show_month()

    def _month_back(self):
        self._close_time_menu()
        self._view_month -= 1
        if self._view_month < 1:
            self._view_month = 12
            self._view_year -= 1
        self._show_month()

    def _month_fwd(self):
        self._close_time_menu()
        self._view_month += 1
        if self._view_month > 12:
            self._view_month = 1
            self._view_year += 1
        self._show_month()

    # ---------- время с клавиатуры ----------
    def _on_hour_key(self):
        raw = self._hour_var.get()
        digits = field_digits(raw)
        if digits != raw:
            self._hour_var.set(digits)
            try:
                self._hour_entry.icursor("end")
            except tk.TclError:
                pass
        value = typed_time_value(digits, 0, 23)
        if value is not None:
            self._hour = value
        if self._time_field == "hour" and self._time_menu is not None:
            self._time_menu.set_current(self._hour)
        self._update_summary()

    def _on_minute_key(self):
        raw = self._minute_var.get()
        digits = field_digits(raw)
        if digits != raw:
            self._minute_var.set(digits)
            try:
                self._minute_entry.icursor("end")
            except tk.TclError:
                pass
        # свои минуты — без округления к десяткам: 52 останется 52
        value = typed_time_value(digits, 0, 59)
        if value is not None:
            self._minute = value
        if self._time_field == "minute" and self._time_menu is not None:
            self._time_menu.set_current(self._minute)
        self._update_summary()

    def _sync_time_fields(self):
        self._hour_var.set("{0:02d}".format(self._hour))
        self._minute_var.set("{0:02d}".format(self._minute))

    # ---------- итог ----------
    def _moment_label(self, date):
        """«1 января 2027 г., 14:30» — дата с выбранным временем."""
        return "{0}, {1:02d}:{2:02d}".format(
            _day_label(date), self._hour, self._minute)

    def _start_moment(self):
        """Первый день периода с выбранным временем — момент напоминания."""
        if self._range is None:
            return None
        start_date = self._range[0]
        return _dt.datetime(start_date.year, start_date.month, start_date.day,
                            self._hour, self._minute)

    def _update_summary(self):
        if self.single:
            if self._single_day is not None:
                self._summary.configure(
                    fg=GLASS["danger"] if self._warn else GLASS["accent"],
                    text=texts.PICKER_RECUR_SELECTED.format(
                        start=self._moment_label(self._single_day)))
            else:
                # красная просьба — пока дата не выбрана
                self._summary.configure(
                    fg=GLASS["danger"],
                    text=texts.PICKER_RECUR_FIRST_DAY)
            return
        if self._range is not None:
            start_date, end_date = self._range
            self._summary.configure(
                fg=GLASS["danger"] if self._warn else GLASS["accent"],
                text=texts.PICKER_RANGE_SUMMARY.format(
                    start=self._moment_label(start_date),
                    end=self._moment_label(end_date)))
            return
        if self._anchor is not None:
            self._summary.configure(
                fg=GLASS["danger"] if self._warn else GLASS["text"],
                text=texts.PICKER_ANCHOR_SUMMARY.format(
                    start=self._moment_label(self._anchor)))
            return
        self._summary.configure(
            fg=GLASS["danger"] if self._warn else GLASS["text_soft"],
            text=texts.PICKER_EMPTY_SUMMARY)

    def _apply(self):
        """«Выбрать» — выбор готов; без даты красная подсказка.

        В режиме «Периодичности» достаточно ОДНОЙ даты и времени —
        календарь отдаёт метку якоря, а панель решает, нужно ли
        подтверждение февральского предупреждения (дни 29–31).
        В режиме «Периода» одной даты мало: период — это «С … ПО …»,
        окно не закрывается, пока не щёлкнуты обе даты (порядок любой).
        """
        if self.single:
            if self._single_day is None:
                self._close_time_menu()
                self._warn = True
                self._update_summary()
                self.bell()
                return
            moment = _dt.datetime(self._single_day.year,
                                 self._single_day.month,
                                 self._single_day.day,
                                 self._hour, self._minute)
            # якорь — РОВНО выбранный день и час, без подтягивания
            # к «сейчас»: прошедшее время уводит ПЕРВОЕ напоминание
            # на следующий срок, но якорь расписания остаётся честным
            ts = scheduler.wall_to_stamp(
                moment.replace(tzinfo=_dt.timezone.utc))
            callback = self.on_pick
            self.on_pick = None
            self.close()
            if callback is not None:
                callback(ts)
            return
        if self._range is None:
            # подчеркнуть требование: нужны ДВЕ даты
            self._close_time_menu()
            self._warn = True
            self._update_summary()
            self.bell()
            return
        remind_at, period_end = scheduler.period_range_remind_at(
            self._start_moment(), self._range[1])
        callback = self.on_pick
        self.on_pick = None          # двойной щелчок не должен сработать дважды
        self.close()
        if callback is not None:
            callback(remind_at, period_end)

    def close(self):
        self._close_time_menu()
        try:
            self.app.unregister_picker(self)
        except Exception:
            pass
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()
