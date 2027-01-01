# -*- coding: utf-8 -*-
"""Главная панель: список задач, ввод, вкладки, поиск, теги, завершение."""
import time
import tkinter as tk
from tkinter import messagebox

import calendar_picker
import chrome
import debug_gen
import fade
import ical
import model
import scheduler
import texts
import theme
import util
import widgets
from widgets import (FlatButton, IconLabel, LinkLabel, OrbButton,
                     PlaceholderEntry, PillChip, PriorityDot, TabChip,
                     TagPill, TextChip, Tooltip, VistaButton, _image)

GLASS = theme.COLORS

# «Календарь» — первая вкладка: расписание дня открывается
# сразу, задачи и события чётко разделены
_TAB_KEYS = ("calendar", "active", "completed", "tags")
_FILTER_KEYS = ("all", "done", "cancelled")

# Открытие и закрытие панели — мягкое проявление прозрачности, как
# у окон Windows (его считает системный композитор, поэтому движение
# идеально ровное). Переключение вкладок и фильтров — мгновенное:
# список собирается «за кадром» и одним кадром заменяет прежний,
# окно сразу принимает итоговый размер. Пошаговая подгонка размера
# и въезд списка боковым сдвигом убраны: Tk перерисовывает их
# заметными рывками — именно это выглядело некрасиво.


class Panel(tk.Toplevel):
    """Прикреплённая к краю экрана панель задач."""

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.visible = False
        self.tab = "calendar"
        self.completed_filter = "all"    # all | done | cancelled | meetings
        self.confirming = {}        # id задачи -> 'done' | 'cancel'
        self.postponing = set()     # id задач с открытым блоком переноса
        self.pending_priority = {}  # id задачи -> выбранный приоритет переноса
        self.drafts = {}            # id задачи -> черновик комментария
        self._focus_comment = None
        self._anchor_y = None       # верхний край: панель не «прыгает» вживую
        self._shown = 0
        self._total = 0
        self._list_item = None     # window-элемент холста с текущим списком
        self.fader = fade.Fader(self)   # проявление/растворение окна
        self._tab_pack_sig = None  # раскладка ряда вкладок не изменилась
        self.scroll_canvas = None
        self.cal_status = None      # строка состояния вкладки «Календарь»
        self.cal_view = "today"    # перспектива: сегодня/завтра/неделя
        self.debug_visible = False  # панель отладки над полем ввода
        self._debug_status_job = None
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=GLASS["border"])
        self._build()
        self.bind("<Escape>", self._on_escape)
        self.withdraw()
        # итоги фоновой проверки календаря приходят сюда — вкладка
        # «Календарь» обновляется сразу после синхронизации
        self.app.sync.on_status(self._on_sync_status)

    # ---------- каркас ----------
    def _build(self):
        import chrome
        self.chrome = chrome.Chrome(self, GLASS["border"],
                                    "#D9EBF9", "#CFE4F6")
        self.border = tk.Frame(self, bg=GLASS["border"], padx=1, pady=1)
        self.border.pack(fill="both", expand=True)
        self.content = tk.Frame(self.border, bg=GLASS["glass_top"])
        self.content.pack(fill="both", expand=True)
        self._build_header()
        self._build_input()
        self._build_tabs()
        self._build_search()
        self._build_footer()
        self._build_list()
        self._build_cal_bar()
        self._build_debug_frame()
        self._sync_debug_frame()

    def _build_header(self):
        self.header = tk.Canvas(self.content, height=42, highlightthickness=0,
                                bg=GLASS["glass_top"])
        self.header.pack(fill="x")
        self.header.bind("<Configure>", lambda e: self._paint_header())
        self.btn_plus = FlatButton(self.header, "plus", size=28, icon_size=16,
                                   color=GLASS["text"],
                                   command=self.toggle_input,
                                   tooltip=texts.BUTTON_ADD_TIP,
                                   bg=GLASS["glass_top"])
        self.btn_gear = FlatButton(self.header, "gear", size=28, icon_size=16,
                                   color=GLASS["text"],
                                   command=self.open_settings,
                                   tooltip=texts.BUTTON_SETTINGS_TIP,
                                   bg=GLASS["glass_top"])
        # выход из программы — на уровне кнопок «создать задачу» и
        # «настройки», нежно-алый значок питания: закрывать программу
        # через настройки или диспетчер задач больше не нужно
        self.btn_exit = FlatButton(self.header, "power", size=28,
                                   icon_size=16, color=GLASS["exit_soft"],
                                   command=self._exit_app,
                                   tooltip=texts.BUTTON_EXIT_TIP2,
                                   bg=GLASS["glass_top"])
        self.btn_hide = FlatButton(self.header, "chevrons_right", size=28,
                                   icon_size=16, color=GLASS["text"],
                                   command=self.hide,
                                   tooltip=texts.BUTTON_HIDE_TIP,
                                   bg=GLASS["glass_top"])
        self._hw_plus = self.header.create_window(0, 0, window=self.btn_plus,
                                                  anchor="w")
        self._hw_gear = self.header.create_window(0, 0, window=self.btn_gear,
                                                  anchor="w")
        # выход — СЛЕВА, рядом с «параметрами»-шестерёнкой: у правого
        # края живёт «свернуть», и соседство двух кнопок путало —
        # вместо сворачивания закрывали программу целиком
        self._hw_exit = self.header.create_window(0, 0, window=self.btn_exit,
                                                  anchor="w")
        self._hw_hide = self.header.create_window(0, 0, window=self.btn_hide,
                                                  anchor="e")

    def _paint_header(self):
        import assets as assets_mod
        width = self.header.winfo_width()
        height = self.header.winfo_height()
        if width < 10:
            return
        img = widgets._image(
            "hdrv2_{0}x{1}".format(width, height),
            lambda: assets_mod.header_strip(width, height, "panel"))
        # Перерисовываем только фон (тег "bg"). Окна кнопок («+»,
        # настройки, свернуть) — элементы canvas без тега: delete("all")
        # их стирал, и кнопки пропадали с экрана.
        self.header.delete("bg")
        self.header._nap_keep = img
        self.header.create_image(0, 0, anchor="nw", image=img, tags="bg")
        # заголовок: тёмный текст, мягкая белая подсветка под ним;
        # начинается за кнопками «+», «параметры» и «выход»
        self.header.create_text(104 + 1, height // 2 + 1,
                                text=texts.PANEL_TITLE, anchor="w",
                                font=theme.font(11, bold=True),
                                fill="#FFFFFF", tags="bg")
        self.header.create_text(104, height // 2, text=texts.PANEL_TITLE,
                                anchor="w", font=theme.font(11, bold=True),
                                fill=GLASS["title_text"], tags="bg")
        self.header.coords(self._hw_plus, 8, height // 2)
        self.header.coords(self._hw_gear, 40, height // 2)
        # выход — слева, сразу за «параметрами»: подальше от «свернуть»
        # у правого края, чтобы случайный щелчок не закрыл программу
        self.header.coords(self._hw_exit, 72, height // 2)
        self.header.coords(self._hw_hide, width - 8, height // 2)

    def _build_input(self):
        bg = GLASS["input_bg"]
        self.input_frame = tk.Frame(self.content, bg=bg, highlightthickness=1,
                                    highlightbackground=GLASS["entry_border"])
        row1 = tk.Frame(self.input_frame, bg=bg)
        row1.pack(fill="x", padx=10, pady=(10, 4))
        self.priority_dots = {}
        for priority in model.PRIORITIES:
            dot = PriorityDot(row1, priority, size=18, bg=bg,
                              command=self._pick_priority,
                              tooltip=texts.PRIORITY_TIPS[priority])
            dot.pack(side="left", padx=2)
            self.priority_dots[priority] = dot
        # надписи «Приоритет» больше нет: три кружка говорят сами за себя,
        # а всё освободившееся место отдано полю ввода задачи
        self.btn_add = OrbButton(row1, "blue", size=22, icon="plus",
                                 command=self.add_task,
                                 tooltip=texts.BUTTON_ADD_TIP, bg=bg)
        self.btn_add.pack(side="right")

        self.entry = PlaceholderEntry(row1, placeholder=texts.INPUT_PLACEHOLDER,
                                      font=theme.font(10), bg=GLASS["white"],
                                      fg=GLASS["text"], relief="flat",
                                      highlightthickness=1,
                                      highlightbackground=GLASS["entry_border"],
                                      highlightcolor=GLASS["accent"])
        self.entry.pack(side="left", fill="x", expand=True, padx=(8, 6),
                        ipady=3)
        self.entry.bind("<Return>", lambda e: self.add_task())

        self.chip_rows_frame = tk.Frame(self.input_frame, bg=bg)
        self.chip_rows_frame.pack(fill="x", padx=8)
        self.chips = {}
        # «Доп. параметры» свернуты по умолчанию: быстрые метки
        # «Напомнить:» закрывают нужды обычной задачи, а глубокая
        # настройка («В течении», «Период», «Периодичность») ждёт
        # за одной кнопкой — прямо под «Напомнить:»
        self._extras_open = False
        self._build_time_chips()

        row_tags = tk.Frame(self.input_frame, bg=bg)
        row_tags.pack(fill="x", padx=10, pady=(2, 2))
        IconLabel(row_tags, "hash", size=12, color=GLASS["search_icon"],
                  bg=bg).pack(side="left")
        self.tags_entry = PlaceholderEntry(
            row_tags, placeholder=texts.TAGS_PLACEHOLDER,
            font=theme.font(9), bg=GLASS["white"], fg=GLASS["text"],
            relief="flat", highlightthickness=1,
            highlightbackground=GLASS["entry_border"],
            highlightcolor=GLASS["accent"])
        self.tags_entry.pack(side="left", fill="x", expand=True,
                             padx=(5, 0), ipady=2)
        self.tags_entry.bind("<Return>", lambda e: self.add_task())

        row3 = tk.Frame(self.input_frame, bg=bg)
        row3.pack(fill="x", padx=10, pady=(3, 8))
        tk.Label(row3, text=texts.INPUT_HINT, font=theme.font(8), bg=bg,
                 fg=GLASS["text_soft"]).pack(side="left")
        self.input_visible = False
        self._sync_input_state()

    def _build_time_chips(self):
        """Строки выбора напоминания новой задачи.

        «Напомнить:» — быстрые метки-радио (одна выбрана всегда:
        варианта «не напоминать» больше нет — Напоминалка без
        напоминания не имеет смысла). Сразу под ними — кнопка
        «Доп. параметры»: раскрывает глубокую настройку — «В течении:»
        (число дней, применяется Enter-ом), «Период:» (календарь на
        две даты) и «Периодичность:» (повтор каждую неделю или каждый
        месяц). Параметр настраивается ОДИН: выбор нового снимает
        прежний, вместе они не живут. Метки «Напомнить:» при этом
        просто не учитываются.
        """
        bg = GLASS["input_bg"]
        for child in self.chip_rows_frame.winfo_children():
            child.destroy()
        self.chips = {}
        avail = max(150, int(self.app.settings["panel_width"]) - 56)
        items = []
        for key in texts.CHIP_ORDER:
            tip = texts.CHIP_TOMORROW_HINT if key == "tomorrow" else None
            items.append((texts.CHIP_LABELS[key], key, self._pick_chip, tip))
        chips = widgets.pack_chip_rows(self.chip_rows_frame, bg, items, avail,
                                       label_text=texts.CHIP_ROW_TITLE,
                                       row_pady=(2, 2))
        for chip in chips:
            self.chips[chip.key] = chip
        # кнопка «Доп. параметры» — сразу под «Напомнить:»
        self._extras_row = tk.Frame(self.chip_rows_frame, bg=bg)
        self._extras_row.pack(fill="x", padx=8, pady=(3, 2))
        self._extras_chip = widgets.TextChip(
            self._extras_row, texts.EXTRAS_LABEL, key="extras",
            bg=bg, command=self._toggle_extras,
            tooltip=texts.EXTRAS_TIP)
        self._extras_chip.pack(side="left")
        # свёрнутый блок: три строки глубокой настройки внутри одной
        # рамки — она и прячет их, и показывает, одним движением
        self._extras_frame = tk.Frame(self.chip_rows_frame, bg=bg)
        # красная строка «Не корректный выбор» — создаётся сразу,
        # показывается только когда есть что сказать
        self._input_warn = tk.Label(
            self._extras_frame, text="", font=theme.font(8), bg=bg,
            fg=GLASS["danger"], anchor="w", justify="left",
            wraplength=max(150, avail))
        self._within_bad = False
        self._build_within_row(self._extras_frame, bg)
        self._build_period_row(self._extras_frame, bg)
        self._build_recur_row(self._extras_frame, bg)
        self._sync_extras_state()
        self._sync_input_state()
        self._sync_period_state()
        self._sync_recur_state()
        self._sync_input_warn()

    def _toggle_extras(self, _key=None):
        """Кнопка «Доп. параметры»: раскрыть/свернуть глубокую настройку."""
        self._extras_open = not self._extras_open
        self._sync_extras_state()
        if self.visible:
            self._layout()

    def _sync_extras_state(self):
        """Вид блока «Доп. параметры» — по состоянию кнопки.

        Свёрнут: строки «В течении», «Периода» и «Периодичности»
        спрятаны целиком. Кнопка при этом подсвечивается синим, если
        внутри что-то настроено, — свёрнутый выбор не потеряется
        молча. Раскрыт: строки на виду, кнопка держит синий овал.
        """
        frame = getattr(self, "_extras_frame", None)
        chip = getattr(self, "_extras_chip", None)
        if frame is None or not frame.winfo_exists():
            return
        configured = (self.app.input_within is not None
                      or self.app.input_period is not None
                      or self.app.input_recur is not None)
        if chip is not None and chip.winfo_exists():
            chip.set_selected(self._extras_open or configured)
        if self._extras_open:
            if frame.winfo_manager() != "pack":
                frame.pack(fill="x", after=self._extras_row)
        else:
            if frame.winfo_manager() == "pack":
                frame.pack_forget()

    def _build_within_row(self, parent, bg):
        """Строка «В течении:» — число дней; Enter применяет выбор.

        Строка живёт только при создании задачи: это способ завести
        напоминание на несколько дней вперёд, а не свойство готовой
        задачи. Кнопки «Ок» нет: Enter в поле — и есть подтверждение.
        Пустое поле и Enter снимают выбор; неверное число — красная
        строка под «Напомнить:».
        """
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", padx=8, pady=(2, 2))
        self._within_row = row
        tk.Label(row, text=texts.WITHIN_LABEL, font=theme.font(9), bg=bg,
                 fg=GLASS["text_soft"]).pack(side="left")
        entry = PlaceholderEntry(row, placeholder=texts.WITHIN_PLACEHOLDER,
                                 font=theme.font(9), width=2,
                                 bg=GLASS["white"], fg=GLASS["text"],
                                 relief="flat", highlightthickness=1,
                                 highlightbackground=GLASS["entry_border"],
                                 highlightcolor=GLASS["accent"])
        entry.pack(side="left", padx=(4, 0), ipady=1)
        Tooltip.attach(entry, texts.WITHIN_TIP)
        tk.Label(row, text=texts.WITHIN_DAYS_SUFFIX, font=theme.font(9),
                 bg=bg, fg=GLASS["text_soft"]).pack(
            side="left", padx=(3, 0))

        def apply_days():
            raw = (entry.value() or "").strip()
            if not raw:
                # пустое поле и Enter — снять выбор срока
                self.app.input_within = None
                self._within_bad = False
                self._sync_period_state()
                self._sync_input_warn()
                return
            try:
                days = int(raw)
            except ValueError:
                days = None
            if days is None or not (
                    scheduler.WITHIN_DAYS_MIN
                    <= days <= scheduler.WITHIN_DAYS_MAX):
                self._within_bad = True
                self._sync_input_warn()
                return
            # «Доп. параметры» дают настроить ОДИН параметр: выбор
            # «В течении» снимает «Период» и «Периодичность»
            self.app.input_within = days
            self.app.input_period = None
            self.app.input_recur = None
            self._within_bad = False
            self._sync_period_state()
            self._sync_recur_state()
            self._sync_input_warn()

        entry.bind("<Return>", lambda e: (apply_days(), "break")[1])
        self._within_entry = entry
        # значок-крестик снимает срок одним щелчком
        self._within_clear = FlatButton(
            row, "close", size=20, icon_size=11,
            color=GLASS["text_soft"], bg=bg,
            command=self._clear_within, tooltip=texts.WITHIN_CLEAR_TIP)

    def _build_recur_row(self, parent, bg):
        """Строка «Периодичность:» — повтор напоминания каждую неделю
        или каждый месяц.

        Кнопки «Неделя» и «Месяц» — как все метки выбора: нажатая
        заключается в синий овал. Нажатие открывает тот же календарь,
        что и у «Периода», только дату щёлкают ОДНУ — первый день
        повторяющегося напоминания; время — теми же меню часов и минут,
        подтверждение — кнопкой «Выбрать». Выбранное расписание
        показывается меткой СТРОКОЙ НИЖЕ: вместе с «Неделей» и «Месяцем»
        в одну строку полная подпись не влезает — а обрезать её нельзя;
        щелчок по метке снова открывает календарь — желание изменить,
        а крестик снимает выбор.
        """
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", padx=8, pady=(2, 2))
        self._recur_row = row
        tk.Label(row, text=texts.RECUR_LABEL, font=theme.font(9), bg=bg,
                 fg=GLASS["text_soft"]).pack(side="left", padx=(0, 4))
        self._recur_week_chip = TextChip(
            row, texts.RECUR_WEEK_CHIP, key="recur_week", bg=bg,
            command=self._recur_chip_pressed, tooltip=texts.RECUR_WEEK_TIP)
        self._recur_week_chip.pack(side="left", padx=(0, 2))
        self._recur_month_chip = TextChip(
            row, texts.RECUR_MONTH_CHIP, key="recur_month", bg=bg,
            command=self._recur_chip_pressed, tooltip=texts.RECUR_MONTH_TIP)
        self._recur_month_chip.pack(side="left", padx=(0, 2))
        # метка выбранного расписания — отдельной строкой ниже:
        # «каждую неделю: вторник, 14:30» плюс крестик снятия
        self._recur_state = tk.Frame(parent, bg=bg)

    def _recur_chip_pressed(self, key):
        """Нажатие «Неделя»/«Месяц» — открыть календарь на одну дату.

        Повторное нажатие при выбранном расписании — тоже календарь:
        с прежним днём и временем, менять удобно, не заводя заново.
        """
        kind = "week" if key == "recur_week" else "month"
        self._open_recur_picker(kind)

    def _open_recur_picker(self, kind, anchor=None):
        """Календарь «Периодичности» — у кнопки или у метки расписания."""
        initial = None
        if self.app.input_recur is not None \
                and self.app.input_recur[0] == kind:
            initial = float(self.app.input_recur[1])
        anchor = anchor if anchor is not None else self._recur_state
        calendar_picker.DatePicker(
            self.app, anchor, lambda ts, k=kind: self._recur_picked(k, ts),
            initial=initial, single=True)

    def _recur_picked(self, kind, ts):
        """Календарь закрыт с днём: расписание ложится на новую задачу.

        Дни 29–31 у «Месяца» честно предупреждают про февраль —
        маленькое окно с кнопкой «Подтверждаю» прямо у программы.
        Подтвердил — расписание принято; отказался (Esc, закрытие) —
        ничего не ставится, календарь можно открыть заново.
        """
        ts = float(ts)
        day = scheduler.wall_day_of(ts)
        if kind == "month" and day >= 29:
            self._build_recur_ask(kind, ts)
            return
        self._apply_recur(kind, ts)

    def _apply_recur(self, kind, ts):
        """Расписание принято: «Периодичность» выбрана, остальные
        глубокие параметры сняты — настраивается только один."""
        self.app.input_recur = (kind, float(ts))
        self.app.input_within = None
        self.app.input_period = None
        self._within_bad = False
        self._sync_period_state()
        self._sync_recur_state()
        self._sync_input_warn()

    def _change_recur(self):
        """Щелчок по метке расписания — желание ИЗМЕНИТЬ его.

        Снова открывается календарь — с прежним днём и временем;
        случайный щелчок по метке ничего не стирает. Снимается
        периодичность крестиком рядом с меткой.
        """
        kind = self.app.input_recur[0] if self.app.input_recur else "week"
        self._open_recur_picker(kind, self._recur_state)

    def _clear_recur(self):
        """Снять выбранную периодичность — крестик у метки расписания."""
        self.app.input_recur = None
        self._sync_recur_state()
        self._sync_extras_state()

    def _sync_recur_state(self):
        """Вид строки «Периодичности:» — по состоянию выбора."""
        week = getattr(self, "_recur_week_chip", None)
        month = getattr(self, "_recur_month_chip", None)
        recur = self.app.input_recur
        if week is not None and week.winfo_exists():
            week.set_selected(recur is not None and recur[0] == "week")
        if month is not None and month.winfo_exists():
            month.set_selected(recur is not None and recur[0] == "month")
        frame = getattr(self, "_recur_state", None)
        if frame is None or not frame.winfo_exists():
            return
        for child in frame.winfo_children():
            child.destroy()
        if recur is None:
            # расписания нет — строка-метка уходит целиком, окно
            # подстраивается под сжавшуюся форму
            frame.pack_forget()
            if self.visible:
                self._layout()
            return
        kind, anchor = recur[0], float(recur[1])
        when = scheduler.recur_when_label(kind, anchor)
        template = texts.RECUR_STATE_WEEK if kind == "week" \
            else texts.RECUR_STATE_MONTH
        # метка живёт отдельной строкой под «Периодичность:»: полная
        # подпись «каждую неделю: воскресенье, 14:30» в строку с
        # кнопками не влезает — а резать её нельзя
        if frame.winfo_manager() != "pack":
            frame.pack(fill="x", padx=8, pady=(0, 2),
                       after=self._recur_row)
        TextChip(frame, template.format(when=when), key="recur",
                 selected=True,
                 command=lambda _key: self._change_recur(),
                 tooltip=texts.RECUR_SET_TIP.format(when=when),
                 bg=frame.cget("bg")).pack(side="left")
        FlatButton(frame, "close", size=18, icon_size=10,
                   color=GLASS["text_soft"], bg=frame.cget("bg"),
                   command=self._clear_recur,
                   tooltip=texts.RECUR_CLEAR_TIP).pack(
            side="left", padx=(4, 0))
        # форма выросла или сжалась — окно обязано подстроиться,
        # иначе канва списка сжимается и режет последнюю строку вкладки
        if self.visible:
            self._layout()

    def _build_recur_ask(self, kind, ts):
        """Маленькое окно-предупреждение про февраль — у программы.

        Дни 29–31 у «Месяца» есть не в каждом месяце: в феврале
        напоминание придёт 28-го числа (29-го в високосный год).
        Пользователь должен знать это ЗАРАНЕЕ и подтвердить — кнопкой
        «Подтверждаю»; Esc или закрытие — отказ, ничего не ставится.
        """
        ask = getattr(self, "_recur_ask", None)
        if ask is not None:
            try:
                if ask.winfo_exists():
                    ask.lift()
                    ask.focus_force()
                    return
            except Exception:
                pass
        ask = tk.Toplevel(self)
        ask.withdraw()
        ask.title(texts.RECUR_WARN_TITLE)
        ask.configure(bg=GLASS["border"])
        ask.resizable(False, False)
        ask.attributes("-topmost", True)
        ask.protocol("WM_DELETE_WINDOW", self._recur_ask_close)
        chrome.Chrome(ask, GLASS["border"], GLASS["glass_top"],
                      GLASS["glass_bottom"])
        body = tk.Frame(ask, bg=GLASS["white"], padx=20, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(body, text=texts.RECUR_WARN_TITLE,
                 font=theme.font(10, bold=True), bg=GLASS["white"],
                 fg=GLASS["title_text"]).pack(anchor="w", pady=(0, 6))
        tk.Label(body,
                 text=texts.RECUR_WARN_TEXT.format(
                     date=util.human_day_time(ts),
                     day=scheduler.wall_day_of(ts)),
                 font=theme.font(9), bg=GLASS["white"], fg=GLASS["text"],
                 justify="left", wraplength=280).pack(anchor="w")
        buttons = tk.Frame(body, bg=GLASS["white"])
        buttons.pack(pady=(14, 0))
        VistaButton(buttons, texts.RECUR_WARN_OK,
                    command=lambda: self._recur_ask_ok(kind, ts),
                    primary=True).pack(side="left", padx=5)
        # Enter — подтвердить, Esc — отказаться; вопрос не переживает
        # скрытие панели (свернуть панель — вопрос уходит вместе с ней)
        ask.bind("<Return>", lambda e: self._recur_ask_ok(kind, ts))
        ask.bind("<Escape>", lambda e: (self._recur_ask_close(), "break")[1])
        self.bind("<Unmap>", self._recur_ask_close, add="+")
        ask.update_idletasks()
        # предупреждение — над серединой панели, целиком на экране
        width = max(ask.winfo_reqwidth(), 320)
        height = ask.winfo_reqheight()
        x = self.winfo_rootx() + (self.winfo_width() - width) // 2
        y = self.winfo_rooty() + (self.winfo_height() - height) // 2
        x = max(0, min(x, ask.winfo_screenwidth() - width))
        y = max(0, min(y, ask.winfo_screenheight() - height))
        ask.geometry("{0}x{1}+{2}+{3}".format(width, height, x, y))
        ask.deiconify()
        ask.grab_set()
        ask.focus_force()
        self._recur_ask = ask
        return ask

    def _recur_ask_ok(self, kind, ts):
        """«Подтверждаю» — февральский график принят."""
        self._recur_ask_close()
        self._apply_recur(kind, ts)

    def _recur_ask_close(self, _event=None):
        """Убрать окно-предупреждение, если оно открыто."""
        ask = getattr(self, "_recur_ask", None)
        self._recur_ask = None
        if ask is not None:
            try:
                ask.grab_release()
                ask.destroy()
            except Exception:
                pass

    def _build_period_row(self, parent, bg):
        """Строка «Период:» — календарь на ДВЕ даты: С и ПО.

        Период задаётся при создании задачи — и больше нигде.
        Щелчок по значку-календарю открывает месяц: пользователь
        щёлкает две даты — начало и конец, порядок не важен; между
        щелчками можно листать год и месяц — первая дата запоминается.
        Выбранный период показывается меткой: щелчок по ней снова
        открывает календарь — желание изменить период, а не снять его;
        снимается период крестиком рядом с меткой.
        """
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", padx=8, pady=(2, 2))
        tk.Label(row, text=texts.PERIOD_LABEL, font=theme.font(9), bg=bg,
                 fg=GLASS["text_soft"]).pack(side="left", padx=(0, 4))
        btn_calendar = FlatButton(row, "calendar", size=22, icon_size=13,
                                  color=GLASS["accent"], bg=bg,
                                  command=self._open_period_picker,
                                  tooltip=texts.PERIOD_TIP)
        btn_calendar.pack(side="left")
        self._period_state = tk.Frame(row, bg=bg)
        self._period_state.pack(side="left", padx=(6, 0))

    def _open_period_picker(self, anchor=None):
        """Открыть календарь «Периода» — у значка или у метки периода.

        Если период уже выбран, календарь открывается с ним: обе даты
        подсвечены, время прежнее — менять выбор можно, не заводя
        его заново с нуля.
        """
        anchor = anchor if anchor is not None else self._period_state
        calendar_picker.DatePicker(self.app, anchor, self._period_picked,
                                   initial=self.app.input_period)

    def _period_picked(self, ts, period_end):
        """Календарь закрыт с выбором: период ложится на новую задачу.

        «Доп. параметры» дают настроить ОДИН параметр: выбор «Периода»
        снимает «В течении» и «Периодичность».
        """
        self.app.input_period = (float(ts), float(period_end))
        self.app.input_within = None
        self.app.input_recur = None
        self._within_bad = False
        self._sync_period_state()
        self._sync_recur_state()
        self._sync_input_warn()

    def _change_period(self):
        """Щелчок по метке периода — желание ИЗМЕНИТЬ его.

        Снова открывается календарь — с уже выбранным периодом;
        случайный щелчок по метке больше не стирает выбор.
        Снимается период только крестиком рядом с меткой.
        """
        self._open_period_picker(self._period_state)

    def _clear_within(self):
        """Снять срок «В течении» — значок-крестик или пустое поле."""
        self.app.input_within = None
        self._within_bad = False
        self._sync_period_state()
        self._sync_input_warn()

    def _clear_period(self):
        """Снять выбранный период — крестик рядом с меткой даты.

        Щелчок по самой метке период не стирает: это желание
        изменить его — и календарь открывается снова.
        """
        self.app.input_period = None
        self._sync_period_state()
        self._sync_input_warn()

    def _sync_period_state(self):
        """Вид строк «В течении:» и «Периода:» — по состоянию выбора."""
        entry = getattr(self, "_within_entry", None)
        if entry is not None and entry.winfo_exists():
            days = self.app.input_within
            if days is not None:
                entry.set_value(str(days))
                self._within_clear.pack(side="left", padx=(5, 0))
            else:
                if (entry.value() or "").strip():
                    entry.set_value("")
                self._within_clear.pack_forget()
        frame = getattr(self, "_period_state", None)
        if frame is None or not frame.winfo_exists():
            return
        for child in frame.winfo_children():
            child.destroy()
        bg = self.chip_rows_frame.cget("bg")
        when = self.app.input_period
        if when is None:
            tk.Label(frame, text=texts.PERIOD_CHIP, font=theme.font(9),
                     bg=bg, fg=GLASS["text_quiet"]).pack(side="left")
            return
        start_ts, end_ts = float(when[0]), float(when[1])
        label = texts.PERIOD_RANGE_LABEL.format(
            start=util.remind_when(start_ts),
            end=util.human_day(end_ts).lower())
        # дальние периоды («1 января 2027 г., 12:30 · по 15 декабря
        # 2028 г.») не всегда влезают в строку — тогда метка честно
        # сжимается до коротких дат, а полное объяснение живёт
        # в подсказке при наведении. В ширине строки теперь запас
        # и на крестик снятия: он обязан быть виден всегда
        avail = max(150, int(self.app.settings["panel_width"]) - 150)
        if widgets.measure_text(label) + TextChip.W_PAD * 2 > avail:
            label = "{0} — {1}".format(
                util.zone_stamp("%d.%m.%Y", start_ts),
                util.zone_stamp("%d.%m.%Y", end_ts))
        TextChip(frame, label, key="period", selected=True,
                 command=lambda _key: self._change_period(),
                 tooltip=texts.PERIOD_SET_TIP.format(
                     start=util.remind_when(start_ts),
                     end=util.human_day(end_ts).lower()),
                 bg=bg).pack(side="left")
        # крестик — единственный способ снять выбор: щелчок по метке
        # открывает календарь «изменить», а не стирает период
        FlatButton(frame, "close", size=18, icon_size=10,
                   color=GLASS["text_soft"], bg=bg,
                   command=self._clear_period,
                   tooltip=texts.PERIOD_CLEAR_TIP).pack(
            side="left", padx=(4, 0))
        # строка выбора появилась — окно подстраивается под форму,
        # иначе канва списка сжимается и режет последнюю строку вкладки
        if self.visible:
            self._layout()

    def _set_input_warn(self, message):
        """Красная строка внутри «Доп. параметров» — сказать или спрятать.

        Сообщение живёт в раскрытом блоке — вместе с полями, о которых
        оно говорит. Если сказать надо, а блок свёрнут — он
        раскрывается сам: молча спрятанного красного текста быть
        не должно.
        """
        label = getattr(self, "_input_warn", None)
        if label is None or not label.winfo_exists():
            return
        if message:
            if not self._extras_open:
                self._extras_open = True
                self._sync_extras_state()
            label.configure(text=message)
            before = getattr(self, "_within_row", None)
            if before is not None and before.winfo_exists():
                label.pack(fill="x", padx=10, pady=(0, 2), before=before)
            else:
                label.pack(fill="x", padx=10, pady=(0, 2))
        else:
            label.configure(text="")
            label.pack_forget()
        # красная строка показалась или ушла — высота формы изменилась,
        # окно перекомпоновывается вместе с ней
        if self.visible:
            self._layout()

    def _sync_input_warn(self):
        """Что говорить красной строкой: конфликт важнее ошибки ввода.

        Обычно строке нечего сказать: параметры «Доп. настроек»
        исключают друг друга при выборе, вместе их выбрать нельзя.
        Красный текст остаётся на случай неверного числа дней
        «В течении» и как страховка от прямых манипуляций состоянием.
        """
        if self.app.input_within is not None \
                and self.app.input_period is not None:
            self._set_input_warn(texts.INPUT_WARN_CONFLICT)
        elif getattr(self, "_within_bad", False):
            self._set_input_warn(texts.WITHIN_BAD_DAYS)
        else:
            self._set_input_warn("")

    def _build_tabs(self):
        self.tabs_wrap = tk.Frame(self.content, bg=GLASS["glass_mid"])
        self.tabs_wrap.pack(fill="x", padx=10, pady=(8, 0))
        self.tabs_row = tk.Frame(self.tabs_wrap, bg=GLASS["glass_mid"])
        self.tabs_row.pack(fill="x", side="top")
        self._tab_rows = [self.tabs_row]
        self.tab_chips = {}
        labels = {"active": texts.TAB_ACTIVE, "completed": texts.TAB_COMPLETED,
                  "tags": texts.TAB_TAGS, "calendar": texts.TAB_CALENDAR}
        for key in _TAB_KEYS:
            chip = TabChip(self.tabs_wrap, labels[key], key=key,
                          selected=(self.tab == key), bg=GLASS["glass_mid"],
                          command=self._switch_tab)
            chip.pack(in_=self.tabs_row, side="left", padx=(0, 4))
            self.tab_chips[key] = chip

    def _build_search(self):
        bg = GLASS["glass_top"]
        sep = tk.Frame(self.tabs_wrap, bg="#AFCCe6", height=1)
        sep.pack(fill="x", side="bottom", pady=(3, 0))
        self.search_row = tk.Frame(self.content, bg=bg)
        self.search_row.pack(fill="x", padx=10, pady=(0, 4))
        IconLabel(self.search_row, "search", size=13,
                  color=GLASS["search_icon"], bg=bg).pack(side="left")
        self.search_entry = PlaceholderEntry(
            self.search_row, placeholder=texts.SEARCH_PLACEHOLDER,
            font=theme.font(9), bg=GLASS["white"], fg=GLASS["text"],
            relief="flat", highlightthickness=1,
            highlightbackground=GLASS["entry_border"],
            highlightcolor=GLASS["accent"])
        self.search_entry.pack(side="left", fill="x", expand=True,
                               padx=(5, 0), ipady=2)
        self.search_entry.bind("<KeyRelease>", self._on_search_key)
        self.search_entry.bind("<Escape>", self._clear_search)
        Tooltip.attach(self.search_entry, texts.SEARCH_TIP)

    def _build_footer(self):
        self.footer = tk.Frame(self.content, bg=GLASS["glass_bottom"],
                               height=27)
        self.footer.pack(fill="x", side="bottom", padx=1)
        self.footer.pack_propagate(False)
        self.footer_info = tk.Label(self.footer, text="", font=theme.font(9),
                                    bg=GLASS["glass_bottom"],
                                    fg=GLASS["text_soft"])
        self.footer_info.pack(side="left", padx=12)
        self.footer_link = LinkLabel(self.footer, texts.FOOTER_SHOW_ALL,
                                     command=self.show_all,
                                     bg=GLASS["glass_bottom"])
        self.footer_link.pack(side="right", padx=12)

    def _build_list(self):
        wrap = tk.Frame(self.content, bg=GLASS["glass_top"])
        wrap.pack(fill="both", expand=True, padx=10, pady=(4, 2))
        self.list_wrap = wrap
        self.list_canvas = tk.Canvas(wrap, highlightthickness=0,
                                     bg=GLASS["glass_top"])
        self.scrollbar = tk.Scrollbar(wrap, orient="vertical", width=10,
                                      command=self.list_canvas.yview)
        self.list_canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side="right", fill="y")
        self.list_canvas.pack(side="left", fill="both", expand=True)
        self.scroll_canvas = self.list_canvas
        self.inner = tk.Frame(self.list_canvas, bg=GLASS["glass_top"])
        self._list_item = self.list_canvas.create_window(
            (0, 0), window=self.inner, anchor="nw")
        self._bind_inner(self.inner)
        self.list_canvas.bind("<Configure>", self._on_canvas_configure)

    def _bind_inner(self, frame):
        """Прокрутка следует за содержимым — привязка свежей рамке списка."""
        frame.bind("<Configure>", lambda e: self.list_canvas.configure(
            scrollregion=self.list_canvas.bbox("all")))

    def _on_canvas_configure(self, event):
        """Список растянут на всю ширину холста — рамки не гуляют."""
        if self._list_item is not None:
            try:
                self.list_canvas.itemconfigure(self._list_item,
                                               width=event.width)
            except tk.TclError:
                pass

    # ---------- показ и скрытие ----------
    def _scroll_fraction(self):
        """Текущая позиция списка — доля прокрученного содержимого."""
        if self.list_canvas is None:
            return 0.0
        try:
            return float(self.list_canvas.yview()[0])
        except Exception:
            return 0.0

    def _restore_scroll(self, fraction):
        """Вернуть список на сохранённое место после перерисовки.

        Уточнение времени напоминания о встрече не должно сбрасывать
        прокрутку в начало: список возвращается туда, где был, —
        карточка, с которой работали, остаётся перед глазами.
        """
        if not fraction or self.list_canvas is None:
            return

        def _apply():
            try:
                self.list_canvas.yview_moveto(fraction)
            except tk.TclError:
                pass

        self.update_idletasks()
        _apply()
        # закрепляем ещё раз, когда Tk пересчитает геометрию
        self.after_idle(_apply)

    def _sync_search_row(self):
        """Строка поиска нужна только спискам задач.

        На вкладке «Календарь» её нет вовсе: расписание живёт своими
        фильтрами — перспектива над списком и время напоминания прямо
        в карточках. Убранная строка возвращается на прежнее место,
        как только пользователь открывает «Активные» или «Завершённые».
        """
        want = self.tab != "calendar"
        if want and self.search_row.winfo_manager() != "pack":
            self.search_row.pack(fill="x", padx=10, pady=(0, 4),
                                 before=self.list_wrap)
        elif not want and self.search_row.winfo_manager() == "pack":
            self.search_row.pack_forget()

    def show(self):
        if self.visible:
            return
        self.fader.cancel()        # панель могут открыть, пока она растворяется
        self._anchor_y = None      # при каждом показе — заново по центру
        # пояс мог смениться, пока панель была спрятана: показываем время
        # по часам компьютера, перечитанным только что
        try:
            self.app.refresh_pc_zone()
        except Exception:
            pass
        self.refresh()
        self._layout()
        self.fader.prepare()       # окно появится на экране уже невидимым…
        self.deiconify()
        self.lift()
        self.visible = True
        self.app.on_panel_shown()
        self.focus_force()
        self.fader.fade_in()       # …и мягко проявится, как окно Windows
        if self.tab == "active" and not self.app.store.active():
            self.toggle_input(True)

    def hide(self):
        if not self.visible:
            return
        self.visible = False
        self._anchor_y = None
        self.confirming.clear()
        self.postponing.clear()
        self._focus_comment = None

        def _gone():
            # окно растворилось: убрать его и вернуть прозрачность
            # к норме, пока оно спрятано (без кадра мелькания)
            try:
                self.withdraw()
            except tk.TclError:
                pass
            self.fader.snap()

        self.fader.fade_out(_gone)

    def apply_settings(self):
        """Применить новые настройки: сторона панели, ширина, высота бровки."""
        self.btn_hide.set_icon("chevrons_left"
                               if self.app.settings["panel_side"] == "left"
                               else "chevrons_right")
        self._build_time_chips()
        self._sync_input_state()
        self._sync_debug_frame()
        if self.visible:
            self._layout()

    def _layout(self):
        """Геометрия панели. Пока панель видна, верхний край закреплён:
        появление поля комментария не смещает карточку — окно растёт
        вниз, а не перескакивает по центру экрана.

        Высота холста задаётся по фактическому содержимому (тот же
        приём, что в окне напоминаний): вкладки не прячутся за
        прокрутку, пока списку хватает места на экране.
        """
        self.update_idletasks()
        list_need = self.inner.winfo_reqheight()
        cap_list = max(240, self.winfo_screenheight() - 260)
        self.list_canvas.configure(height=max(60, min(list_need, cap_list)))
        self.update_idletasks()
        width = int(self.app.settings["panel_width"])
        need = self.content.winfo_reqheight() + 2
        cap = self.winfo_screenheight() - 70
        height = max(240, min(need, cap))
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        side = self.app.settings["panel_side"]
        x = screen_w - width if side == "right" else 0
        if self.visible and self._anchor_y is not None:
            y = self._anchor_y
        else:
            y = max(8, (screen_h - height) // 2 - 16)
        # не вылезать за нижний край экрана
        y = min(y, screen_h - 8 - height)
        y = max(8, y)
        self._anchor_y = y
        self._apply_geometry(width, height, x, y)

    # ---------- мгновенная геометрия ----------
    def _apply_geometry(self, width, height, x, y):
        """Поставить окно сразу в итоговую геометрию — одним вызовом.

        Подгонка размера шагами Tk рисует рывками, поэтому её нет:
        окно переставляется мгновенно, как в штатных программах
        Windows. Смена размера незаметна и без анимации, потому что
        в refresh() список обменивается до того, как окно
        переставляется, — промежуточных кадров не остаётся.

        Каждое фактическое перемещение окна отмечается у приложения:
        щелчок по вкладке возвращает панель в центр экрана, и она
        уходит из-под курсора — ближайший «щелчок мимо» тогда не
        прячет её, ведь человек щёлкнул по самой панели.
        """
        try:
            new_geometry = "{0}x{1}+{2}+{3}".format(width, height, x, y)
            if self.visible and self.geometry() != new_geometry:
                self.app.note_panel_moved()
            self.geometry(new_geometry)
        except tk.TclError:
            pass

    # ---------- ввод новой задачи ----------
    def toggle_input(self, force=None):
        want = (not self.input_visible) if force is None else bool(force)
        if want and not self.input_visible:
            self.input_frame.pack(fill="x", padx=8, pady=(8, 0),
                                  before=self.tabs_row)
            # блок ввода старше блока вкладок, поэтому без lift() он
            # оказался бы ПОД ним и не рисовался — поднимаем его наверх
            self.input_frame.lift()
            self.input_visible = True
        elif not want and self.input_visible:
            self.input_frame.pack_forget()
            self.input_visible = False
        self._sync_input_state()
        if self.visible:
            self._layout()
        if want:
            self.entry.focus_set()

    def _sync_input_state(self):
        for priority, dot in self.priority_dots.items():
            dot.set_selected(priority == self.app.input_priority)
        # метки «Напомнить:» — радио: одна из трёх подсвечена всегда
        current = self.app.input_chip if self.app.input_chip else "30m"
        for key, chip in self.chips.items():
            chip.set_selected(key == current)

    def _pick_priority(self, priority):
        self.app.input_priority = priority
        self._sync_input_state()

    def _pick_chip(self, key):
        """Метка «Напомнить:» — радио-переключение.

        Повторный щелчок по выбранной метке ничего не меняет: снять
        выбор нельзя, потому что «не напоминать» больше не существует.
        Если выбраны «Период:» или «В течении:», метка остаётся
        выбранной, но во внимание не принимается.
        """
        if key in texts.CHIP_ORDER:
            self.app.input_chip = key
        self._sync_input_state()

    def add_task(self):
        """Новая задача: «Плюс» вверху справа или Enter в поле.

        Глубокие параметры «Доп. настроек» исключают друг друга:
        вместе выбраны быть не могут. Время напоминания — по
        приоритету: «Периодичность», затем «Период:», затем
        «В течении:», затем метка «Напомнить:». Созданная задача
        сбрасывает все три параметра — точное время нужно было ей
        одной.
        """
        text = self.entry.value()
        if not text:
            self.entry.flash()
            return
        if (self.app.input_within is not None
                and self.app.input_period is not None) \
                or (self.app.input_recur is not None
                    and (self.app.input_period is not None
                         or self.app.input_within is not None)):
            # конфликт выбора: красная строка на виду, задача ждёт
            self._sync_input_warn()
            self.bell()
            return
        tags = self.tags_entry.value()
        remind_at, period_end, span_kind = self.app.effective_input_span()
        recur = self.app.effective_input_recur()
        recur_kind, recur_at = recur if recur else ("", None)
        self.app.add_task_at(text, self.app.input_priority, remind_at, tags,
                             period_end=period_end, span_kind=span_kind,
                             recur_kind=recur_kind, recur_at=recur_at)
        self.app.input_within = None
        self.app.input_period = None
        self.app.input_recur = None
        self._within_bad = False
        self._sync_period_state()
        self._sync_recur_state()
        self._sync_extras_state()
        self._sync_input_warn()
        self.entry.set_value("")
        self.tags_entry.set_value("")
        self.entry.focus_set()

    # ---------- поиск ----------
    def _on_search_key(self, _event):
        self.refresh()

    def _clear_search(self, _event=None):
        self.search_entry.set_value("")
        self.refresh()
        return "break"

    def _query(self):
        return self.search_entry.value() if self.search_entry else ""

    # ---------- вкладки и фильтры ----------
    def _switch_tab(self, key):
        """Смена вкладки: содержимое обменивается одним кадром,
        мгновенно и без «строительных лесов» — как в штатных
        программах Windows. Щелчок по уже открытой вкладке просто
        освежает данные. Окно возвращается в центр экрана: списки
        разной высоты не оставляют его висеть у края, куда оно
        уехало, вырастая."""
        if key not in _TAB_KEYS:
            return
        self.tab = key
        for tab_key, chip in self.tab_chips.items():
            chip.set_selected(tab_key == key)
        self._anchor_y = None      # новая вкладка — снова по центру
        self.refresh()

    def _switch_completed_filter(self, key):
        """Метка строки «Завершённые»: Все / Выполненные / Отменённые
        и «Встреча» — завершившиеся встречи календаря. Выборы взаимно
        исключают друг друга, как у вкладок: ряд при этом не пропадает,
        между фильтрами можно свободно переключаться."""
        if key not in _FILTER_KEYS + ("meetings",):
            return
        self.completed_filter = key
        self.refresh()

    def show_all(self):
        self.app.session_show_all = True
        self.refresh()

    def open_settings(self):
        self.app.open_settings()

    def _exit_app(self):
        """Выход из программы — с подтверждением ДА / НЕТ.

        Случайный щелчок по кнопке питания не закрывает программу:
        над панелью появляется маленький вопрос. ДА (или Enter) —
        завершаем, НЕТ (или Esc) — остаёмся; повторный щелчок по
        кнопке не плодит второе окно, а поднимает уже открытое.
        """
        ask = getattr(self, "_exit_ask", None)
        if ask is not None:
            try:
                if ask.winfo_exists():
                    ask.lift()
                    ask.focus_force()
                    return
            except Exception:
                pass
        self._exit_ask = self._build_exit_ask()

    def _build_exit_ask(self):
        """Маленькое окно вопроса: выйти или остаться."""
        ask = tk.Toplevel(self)
        ask.withdraw()
        ask.title(texts.EXIT_CONFIRM_TITLE)
        ask.configure(bg=GLASS["border"])
        ask.resizable(False, False)
        ask.attributes("-topmost", True)
        ask.protocol("WM_DELETE_WINDOW", self._exit_no)
        chrome.Chrome(ask, GLASS["border"], GLASS["glass_top"],
                      GLASS["glass_bottom"])
        body = tk.Frame(ask, bg=GLASS["white"], padx=20, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(body, text=texts.EXIT_CONFIRM_TITLE,
                 font=theme.font(10, bold=True), bg=GLASS["white"],
                 fg=GLASS["title_text"]).pack(anchor="w", pady=(0, 6))
        tk.Label(body, text=texts.EXIT_CONFIRM_TEXT, font=theme.font(9),
                 bg=GLASS["white"], fg=GLASS["text"], justify="left",
                 wraplength=270).pack(anchor="w")
        buttons = tk.Frame(body, bg=GLASS["white"])
        buttons.pack(pady=(14, 0))
        VistaButton(buttons, texts.EXIT_CONFIRM_NO,
                    command=self._exit_no).pack(side="left", padx=5)
        VistaButton(buttons, texts.EXIT_CONFIRM_YES, primary=True,
                    command=self._exit_yes).pack(side="left", padx=5)
        # Enter — подтверждение, Esc — остаться; вопрос не переживает
        # закрытие панели (свернуть панель — вопрос уходит вместе с ней)
        ask.bind("<Return>", lambda e: self._exit_yes())
        ask.bind("<Escape>", lambda e: self._exit_no())
        self.bind("<Unmap>", self._exit_ask_close, add="+")
        ask.update_idletasks()
        # вопрос — над серединой панели, целиком на экране
        width = max(ask.winfo_reqwidth(), 320)
        height = ask.winfo_reqheight()
        x = self.winfo_rootx() + (self.winfo_width() - width) // 2
        y = self.winfo_rooty() + (self.winfo_height() - height) // 2
        x = max(0, min(x, ask.winfo_screenwidth() - width))
        y = max(0, min(y, ask.winfo_screenheight() - height))
        ask.geometry("{0}x{1}+{2}+{3}".format(width, height, x, y))
        ask.deiconify()
        ask.grab_set()
        ask.focus_force()
        return ask

    def _exit_yes(self):
        """ДА в вопросе — завершить программу."""
        self._exit_ask_close()
        self.app.quit_app()

    def _exit_no(self):
        """НЕТ в вопросе — остаться; окно вопроса закрывается."""
        self._exit_ask_close()

    def _exit_ask_close(self, _event=None):
        """Убрать окно вопроса, если оно открыто."""
        ask = getattr(self, "_exit_ask", None)
        self._exit_ask = None
        if ask is not None:
            try:
                ask.grab_release()
                ask.destroy()
            except Exception:
                pass

    # ---------- отрисовка ----------
    def refresh(self):
        """Перерисовать список — сразу целиком, без «строительных лесов».

        Карточки собираются в невидимой рамке; затем одним кадром
        новый список заменяет прежний, и только после обмена окно
        получает итоговый размер. Промежуточных состояний на экране
        не бывает: ни старого списка в новой геометрии, ни
        полупостроенного нового — смена вкладки выглядит одним
        мгновенным кадром, как подмена страниц в штатных программах.
        """
        self._sync_search_row()
        self._sync_cal_bar()
        self._sync_debug_frame()
        old_item = self._list_item
        old_inner = self.inner
        canvas = self.list_canvas
        valid = set(self.app.store.tasks)
        for storage in (self.drafts, self.pending_priority):
            for key in [k for k in storage if k not in valid]:
                del storage[key]
        self.postponing &= valid
        new_inner = tk.Frame(canvas, bg=GLASS["glass_top"])
        self.inner = new_inner
        self._bind_inner(new_inner)
        if self.tab == "active":
            self._render_active()
        elif self.tab == "completed":
            self._render_completed()
        elif self.tab == "calendar":
            self._render_calendar()
        else:
            self._render_tags()
        self._update_footer()
        self._update_tabs()
        # обмен — парой команд: после этой точки на экране только
        # новый список; прежнего на холсте уже нет вообще
        new_item = canvas.create_window((0, 0), window=new_inner,
                                         anchor="nw")
        self._list_item = new_item
        width = canvas.winfo_width()
        if width < 2:
            # панель ещё не показана — точную ширину принесёт <Configure>
            width = 60
        canvas.itemconfigure(new_item, width=width)
        if old_item is not None:
            canvas.delete(old_item)
        if old_inner is not None and old_inner is not new_inner:
            try:
                old_inner.destroy()
            except tk.TclError:
                pass
        # размер — уже поверх нового содержимого: окно не успевает
        # показать старый список ни в старой, ни в новой геометрии
        if self.visible:
            self._layout()

    def _update_tabs(self):
        counts = self.app.store.tag_counts()
        labels = {
            "active": "{0} ({1})".format(texts.TAB_ACTIVE,
                                          len(self.app.store.active())),
            "completed": "{0} ({1})".format(texts.TAB_COMPLETED,
                                            len(self.app.store.completed())),
            "tags": "{0} ({1})".format(texts.TAB_TAGS, len(counts)),
            "calendar": "{0} ({1})".format(texts.TAB_CALENDAR,
                                            len(self._cal_events())),
        }
        for key, chip in self.tab_chips.items():
            chip.set_text(labels[key])
        self._fit_tabs()

    def _fit_tabs(self):
        """Четыре вкладки с числами в узкой панели.

        Сначала убираются счётчики: обрезать вкладку по краю куда хуже,
        чем потерять число. Если и названий на строку не хватает —
        последние переносятся на вторую: так ряд читается при любом
        шрифте и любой ширине панели. Стоит панели стать шире —
        счётчики вернутся, ряды снова соберутся в один.
        """
        avail = int(self.app.settings["panel_width"]) - 24
        gaps = 4 * (len(self.tab_chips) - 1)
        need = sum(chip.chip_w for chip in self.tab_chips.values()) + gaps
        if need <= avail:
            self._pack_tab_rows(avail)
            return
        plain = {"active": texts.TAB_ACTIVE,
                 "completed": texts.TAB_COMPLETED,
                 "tags": texts.TAB_TAGS,
                 "calendar": texts.TAB_CALENDAR}
        for key, chip in self.tab_chips.items():
            chip.set_text(plain[key])
        self._pack_tab_rows(avail)

    def _pack_tab_rows(self, avail):
        """Разложить вкладки по строкам, переносом лишних вниз.

        Раскладка сначала считается «на бумаге»: пока ряд вкладок не
        изменился, ни один виджет не трогается — иначе панель моргала
        бы рядом вкладок при каждом обновлении списка."""
        plan = []
        used = 0
        row_index = 0
        for key, chip in self.tab_chips.items():
            width = chip.chip_w + 4
            if used and used + width > avail:
                row_index += 1
                used = 0
            plan.append((key, row_index))
            used += width
        sig = (avail, tuple((key, self.tab_chips[key].chip_w, row)
                            for key, row in plan))
        if sig == self._tab_pack_sig:
            return
        self._tab_pack_sig = sig
        needed = plan[-1][1] + 1
        while len(self._tab_rows) > needed:
            self._tab_rows.pop().destroy()
        while len(self._tab_rows) < needed:
            row = tk.Frame(self.tabs_wrap, bg=GLASS["glass_mid"])
            row.pack(fill="x", side="top")
            self._tab_rows.append(row)
        for key, row_index in plan:
            self.tab_chips[key].pack(in_=self._tab_rows[row_index],
                                     side="left", padx=(0, 4))

    def _visible_by_priority(self, task):
        key = {"low": "filter_low", "medium": "filter_medium",
               "high": "filter_high"}[task.priority]
        return bool(self.app.settings[key])

    def _apply_last_n(self, tasks, keyfunc):
        if self.app.session_show_all:
            return tasks
        limit = int(self.app.settings["last_n"] or 0)
        if limit and len(tasks) > limit:
            tasks = sorted(tasks, key=keyfunc, reverse=True)[:limit]
        return tasks

    def _wrapwidth(self):
        return max(120, int(self.app.settings["panel_width"]) - 170)

    def _empty_note(self, message):
        tk.Label(self.inner, text=message, font=theme.font(10),
                 bg=GLASS["glass_top"], fg=GLASS["text_soft"],
                 justify="center", wraplength=self._wrapwidth() + 60,
                 pady=14).pack(fill="x")

    def _render_active(self):
        tasks = self.app.store.active()
        total = len(tasks)
        visible = [t for t in tasks if self._visible_by_priority(t)]
        visible = self._apply_last_n(visible, lambda t: t.created_at)
        query = self._query()
        if query:
            visible = [t for t in visible if self.app.store.matches(t, query)]
        self._shown, self._total = len(visible), total
        if total == 0:
            self._empty_note(texts.EMPTY_ACTIVE)
        elif not visible:
            if query:
                self._empty_note(texts.EMPTY_SEARCH.format(query=query))
            else:
                self._empty_note(texts.EMPTY_FILTERED)
        else:
            for task in visible:
                self._card_active(task)

    def _render_completed(self):
        all_done = self.app.store.completed("done")
        all_cancelled = self.app.store.completed("cancelled")
        total = len(all_done) + len(all_cancelled)
        meetings = self._finished_events()
        bar = tk.Frame(self.inner, bg=GLASS["glass_top"])
        bar.pack(fill="x", pady=(0, 2))
        # «Встреча» — равноправная метка в одном ряду с «Все / Выполненные /
        # Отменённые». Ряд не пропадает и в режиме встреч: пользователь
        # свободно переходит между фильтрами, как между вкладками,
        # а не «проваливается» в кнопку.
        counts = {"all": total, "done": len(all_done),
                  "cancelled": len(all_cancelled)}
        labels = {"all": texts.COMPLETED_FILTER_ALL,
                  "done": texts.COMPLETED_FILTER_DONE,
                  "cancelled": texts.COMPLETED_FILTER_CANCELLED}
        specs = [("{0} ({1})".format(texts.COMPLETED_MEETINGS_BUTTON,
                                    len(meetings)),
                  "meetings",
                  self.completed_filter == "meetings",
                  self._switch_completed_filter,
                  texts.COMPLETED_MEETINGS_TIP)]
        for key in _FILTER_KEYS:
            specs.append(("{0} ({1})".format(labels[key], counts[key]),
                          key,
                          self.completed_filter == key,
                          self._switch_completed_filter,
                          None))
        self._pack_completed_chips(bar, specs)

        if self.completed_filter == "meetings":
            # только завершённые встречи, без задач
            shown = self._cal_event_rows(meetings)
            self._shown, self._total = shown, len(meetings)
            if not meetings:
                self._empty_note(texts.EMPTY_COMPLETED_MEETINGS)
            return

        query = self._query()
        shown = 0
        for kind, group in (("done", all_done), ("cancelled", all_cancelled)):
            if self.completed_filter not in ("all", kind):
                continue
            tasks = [t for t in group if self._visible_by_priority(t)]
            tasks = self._apply_last_n(tasks, lambda t: t.completed_at or 0)
            if query:
                tasks = [t for t in tasks if self.app.store.matches(t, query)]
            if tasks:
                self._group_header(
                    texts.COMPLETED_GROUP_DONE if kind == "done"
                    else texts.COMPLETED_GROUP_CANCELLED,
                    len(tasks),
                    GLASS["done_bg"] if kind == "done" else GLASS["cancel_bg"],
                    GLASS["done_green"] if kind == "done"
                    else GLASS["cancel_red"])
                for task in tasks:
                    self._card_completed(task)
                shown += len(tasks)
        self._shown, self._total = shown, total
        if total == 0:
            self._empty_note(texts.EMPTY_COMPLETED)
        elif shown == 0:
            if query:
                self._empty_note(texts.EMPTY_SEARCH.format(query=query))
            else:
                self._empty_note(texts.EMPTY_FILTERED)

    def _pack_completed_chips(self, parent, specs):
        """Метки строки «Завершённые» — по строкам, без обрезки.

        Каждая метка создаётся прямо в своей строке (тот же приём,
        что у меток времени при переносе): узкой панели хватает на все
        метки за счёт переноса лишних на следующую строку.
        specs: (текст, ключ, выбрана, команда, подсказка).
        """
        avail = max(150, int(self.app.settings["panel_width"]) - 46)
        row = tk.Frame(parent, bg=GLASS["glass_top"])
        row.pack(fill="x")
        used = 0
        for index, (text, key, selected, command, tooltip) in enumerate(specs):
            need = widgets.measure_text(text, size=9) + 26
            if used and used + need > avail:
                row = tk.Frame(parent, bg=GLASS["glass_top"])
                row.pack(fill="x")
                used = 0
            # после «Встречи» — зазор побольше, чтобы кнопка читалась
            # отдельно от фильтров задач
            padx = (0, 8) if index == 0 else 2
            PillChip(row, text, key=key, size=9, selected=selected,
                     bg=GLASS["glass_top"], command=command,
                     tooltip=tooltip).pack(side="left", padx=padx)
            used += need + (6 if index == 0 else 0)

    def _render_tags(self):
        counts = self.app.store.tag_counts()
        if not counts:
            self._empty_note(texts.EMPTY_TAGS)
            self._shown, self._total = 0, 0
            return
        for tag in self.app.store.all_tags():
            self._tag_row(tag, counts[tag])
        self._shown, self._total = len(counts), len(counts)

    def _tag_row(self, tag, row):
        card = tk.Frame(self.inner, bg=GLASS["white"], highlightthickness=1,
                        highlightbackground=GLASS["card_border"])
        card.pack(fill="x", pady=3, padx=1)
        body = tk.Frame(card, bg=GLASS["white"])
        body.pack(fill="x", padx=8, pady=6)
        pill = TagPill(body, tag, command=self._tag_search, bg=GLASS["white"])
        pill.pack(side="left")
        active_n, done_n = row
        if active_n == 1:
            label = texts.TAGS_ROW_ONE_ACTIVE.format(active=active_n,
                                                      done=done_n)
        else:
            label = texts.TAGS_ROW_COUNTS.format(active=active_n, done=done_n)
        tk.Label(body, text=label, font=theme.font(9), bg=GLASS["white"],
                 fg=GLASS["text_soft"]).pack(side="left", padx=10)
        FlatButton(body, "close", size=22, icon_size=12,
                   color=GLASS["cancel_red"], command=lambda t=tag:
                   self._delete_tag(t),
                   tooltip=texts.TAGS_DELETE_TIP,
                   bg=GLASS["white"]).pack(side="right")

    def _tag_search(self, tag):
        self.search_entry.set_value("#" + tag)
        self._switch_tab("active")

    def _delete_tag(self, tag):
        if not messagebox.askyesno(
                texts.TAGS_DELETE_TITLE,
                texts.TAGS_DELETE_CONFIRM.format(tag=tag), parent=self):
            return
        self.app.remove_tag(tag)
        self.refresh()

    # ---------- вкладка «Календарь» ----------
    def _cal_events(self):
        """Предстоящие встречи выбранной перспективы (Сегодня/Завтра/Неделя).

        Завершившиеся встречи на вкладке «Календарь» не показываются:
        они переезжают на вкладку «Завершённые», где их прячет кнопка
        «Встреча». Здесь остаются будущие встречи и идущие сейчас.
        Перспектива считается по выбранному поясу: день тот же, который
        видит сотрудник своим временем.
        """
        now = time.time()
        events = ical.events_in_view(self.app.calendar_events, self.cal_view,
                                     now)
        return [event for event in events
                if not ical.event_ended(event, now)]

    def _finished_events(self):
        """Завершившиеся встречи кэша — содержимое кнопки «Встреча»."""
        return ical.finished_events(self.app.calendar_events)

    def _build_cal_bar(self):
        """Быстрый переключатель перспективы встреч рядом со списком:
        сегодня, завтра, неделя — как простое булево переключение,
        одним щелчком."""
        self.cal_bar = tk.Frame(self.content, bg=GLASS["glass_top"])
        self.cal_view_chips = {}
        for key, label in texts.CAL_VIEW_LABELS:
            chip = PillChip(self.cal_bar, label, key=key, size=9,
                            selected=(self.cal_view == key),
                            bg=GLASS["glass_top"],
                            command=self._switch_cal_view,
                            tooltip=texts.CAL_VIEW_TIP)
            chip.pack(side="left", padx=(0, 4))
            self.cal_view_chips[key] = chip

    def _switch_cal_view(self, key):
        """Перспектива календаря меняется тем же мгновенным кадром,
        что и вкладки: расписание появляется сразу, без движения.
        После сужения (с «недели» на «сегодня») окно возвращается
        в центр экрана — раньше оно оставалось прижатым к верху,
        куда уехало, когда расписание было большим."""
        if key not in dict(texts.CAL_VIEW_LABELS):
            return
        self.cal_view = key
        for view, chip in self.cal_view_chips.items():
            chip.set_selected(view == key)
        self._anchor_y = None      # новая высота — снова по центру
        self.refresh()

    def _sync_cal_bar(self):
        """Переключатель перспективы виден только на вкладке «Календарь»."""
        if self.tab == "calendar":
            if self.cal_bar.winfo_manager() != "pack":
                # строка поиска на «Календаре» спрятана — якорем служит
                # рамка списка; на остальных вкладках она на месте
                # и держит переключатель над собой
                anchor = (self.search_row
                          if self.search_row.winfo_manager() == "pack"
                          else self.list_wrap)
                self.cal_bar.pack(fill="x", padx=10, pady=(6, 0),
                                  before=anchor)
        elif self.cal_bar.winfo_manager() == "pack":
            self.cal_bar.pack_forget()

    def _render_calendar(self):
        events = self._cal_events()
        self._cal_status_bar()
        empty_by_view = {"today": texts.CAL_EMPTY_TODAY,
                         "tomorrow": texts.CAL_EMPTY_TOMORROW,
                         "week": texts.CAL_EMPTY_WEEK}
        if events:
            shown = self._cal_event_rows(events)
        else:
            # без ссылки календарь не подключён — подробная подсказка
            connected = bool(str(self.app.settings.get("vk_url")
                                or "").strip())
            if connected:
                self._empty_note(empty_by_view[self.cal_view])
            else:
                self._empty_note(texts.CAL_NOT_SET_NOTE)
            shown = 0
        self._shown, self._total = shown, len(events)

    def _cal_status_bar(self):
        """Строка состояния: итог последней проверки и действия.

        Ссылки лежат под текстом состояния на своей строке: так они
        всегда видны целиком даже в узкой панели.
        """
        bar = tk.Frame(self.inner, bg=GLASS["glass_top"])
        bar.pack(fill="x", pady=(0, 4))
        text, color = self._cal_status_text()
        self.cal_status = tk.Label(bar, text=text, font=theme.font(8),
                                   bg=GLASS["glass_top"], fg=color,
                                   justify="left", anchor="w",
                                   wraplength=self._wrapwidth())
        self.cal_status.pack(fill="x")
        # ссылки на настройки здесь нет: календарь подключается
        # шестерёнкой в шапке панели — вкладка не дублирует этот путь
        if str(self.app.settings.get("vk_url") or "").strip():
            row = tk.Frame(bar, bg=GLASS["glass_top"])
            row.pack(fill="x", pady=(3, 0))
            sync = LinkLabel(row, texts.CAL_SYNC_NOW,
                             command=self._cal_sync_now,
                             bg=GLASS["glass_top"])
            sync.pack(side="left", padx=(0, 12))
            Tooltip.attach(sync, texts.CAL_SYNC_TIP)
            open_link = LinkLabel(row, texts.CAL_OPEN,
                                  command=self.app.open_calendar_web,
                                  bg=GLASS["glass_top"])
            open_link.pack(side="left")
            Tooltip.attach(open_link, texts.CAL_OPEN_TIP)

    def _cal_status_text(self):
        """(текст, цвет) для строки состояния вкладки.

        Источник один — серверный календарь (ссылка из настроек).
        Нет ссылки — честное «календарь не подключён».
        """
        settings = self.app.settings
        sync = self.app.sync
        vk_url = str(settings.get("vk_url") or "").strip()
        if not vk_url:
            return texts.CAL_STATUS_NOT_SET, GLASS["text_soft"]
        if sync.last_error:
            return (texts.CAL_STATUS_ERROR.format(error=sync.last_error),
                    GLASS["danger"])
        if not (bool(settings.get("vk_enabled")) and vk_url):
            return texts.CAL_STATUS_OFF, GLASS["text_soft"]
        if sync.last_sync_at:
            when = util.zone_stamp("%H:%M", sync.last_sync_at)
            text = texts.CAL_STATUS_OK.format(when=when)
            if sync.ssl_warning:
                text = "{0} {1}".format(text, texts.VK_STATUS_SSL)
            return text, GLASS["done_green"]
        return texts.CAL_STATUS_WAIT, GLASS["text_soft"]

    def _cal_sync_now(self):
        if self.cal_status is not None and self.cal_status.winfo_exists():
            self.cal_status.configure(text=texts.CAL_STATUS_WAIT,
                                      fg=GLASS["text_soft"])
        self.app.sync_calendar_now()

    def refresh_cal_status(self):
        """Лёгкое обновление вкладки: только строка состояния.

        Фоновая проверка ничего не принесла — расписание не трогаем:
        обновляется лишь строка «Обновлено: …», без перестройки списка.
        """
        if self.cal_status is not None and self.cal_status.winfo_exists():
            text, color = self._cal_status_text()
            self.cal_status.configure(text=text, fg=color)

    def calendar_changed(self):
        """Встречи изменились после фоновой проверки — обновить панель.

        Полный кадр с сохранением прокрутки: читающий список не «прыгает»
        в начало. Вызывается только из потока интерфейса (после root.after)
        и только когда расписание действительно стало другим.
        """
        if not (self.winfo_exists() and self.visible):
            return
        top = self._scroll_fraction()
        self.refresh()
        self._restore_scroll(top)

    def _cal_event_rows(self, events):
        """Встречи по дням: заголовок дня, под ним его встречи."""
        per_day = {}
        for event in events:
            day = util.day_key(event["start"])
            per_day[day] = per_day.get(day, 0) + 1
        shown = 0
        current = None
        for event in events:
            day = util.day_key(event["start"])
            if day != current:
                current = day
                word = util.plural(per_day[day], *texts.WORD_MEETING)
                self._cal_header(texts.CAL_DAY_HEADER.format(
                    day=util.human_day(event["start"]),
                    count=per_day[day], word=word))
            self._cal_event_row(event)
            shown += 1
        return shown

    def _cal_header(self, text):
        head = tk.Frame(self.inner, bg=GLASS["accent_soft"], height=20)
        head.pack(fill="x", pady=(6, 2))
        head.pack_propagate(False)
        tk.Label(head, text=text, font=theme.font(9, bold=True),
                 bg=GLASS["accent_soft"], fg=GLASS["title_text"]).pack(
            side="left", padx=8)

    def _cal_event_row(self, event):
        """Карточка встречи: время, название, напоминание прямо в рамке.

        Используется и на вкладке «Календарь» (предстоящие встречи),
        и на вкладке «Завершённые» по кнопке «Встреча»: закончившаяся
        встреча гаснет, зачёркивается и больше не предлагает напоминание.
        Время выводится по поясу из настроек; непогашенное
        изменение отслеживаемой встречи подсвечивается строкой
        «Встреча изменена — новое время…».
        """
        now = time.time()
        start = float(event.get("start") or 0)
        end = event.get("end")
        started = start <= now
        ended = started and bool(end) and end <= now
        running = started and not ended
        card_bg = GLASS["white"] if not ended else "#F2F5F9"

        card = tk.Frame(self.inner, bg=card_bg, highlightthickness=1,
                        highlightbackground=GLASS["card_border"])
        card.pack(fill="x", pady=3, padx=1)
        strip_color = ("#B9C7D6" if ended else
                       GLASS["done_green"] if running else GLASS["accent"])
        strip = tk.Frame(card, width=4, bg=strip_color)
        strip.pack(side="left", fill="y")
        strip.pack_propagate(False)
        body = tk.Frame(card, bg=card_bg)
        body.pack(side="left", fill="both", expand=True, padx=8, pady=5)

        top = tk.Frame(body, bg=card_bg)
        top.pack(fill="x")
        IconLabel(top, "bell", size=13, color=GLASS["accent"],
                  bg=card_bg).pack(side="left", padx=(0, 6))
        if event.get("all_day"):
            when = texts.CAL_ALL_DAY
        else:
            when = util.time_range(event["start"],
                                   event.get("end") or None)
        tk.Label(top, text=when, font=theme.font(9, bold=True),
                 bg=card_bg, fg=GLASS["accent"], width=13,
                 anchor="w").pack(side="left", padx=(0, 6))
        title_font = theme.font(10, overstrike=ended)
        label = tk.Label(top, text=event["title"], font=title_font,
                         bg=card_bg,
                         fg=GLASS["text_soft"] if ended else GLASS["text"],
                         justify="left", anchor="w",
                         wraplength=max(80, self._wrapwidth() - 20))
        # перенос подгоняется под фактическую ширину строки: длинное
        # название честно переносится, а не срезается краем карточки
        widgets.fit_wraplength(label)
        label.pack(side="left", fill="x", expand=True)
        room_row = None
        if not ended:
            # строка «Комната:» есть всегда — даже когда комнаты нет:
            # значок-«глаза» живёт на её уровне и не переезжает
            room_row = self._cal_place_row(event, body, card_bg)
            if room_row is not None:
                self._cal_track_button(room_row, event, bg=card_bg,
                                       padx=(12, 0))
            self._cal_rsvp_row(body, event, card_bg)
        change = event.get("change")
        if isinstance(change, dict) and ical.change_alive(change) \
                and not ended:
            # отслеживаемую встречу перенесли: новое время — прямо
            # в карточке; «завтра» и даты считаются от сегодняшнего
            # дня, а перенос на два дня и дальше показывает дату
            note = texts.CAL_CHANGED_LINE.format(
                when=util.remind_when(start, now))
            # длинная строка (с датой) переносится на вторую строку,
            # а не обрезается краем карточки
            tk.Label(body, text=note, font=theme.font(9, bold=True),
                     bg=card_bg, fg=GLASS["danger"], anchor="w",
                     justify="left",
                     wraplength=max(80, self._wrapwidth() - 20)).pack(
                fill="x", pady=(2, 0))
        if started:
            status = texts.CAL_EVENT_ENDED if ended else texts.CAL_EVENT_RUNNING
            tk.Label(body, text=status, font=theme.font(9, italic=True),
                     bg=card_bg,
                     fg=GLASS["text_soft"], anchor="w").pack(fill="x")
            Tooltip.attach(label, texts.CAL_EVENT_TIP.format(
                day=util.human_day(event["start"]), time=when))
        elif start - now <= 15 * 60:
            # до встречи меньше 15 минут: выбор времени напоминания уже
            # не предлагается — оно вот-вот сработает или уже сработало
            self._cal_soon_note(body, event, card_bg)
            Tooltip.attach(label, texts.CAL_EVENT_TIP.format(
                day=util.human_day(event["start"]), time=when))
        else:
            self._cal_lead_chips(body, event, card_bg)
            Tooltip.attach(label, texts.CAL_EVENT_TIP_LEAD.format(
                day=util.human_day(event["start"]), time=when,
                lead=ical.event_lead(event, self.app.event_lead_default())))

    def _cal_place_row(self, event, parent, bg):
        """Место и комната встречи в карточке — строка «Комната:» всегда.

        Комната Dion (https://dion.vc/event/<имя>) ищется во всём
        приглашении: календарь VK WorkSpace держит её в поле
        «Видеосвязь», и «Место» при этом пустует — комната всё
        равно показывается («Комната: marakushin») и одним щелчком
        открывается в браузере. Рядом с именем — значок-«два листа»
        (как значок копирования на форумах с кодом): щелчок кладёт
        имя комнаты в буфер обмена целиком, чтобы вставить его
        в приложение Диона руками. Другое место встречи выводится
        строкой выше как есть: ссылка остаётся ссылкой, текст —
        текстом. Комнаты нет — строка всё равно есть: «Комната:
        — не указана»; значок-«глаза» всегда на уровне этой строки,
        указана комната или нет, и ссылка это или просто символы.
        """
        location = str(event.get("location") or "").strip()
        room = ical.event_room(event)
        if location and (room is None or ical.dion_room(location) != room):
            row = tk.Frame(parent, bg=bg)
            row.pack(fill="x", pady=(3, 0))
            if location.lower().startswith(("http://", "https://")):
                link = LinkLabel(row, location, bg=bg,
                                 command=lambda url=location: util.open_url(url))
                link.pack(side="left")
            else:
                tk.Label(row, text=texts.CAL_PLACE_LABEL.format(place=location),
                         font=theme.font(9), bg=bg, fg=GLASS["text_soft"],
                         anchor="w", justify="left",
                         wraplength=max(80, self._wrapwidth() - 20)).pack(
                    side="left", fill="x", expand=True)
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(3, 0))
        tk.Label(row, text=texts.CAL_ROOM_LABEL, font=theme.font(9),
                 bg=bg, fg=GLASS["text_soft"]).pack(
            side="left", padx=(0, 4))
        if room is not None:
            link = LinkLabel(row, room[0], bg=bg,
                             command=lambda url=room[1]: util.open_url(url))
            link.pack(side="left")
            Tooltip.attach(link, texts.CAL_ROOM_TIP)
            widgets.CopyButton(row, room[0], size=20, icon_size=12,
                              color=GLASS["accent"], bg=bg,
                              tooltip=texts.CAL_ROOM_COPY_TIP,
                              copied_tip=texts.CAL_ROOM_COPIED_TIP).pack(
                side="left", padx=(4, 0))
        else:
            tk.Label(row, text=texts.CAL_ROOM_NONE, font=theme.font(9),
                     bg=bg, fg=GLASS["text_quiet"]).pack(side="left")
        return row

    def _cal_rsvp_row(self, parent, event, bg):
        """Подтверждение участия: «Иду» / «Не иду» / «Может быть».

        Три ответа — как в самой встрече VK Почты; кнопки — тонкие
        метки в общем стиле «Напомнить:». Ответ сохраняется на самой
        встрече, переживает синхронизации и показывается в карточке
        статусом («вы идёте») со ссылкой «сменить»; одновременно ответ
        уходит в календарь — строка под статусом рассказывает, дошёл
        ли он. Настройка «Реакция на событие календаря» (галочка)
        включает строку целиком: снята — «Пойдёте?» не показывается
        ни в списке, ни в уведомлениях.
        """
        if not self.app.rsvp_enabled():
            return
        rsvp = ical.event_rsvp(event)
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(3, 0))
        if rsvp is None:
            tk.Label(row, text=texts.RSVP_ROW_TITLE, font=theme.font(9),
                     bg=bg, fg=GLASS["text_soft"]).pack(
                side="left", padx=(0, 6))
            for value, label, tip in (
                    ("going", texts.RSVP_GOING, texts.RSVP_GOING_TIP),
                    ("declined", texts.RSVP_DECLINED, texts.RSVP_DECLINED_TIP),
                    ("tentative", texts.RSVP_TENTATIVE,
                     texts.RSVP_TENTATIVE_TIP)):
                TextChip(row, label, key=value,
                         command=lambda picked, e=event: self._pick_rsvp(
                             e, picked),
                         tooltip=tip, bg=bg).pack(side="left", padx=2)
            return
        status = {"going": texts.RSVP_STATUS_GOING,
                  "declined": texts.RSVP_STATUS_DECLINED,
                  "tentative": texts.RSVP_STATUS_TENTATIVE}.get(rsvp, "")
        color = (GLASS["done_green"] if rsvp == "going"
                 else GLASS["text_soft"])
        tk.Label(row, text=status, font=theme.font(9, bold=True),
                 bg=bg, fg=color).pack(side="left")
        link = LinkLabel(row, texts.RSVP_RESET_LABEL, bg=bg,
                         command=lambda e=event: self._reset_rsvp(e))
        link.pack(side="left", padx=(8, 0))
        Tooltip.attach(link, texts.RSVP_RESET_TIP)
        self._rsvp_send_note(parent, event, bg)

    def _rsvp_send_note(self, parent, event, bg):
        """Судьба ответа после клика: отправлен, не отправлен
        или живёт только в Напоминалке — короткая строка под статусом."""
        state = event.get("rsvp_send")
        if state not in ("sent", "fail", "local"):
            return
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(0, 2))
        if state == "sent":
            note, color = texts.RSVP_SENT_NOTE, GLASS["text_soft"]
        elif state == "fail":
            note = texts.RSVP_FAIL_NOTE.format(
                error=event.get("rsvp_error") or "")
            color = GLASS["danger"]
        else:
            note, color = texts.RSVP_LOCAL_NOTE, GLASS["text_soft"]
        label = tk.Label(row, text=note, font=theme.font(8), bg=bg,
                         fg=color, anchor="w", justify="left",
                         wraplength=max(80, self._wrapwidth() - 20))
        label.pack(side="left")
        if state == "local":
            Tooltip.attach(label, texts.RSVP_LOCAL_HINT)
        elif state == "fail" and event.get("rsvp_error"):
            Tooltip.attach(label, str(event["rsvp_error"]))

    def _pick_rsvp(self, event, value):
        """Записать ответ об участии, не сбивая прокрутку списка."""
        top = self._scroll_fraction()
        self.app.set_event_rsvp(event, value)
        self._restore_scroll(top)

    def _reset_rsvp(self, event):
        """Стереть ответ — карточка снова предложит кнопки."""
        top = self._scroll_fraction()
        self.app.set_event_rsvp(event, None)
        self._restore_scroll(top)

    def _cal_track_button(self, parent, event, bg, padx=(6, 0)):
        """Кнопка-«глаза» в карточке: отслеживание изменений встречи.

        Открытый глаз — за встречей следят (по умолчанию — за всеми):
        после синхронизации карточка и уведомление расскажут
        о переносе или удалении. Щелчок меняет выбор; выбор переживает
        синхронизации и перезапуски.
        """

        def toggle(button):
            current = ical.event_tracked(event, self.app.track_mode())
            # вид меняется, пока кнопка ещё жива: refresh пересоберёт
            # карточку уже с новым состоянием
            button.set_tracked(not current)
            self.app.set_event_tracked(event, not current)

        tracked = ical.event_tracked(event, self.app.track_mode())
        # замыкание смотрит на button поздно — к щелчку он уже создан
        button = widgets.EyeButton(
            parent, tracked, command=lambda: toggle(button),
            tooltip_on=texts.TRACK_ON_TIP, tooltip_off=texts.TRACK_OFF_TIP,
            size=20, icon_size=12, bg=bg)
        button.pack(side="left", padx=padx)
        return button

    def _cal_lead_chips(self, parent, event, bg):
        """Строка «Напомнить:» в карточке встречи — ЕДИНСТВЕННАЯ метка.

        Время напоминания о встречах едино для всех и задаётся только
        в параметрах («Напоминать о встречах заранее»: метки «5 мин» /
        «15 мин» / «1 час» или любое число минут). Карточка показывает
        это значение одной подсвеченной меткой — переносить напоминание
        по отдельным встречам больше не нужно, при любом выборе
        пользователя действует одно и то же время.
        """
        lead = ical.event_lead(event, self.app.event_lead_default())
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(4, 0))
        tk.Label(row, text=texts.CAL_REMIND_ROW, font=theme.font(9),
                 bg=bg, fg=GLASS["text_soft"]).pack(side="left",
                                                   padx=(0, 6))
        TextChip(row, texts.lead_minutes_label(lead), key=lead,
                 selected=True, tooltip=texts.CAL_LEAD_TIP.format(
                     min=lead), bg=bg).pack(side="left", padx=2)

    def _cal_soon_note(self, parent, event, bg):
        """Встреча ближе 15 минут: напоминание вот-вот сработает
        (или уже сработало) — карточка говорит об этом спокойно,
        без лишних кнопок."""
        lead = ical.event_lead(event, self.app.event_lead_default())
        now = time.time()
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(4, 0))
        IconLabel(row, "bell", size=13, color=GLASS["accent"],
                  bg=bg).pack(side="left", padx=(0, 6))
        remind_at = float(event.get("start") or 0) - lead * 60
        if remind_at <= now:
            note = texts.CAL_LEAD_FIRED
        else:
            note = texts.CAL_LEAD_SOON_FIRE.format(
                when=util.remind_when(remind_at, now))
        tk.Label(row, text=note, font=theme.font(9, italic=True), bg=bg,
                 fg=GLASS["text_soft"], anchor="w",
                 wraplength=max(80, self._wrapwidth() - 20)).pack(
            fill="x")

    def _on_sync_status(self, _ok, _message, _count, changed=False):
        """Фоновая проверка календаря закончилась — оживить панель.

        Расписание изменилось — полный кадр: обновляется любая вкладка
        и счётчики, прокрутка сохраняется, чтобы читающий список
        не «прыгал» в начало. Изменений нет — лишь лёгкая строка
        состояния на вкладке «Календарь», без перестройки списка.
        """
        try:
            if not (self.winfo_exists() and self.visible):
                return
            if changed:
                top = self._scroll_fraction()
                self.refresh()
                self._restore_scroll(top)
            elif self.tab == "calendar":
                self.refresh_cal_status()
        except Exception:
            pass

    def _group_header(self, title, count, bg, fg):
        head = tk.Frame(self.inner, bg=bg, height=22)
        head.pack(fill="x", pady=(6, 2))
        head.pack_propagate(False)
        tk.Label(head, text="{0} — {1}".format(title, count),
                 font=theme.font(9, bold=True), bg=bg, fg=fg).pack(
            side="left", padx=8)

    def _time_label(self, task):
        """Подпись времени: будущему — «напомнить в …», сработавшему
        только что — спокойное «напомнить сейчас», и лишь заметно
        опоздавшему — красное «просрочено — было …». Напоминание,
        пришедшее вовремя, просроченным не считается.

        Задача-период живёт до конца периода: пока «ПО …» не прошло,
        просрочки нет — красная пометка появляется только когда
        закончился весь период, и говорит это честно.
        """
        now = time.time()
        if task.remind_at is None:
            return texts.NO_REMINDER, GLASS["text_soft"]
        state = model.task_state(task, now)
        period_end = getattr(task, "period_end", None)
        if state == "overdue":
            if period_end is not None:
                return (texts.OVERDUE_PERIOD_AT.format(
                            end=util.human_day(period_end).lower()),
                        GLASS["danger"])
            when = util.remind_when(task.remind_at, now)
            return texts.OVERDUE_AT.format(when=when), GLASS["danger"]
        if state == "now":
            return texts.REMIND_NOW, GLASS["text_soft"]
        return texts.REMIND_AT.format(
            when=util.remind_when(task.remind_at, now)), GLASS["text_soft"]

    # ---------- карточки ----------
    def _card_active(self, task):
        card = tk.Frame(self.inner, bg=GLASS["white"], highlightthickness=1,
                        highlightbackground=GLASS["card_border"])
        card.pack(fill="x", pady=4, padx=1)
        strip = tk.Frame(card, width=4,
                        bg=theme.PRIORITY_COLORS[task.priority]["bright"])
        strip.pack(side="left", fill="y")
        strip.pack_propagate(False)

        body = tk.Frame(card, bg=GLASS["white"])
        body.pack(side="left", fill="both", expand=True, padx=8, pady=7)

        top = tk.Frame(body, bg=GLASS["white"])
        top.pack(fill="x")
        PriorityDot(top, task.priority, selected=True, size=16,
                    bg=GLASS["white"]).pack(side="left", padx=(0, 6))
        task_title = tk.Label(top, text=task.text, font=theme.font(10),
                              bg=GLASS["white"], fg=GLASS["text"],
                              justify="left", anchor="w",
                              wraplength=self._wrapwidth())
        # тот же честный перенос, что и у названий встреч: фактическая
        # ширина строки, а не оценка мимо кружка приоритета и кнопок
        widgets.fit_wraplength(task_title)
        task_title.pack(side="left", fill="x", expand=True)
        state = self.confirming.get(task.id)
        if task.recur_kind:
            # задача с «Периодичностью»: техническая логика кружков
            # ломается НАМЕРЕННО — зелёный не завершает, а продолжает
            # расписание (задача остаётся активной), красный
            # завершает ПОЛОЖИТЕЛЬНО и навсегда; оба — одним щелчком,
            # без комментария и «нажмите ещё раз». Переносить
            # минутами и часами такую задачу нельзя — кнопки нет
            OrbButton(top, "green", size=22,
                      command=lambda t=task: self._recur_go(t),
                      tooltip=texts.RECUR_KEEP_TIP,
                      bg=GLASS["white"]).pack(side="left", padx=(4, 2))
            OrbButton(top, "red", size=22,
                      command=lambda t=task: self._recur_stop(t),
                      tooltip=texts.RECUR_STOP_TIP,
                      bg=GLASS["white"]).pack(side="left", padx=2)
        else:
            OrbButton(top, "green", size=22, armed=(state == "done"),
                      command=lambda t=task: self._confirm(t, "done"),
                      tooltip=texts.BUTTON_DONE_TIP,
                      bg=GLASS["white"]).pack(side="left", padx=(4, 2))
            OrbButton(top, "red", size=22, armed=(state == "cancel"),
                      command=lambda t=task: self._confirm(t, "cancel"),
                      tooltip=texts.BUTTON_CANCEL_TIP,
                      bg=GLASS["white"]).pack(side="left", padx=2)
            OrbButton(top, "amber", size=22,
                      armed=(task.id in self.postponing),
                      command=lambda t=task: self._toggle_postpone(t),
                      tooltip=texts.BUTTON_POSTPONE_TIP,
                      bg=GLASS["white"]).pack(side="left", padx=2)

        label, color = self._time_label(task)
        # длинные подписи («напомнить 30 декабря 2026 г., 12:05»,
        # «просрочено — было …») переносятся, а не бреются краем
        tk.Label(body, text=label, font=theme.font(9), bg=GLASS["white"],
                 fg=color, anchor="w",
                 wraplength=max(200, self._wrapwidth() - 20)
                 ).pack(fill="x")

        if task.recur_kind:
            # строка расписания: «Периодичность: каждую неделю —
            # вторник, 14:30» / «каждый месяц — среда 2-й недели, 14:30».
            # Строка может оказаться длиннее карточки — честный перенос
            # вместо обрезания последних символов
            tk.Label(body,
                     text=(texts.TASK_RECUR_WEEK_LINE
                           if task.recur_kind == "week"
                           else texts.TASK_RECUR_MONTH_LINE).format(
                         when=scheduler.recur_when_label(
                             task.recur_kind, task.recur_at)),
                     font=theme.font(9), bg=GLASS["white"],
                     fg=GLASS["text"], anchor="w",
                     wraplength=max(200, self._wrapwidth() - 20)
                     ).pack(fill="x")
        elif task.period_end is not None:
            # задача-срок: отдельная строка «Период: с … по …» или
            # «В течении: с … по …» — границы промежутка видны сразу,
            # без наведения; вид срока подсказывает, чем он заведён
            tk.Label(body, text=(texts.TASK_WITHIN_LINE
                                 if task.span_kind == "within"
                                 else texts.TASK_PERIOD_LINE).format(
                start=util.human_day(task.remind_at).lower(),
                end=util.human_day(task.period_end).lower()),
                font=theme.font(9), bg=GLASS["white"],
                fg=GLASS["text"], anchor="w",
                wraplength=max(200, self._wrapwidth() - 20)).pack(fill="x")

        if task.tags:
            self._tags_row(body, task, GLASS["white"])

        if state and not task.recur_kind:
            row_c = tk.Frame(body, bg=GLASS["white"])
            row_c.pack(fill="x", pady=(5, 0))
            entry = PlaceholderEntry(row_c, placeholder=texts.COMMENT_PLACEHOLDER,
                                     font=theme.font(9), bg="#F7FBFF",
                                     fg=GLASS["text"], relief="flat",
                                     highlightthickness=1,
                                     highlightbackground=GLASS["entry_border"],
                                     highlightcolor=GLASS["accent"])
            entry.pack(side="left", fill="x", expand=True, ipady=2)
            # отмена случайного нажатия: задача останется активной
            FlatButton(row_c, "close", size=20, icon_size=12,
                       color=GLASS["cancel_red"], bg=GLASS["white"],
                       command=lambda t=task: self._cancel_confirm(t),
                       tooltip=texts.COMMENT_CANCEL_TIP).pack(
                side="left", padx=(5, 0))
            entry.set_value(self.drafts.setdefault(task.id, ""))
            entry.bind("<KeyRelease>",
                       lambda e, t=task: self._save_draft(t, e))
            entry.bind("<Escape>", lambda e, t=task:
                       (self._cancel_confirm(t), "break")[1])
            entry.bind("<Return>", lambda e, t=task: (self._confirm(t, state),
                                                      "break")[1])
            if self._focus_comment == task.id:
                entry.focus_set()
                self._focus_comment = None
            tk.Label(body, text=texts.CONFIRM_HINT, font=theme.font(8),
                     bg=GLASS["white"], fg=GLASS["text_soft"]).pack(
                fill="x", pady=(3, 0))

        if task.id in self.postponing and not task.recur_kind:
            self._postpone_block(body, task)

    def _recur_go(self, task):
        """Зелёный кружок периодичности в списке — напомним снова.

        Одним щелчком, без комментария и «нажмите ещё раз»:
        расписание едет на следующий срок, задача остаётся активной
        и в «Завершённые» не попадает.
        """
        self.confirming.pop(task.id, None)
        self.app.recur_ack(task)

    def _recur_stop(self, task):
        """Красный кружок периодичности в списке — завершить навсегда.

        Задача завершается ПОЛОЖИТЕЛЬНО — как выполненная:
        напоминания прекращаются, она видна в «Завершённых» среди
        выполненных. Одним щелчком — так решено для «Периодичности».
        """
        self.confirming.pop(task.id, None)
        self.app.recur_finish(task)

    def _tags_row(self, parent, task, bg):
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(3, 0))
        for tag in task.tags[:6]:
            TagPill(row, tag, command=self._tag_search, bg=bg).pack(
                side="left", padx=(0, 4))

    def _postpone_block(self, parent, task):
        """Блок переноса: быстрые метки и приоритет — и только они.

        «В течении» и «Период» — свойство создания задачи, и при
        переносе их больше нет: перенос — это выбор другого дня
        для ОДНОГО напоминания. Меткой переноса срок задачи
        снимается: задача снова обычная, с одним напоминанием.
        """
        bg = "#F3F9FE"
        box = tk.Frame(parent, bg=bg, highlightthickness=1,
                       highlightbackground=GLASS["entry_border"])
        box.pack(fill="x", pady=(6, 0))
        self._pack_postpone_chips(box, task)
        row2 = tk.Frame(box, bg=bg)
        row2.pack(fill="x", padx=8, pady=(4, 8))
        tk.Label(row2, text=texts.POSTPONE_PRIORITY_LABEL, font=theme.font(9),
                 bg=bg, fg=GLASS["text_soft"], anchor="w").pack(
            side="left", padx=(0, 6))
        current = self.pending_priority.get(task.id, task.priority)
        for priority in model.PRIORITIES:
            PriorityDot(row2, priority, selected=(priority == current),
                        size=16, bg=bg,
                        command=lambda p, t=task: self._set_pending(t, p),
                        tooltip=texts.PRIORITY_TIPS[priority]).pack(
                side="left", padx=2)

    def _pack_postpone_chips(self, box, task):
        avail = max(150, int(self.app.settings["panel_width"]) - 76)
        items = []
        for key in texts.CHIP_ORDER:
            items.append((texts.CHIP_LABELS[key], key,
                          lambda k, t=task: self._postpone_now(t, k), None))
        widgets.pack_chip_rows(box, "#F3F9FE", items, avail,
                              label_text=texts.POSTPONE_TITLE)

    def _card_completed(self, task):
        done = task.status == model.STATUS_DONE
        bg = GLASS["done_bg"] if done else GLASS["cancel_bg"]
        strip_color = (theme.PRIORITY_COLORS["low"]["bright"] if done
                       else theme.PRIORITY_COLORS["high"]["bright"])
        card = tk.Frame(self.inner, bg=bg, highlightthickness=1,
                        highlightbackground=GLASS["card_border"])
        card.pack(fill="x", pady=4, padx=1)
        strip = tk.Frame(card, width=4, bg=strip_color)
        strip.pack(side="left", fill="y")
        strip.pack_propagate(False)

        body = tk.Frame(card, bg=bg)
        body.pack(side="left", fill="both", expand=True, padx=8, pady=6)

        top = tk.Frame(body, bg=bg)
        top.pack(fill="x")
        PriorityDot(top, task.priority, selected=True, size=14,
                    bg=bg).pack(side="left", padx=(0, 6))
        label = tk.Label(top, text=task.text, font=theme.font(10,
                         overstrike=True),
                         bg=bg, fg=GLASS["text_soft"],
                         justify="left", anchor="w",
                         wraplength=self._wrapwidth() - 20)
        label.pack(side="left", fill="x", expand=True)
        FlatButton(top, "undo", size=22, icon_size=14,
                   color=GLASS["accent"], command=lambda t=task:
                   self._restore(t),
                   tooltip=texts.BUTTON_RESTORE_TIP, bg=bg).pack(side="right")

        when = util.human_day_time(task.completed_at or task.created_at)
        tk.Label(body, text=texts.COMPLETED_AT.format(when=when),
                 font=theme.font(9), bg=bg,
                 fg=GLASS["text_soft"], anchor="w").pack(fill="x")
        if task.comment:
            tk.Label(body, text=texts.COMMENT_LINE.format(text=task.comment),
                     font=theme.font(9, italic=True), bg=bg,
                     fg=GLASS["text"], justify="left", anchor="w",
                     wraplength=self._wrapwidth()).pack(fill="x", pady=(2, 0))
        if task.tags:
            self._tags_row(body, task, bg)

        count = task.postpones
        tip = texts.LOG_TOOLTIP.format(
            created=util.human_day_time(task.created_at),
            priority=texts.PRIORITY_LABELS.get(task.initial_priority, "—"),
            count="{0} {1}".format(count,
                                   util.plural(count, "раз", "раза", "раз")))
        Tooltip.attach(label, tip)

    # ---------- действия ----------
    def _save_draft(self, task, event):
        widget = event.widget
        self.drafts[task.id] = widget.value()

    def _confirm(self, task, kind):
        current = self.confirming.get(task.id)
        if current == kind:
            comment = self.drafts.pop(task.id, "")
            self.confirming.pop(task.id, None)
            self._focus_comment = None
            self.app.complete(task, kind == "done", comment)
        else:
            self.confirming[task.id] = kind
            self._focus_comment = task.id
            self.refresh()

    def _cancel_confirm(self, task):
        """Отменить подготовку завершения: задача остаётся активной."""
        self.confirming.pop(task.id, None)
        self.drafts.pop(task.id, None)
        self._focus_comment = None
        self.refresh()

    def _toggle_postpone(self, task):
        if task.id in self.postponing:
            self.postponing.discard(task.id)
        else:
            self.postponing.add(task.id)
        self.refresh()

    def _set_pending(self, task, priority):
        self.pending_priority[task.id] = priority
        self.refresh()

    def _postpone_now(self, task, chip_key):
        priority = self.pending_priority.pop(task.id, None)
        self.postponing.discard(task.id)
        self.app.postpone(task, chip_key, priority)

    def _restore(self, task):
        self.app.restore(task)

    def _update_footer(self):
        if self.tab == "calendar":
            if self._total:
                word = util.plural(self._total, *texts.WORD_MEETING)
                self.footer_info.configure(
                    text=texts.CAL_FOOTER_COUNT.format(count=self._total,
                                                        word=word))
            else:
                self.footer_info.configure(text="")
            self.footer_link.pack_forget()
            return
        if self.tab == "completed" and self.completed_filter == "meetings":
            self.footer_info.configure(
                text=texts.COMPLETED_MEETINGS_FOOTER.format(
                    count=self._total))
            self.footer_link.pack_forget()
            return
        if self.tab == "tags":
            if self._total:
                self.footer_info.configure(text="")
            else:
                self.footer_info.configure(text="")
            self.footer_link.pack_forget()
            return
        if self._shown < self._total:
            self.footer_info.configure(text=texts.FOOTER_SHOWN.format(
                shown=self._shown, total=self._total))
            self.footer_link.pack(side="right", padx=12)
        else:
            if self._total:
                word = util.plural(self._total, *texts.WORD_TASK)
                self.footer_info.configure(
                    text=texts.FOOTER_COUNT.format(count=self._total, word=word))
            else:
                self.footer_info.configure(text="")
            self.footer_link.pack_forget()

    def _on_escape(self, _event):
        if self._query():
            self._clear_search()
        elif self.confirming:
            self.confirming.clear()
            self._focus_comment = None
            self.refresh()
        elif self.postponing:
            self.postponing.clear()
            self.refresh()
        elif self.input_visible:
            self.toggle_input(False)
        else:
            self.hide()
        return "break"
