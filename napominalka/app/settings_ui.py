# -*- coding: utf-8 -*-
"""Окно настроек: панель, уведомления, списки, календарь, VK Почта."""
import time
import tkinter as tk
from tkinter import messagebox

import fade
import settings as settings_mod
import sound
import texts
import theme
import util
from widgets import LinkLabel, TextChip, Tooltip, VistaButton

GLASS = theme.COLORS
BG = "#F2F7FC"

_LAST_N = [(0, texts.LAST_N_ALL), (10, texts.LAST_N_LAST.format(n=10)),
           (20, texts.LAST_N_LAST.format(n=20)),
           (50, texts.LAST_N_LAST.format(n=50))]


class SettingsWindow(tk.Toplevel):
    """Диалог настроек приложения."""

    def __init__(self, app):
        self.app = app
        super().__init__(app.root)
        # окно сознательно спрятано до конца постройки: оно появится
        # на экране один раз — уже в готовом виде и с проявлением,
        # как открываются окна Windows, — без кадра «сырой» геометрии
        self.withdraw()
        self.fader = fade.Fader(self)
        self._closing = False
        self.title("{0} — {1} ({2})".format(texts.SETTINGS_TITLE,
                                            texts.APP_NAME, texts.APP_BUILD))
        self.configure(bg=BG)
        self.attributes("-topmost", True)
        self.resizable(False, False)
        self._sounds = sound.available_sounds()
        self._sound_by_label = {label: name for name, label in self._sounds}
        self._label_by_name = {name: label for name, label in self._sounds}
        self._build()
        self._fill()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.app.sync.on_status(self._on_vk_status)
        self.grab_set()
        self.focus_force()
        self.update_idletasks()
        # окно растёт с числом разделов — на низких экранах ограничиваем
        # высоту экраном и включаем прокрутку
        width = self._body.winfo_reqwidth() + 26
        need = self._body.winfo_reqheight() + 22
        max_height = self.winfo_screenheight() - 60
        height = min(need, max_height)
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 3)
        self.geometry("{0}x{1}+{2}+{3}".format(width, height, x, y))
        # показать окно одним махом — и мягко проявить его прозрачностью
        self.fader.prepare()
        self.deiconify()
        self.fader.fade_in()

    # ---------- каркас ----------
    def _build(self):
        outer = tk.Frame(self, bg=BG)
        outer.pack(fill="both", expand=True)
        self.scroll_canvas = tk.Canvas(outer, highlightthickness=0, bg=BG)
        self.scrollbar = tk.Scrollbar(outer, orient="vertical", width=10,
                                      command=self.scroll_canvas.yview)
        self.scroll_canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side="right", fill="y")
        self.scroll_canvas.pack(side="left", fill="both", expand=True)
        body = tk.Frame(self.scroll_canvas, bg=BG, padx=16, pady=12)
        self._body = body
        window_id = self.scroll_canvas.create_window((0, 0), window=body,
                                                     anchor="nw")
        body.bind("<Configure>", lambda e: self.scroll_canvas.configure(
            scrollregion=self.scroll_canvas.bbox("all")))
        self.scroll_canvas.bind(
            "<Configure>", lambda e: self.scroll_canvas.itemconfigure(
                window_id, width=e.width))

        self._section(body, texts.SECTION_PANEL)
        self.var_side = tk.StringVar(value="right")
        row = self._row(body)
        self._note(row, texts.SETTING_SIDE)
        for value, label in (("left", texts.SETTING_SIDE_LEFT),
                             ("right", texts.SETTING_SIDE_RIGHT)):
            tk.Radiobutton(row, text=label, variable=self.var_side,
                           value=value, font=theme.font(10), bg=BG,
                           fg=GLASS["text"], selectcolor=GLASS["white"],
                           activebackground=BG,
                           highlightthickness=0).pack(side="left", padx=6)
        self._help(row, texts.SETTING_SIDE_HINT)
        self.var_width = tk.IntVar(value=380)
        row = self._row(body)
        self._note(row, texts.SETTING_WIDTH)
        self._spin(row, self.var_width, settings_mod.PANEL_WIDTH_MIN,
                   settings_mod.PANEL_WIDTH_MAX, 20)
        self._note(row, texts.UNIT_PIXELS)
        self._help(row, texts.SETTING_WIDTH_HINT)
        self.var_brow = tk.IntVar(value=200)
        row = self._row(body)
        self._note(row, texts.SETTING_BROW)
        self._spin(row, self.var_brow, settings_mod.BROW_HEIGHT_MIN,
                   settings_mod.BROW_HEIGHT_MAX, 20)
        self._note(row, texts.UNIT_PIXELS)
        self._help(row, texts.SETTING_BROW_HINT)

        self._section(body, texts.SECTION_NOTIFY)
        self.var_sound = tk.StringVar(value="")
        row = self._row(body)
        self._note(row, texts.SETTING_SOUND)
        self.combo_sound = self._combo(
            row, [label for _name, label in self._sounds], self.var_sound, 26)
        VistaButton(row, texts.SETTING_SOUND_TEST, command=self._test_sound,
                    bg=BG).pack(side="left", padx=6)
        self._help(row, texts.SETTING_SOUND_HINT)
        self.var_overdue = tk.BooleanVar(value=True)
        row = self._row(body)
        tk.Checkbutton(row, text=texts.SETTING_SHOW_OVERDUE,
                       variable=self.var_overdue, font=theme.font(9), bg=BG,
                       fg=GLASS["text"], selectcolor=GLASS["white"],
                       activebackground=BG, highlightthickness=0,
                       wraplength=400, justify="left").pack(
            side="left", anchor="w")
        self._help(row, texts.SETTING_SHOW_OVERDUE_HINT)

        self._section(body, texts.SECTION_LISTS)
        row = self._row(body)
        self._note(row, texts.SETTING_PRIORITIES)
        self.var_low = tk.BooleanVar(value=True)
        self.var_medium = tk.BooleanVar(value=True)
        self.var_high = tk.BooleanVar(value=True)
        for var, label in ((self.var_low, texts.PRIORITY_LOW),
                           (self.var_medium, texts.PRIORITY_MEDIUM),
                           (self.var_high, texts.PRIORITY_HIGH)):
            tk.Checkbutton(row, text=label, variable=var, bg=BG,
                           fg=GLASS["text"], font=theme.font(9),
                           selectcolor=GLASS["white"], activebackground=BG,
                           highlightthickness=0).pack(side="left", padx=6)
        self._help(row, texts.SETTING_PRIORITIES_HINT)
        self.var_last_n = tk.StringVar(value=texts.LAST_N_ALL)
        row = self._row(body)
        self._note(row, texts.SETTING_LAST_N)
        self._combo(row, [label for _n, label in _LAST_N],
                    self.var_last_n, 16)
        self._help(row, texts.SETTING_LAST_N_HINT)

        self._section(body, texts.SECTION_CALENDAR)
        # время напоминания о встречах: три метки-образца + любое число
        # минут; значение ЕДИНО для всех встреч — в карточке каждой
        # встречи строка «Напомнить:» показывает его одной меткой
        self.var_lead = tk.IntVar(value=5)
        row = self._row(body)
        self._note(row, texts.SETTING_EVENT_LEAD)
        self._lead_chips = []
        for minutes, label in texts.CAL_LEAD_LABELS:
            chip = TextChip(row, label, key=minutes,
                            command=self._pick_lead_minutes, bg=BG)
            chip.pack(side="left", padx=(6, 0))
            self._lead_chips.append(chip)
        self._spin(row, self.var_lead, 1, 24 * 60, 1)
        self._note(row, texts.UNIT_MINUTES)
        self._help(row, texts.SETTING_EVENT_LEAD_HINT)
        self._sync_lead_chips()
        self.var_lead.trace_add("write", lambda *_a: self._sync_lead_chips())

        # часовой пояс живёт «под капотом»: программа всегда ориентируется
        # на часы компьютера и перечитывает пояс при каждом обновлении
        # календаря — отдельная строка в параметрах не нужна

        # отслеживание изменений встреч: за всеми или вручную («глаза»)
        self.var_track = tk.StringVar(value="all")
        row = self._row(body)
        self._note(row, texts.SETTING_TRACK)
        for value, label in (("all", texts.TRACK_MODE_ALL),
                             ("manual", texts.TRACK_MODE_MANUAL)):
            tk.Radiobutton(row, text=label, variable=self.var_track,
                           value=value, font=theme.font(9), bg=BG,
                           fg=GLASS["text"], selectcolor=GLASS["white"],
                           activebackground=BG,
                           highlightthickness=0).pack(side="left", padx=6)
        self._help(row, texts.SETTING_TRACK_HINT)

        # «Реакция на событие календаря»: галочка включает и выключает
        # строку «Пойдёте?» с кнопками «Иду» / «Не иду» / «Может быть»
        # в карточках встреч и в уведомлениях; ответ уходит в календарь
        self.var_rsvp = tk.BooleanVar(value=True)
        row = self._row(body)
        tk.Checkbutton(row, text=texts.SETTING_RSVP,
                       variable=self.var_rsvp, font=theme.font(9), bg=BG,
                       fg=GLASS["text"], selectcolor=GLASS["white"],
                       activebackground=BG, highlightthickness=0,
                       wraplength=400, justify="left").pack(
            side="left", anchor="w")
        self._help(row, texts.SETTING_RSVP_HINT)

        self._build_vkmail(body)
        self._build_debug(body)

        bar = tk.Frame(body, bg=BG)
        bar.pack(fill="x", pady=(14, 0))
        LinkLabel(bar, texts.EXIT_APP, command=self._exit_app,
                  bg=BG).pack(side="left")
        VistaButton(bar, texts.LOG_BUTTON, command=self._open_journal,
                    bg=BG, padx=10).pack(side="right", padx=4)
        VistaButton(bar, texts.BUTTON_RESET, command=self._reset, bg=BG,
                    padx=12).pack(side="right", padx=4)
        VistaButton(bar, texts.BUTTON_CANCEL, command=self.close, bg=BG,
                    padx=12).pack(side="right", padx=4)
        VistaButton(bar, texts.BUTTON_SAVE, command=self._save, primary=True,
                    bg=BG, padx=16).pack(side="right", padx=4)

    def _build_debug(self, body):
        """Раздел «Отладка»: тумблер панели генерации тестовых данных."""
        self._section(body, texts.SECTION_DEBUG)
        self.var_debug = tk.BooleanVar(value=False)
        row = self._row(body)
        tk.Checkbutton(row, text=texts.SETTING_DEBUG,
                       variable=self.var_debug, font=theme.font(9),
                       bg=BG, fg=GLASS["text"], selectcolor=GLASS["white"],
                       activebackground=BG, highlightthickness=0).pack(
            side="left", anchor="w")
        self._help(row, texts.SETTING_DEBUG_HINT)

    # --- помощники ---
    def _build_vkmail(self, body):
        """Раздел синхронизации с календарём VK Почты."""
        self._section(body, texts.SECTION_VKMAIL)
        self.var_vk_enabled = tk.BooleanVar(value=False)
        row = self._row(body)
        tk.Checkbutton(row, text=texts.VK_ENABLE,
                       variable=self.var_vk_enabled, font=theme.font(9),
                       bg=BG, fg=GLASS["text"], selectcolor=GLASS["white"],
                       activebackground=BG, highlightthickness=0,
                       wraplength=400, justify="left").pack(
            side="left", anchor="w")
        self._help(row, texts.VK_ENABLE_HINT)

        row = self._row(body)
        self._note(row, texts.VK_URL_LABEL)
        self.ent_vk_url = tk.Entry(row, font=theme.font(9), width=40,
                                   bg=GLASS["white"], fg=GLASS["text"],
                                   relief="flat", highlightthickness=1,
                                   highlightbackground=GLASS["entry_border"],
                                   highlightcolor=GLASS["accent"],
                                   insertbackground=GLASS["text"])
        self.ent_vk_url.pack(side="left", padx=6, fill="x", expand=True)
        self._entry_menu(self.ent_vk_url)
        self._help(row, texts.VK_URL_HINT)

        row = self._row(body)
        self._vk_help = None
        VistaButton(row, texts.VK_WHERE_BUTTON, command=self._vk_show_help,
                    bg=BG).pack(side="left", padx=6)

        # учётные данные домена: логин и пароль для календаря; кнопок
        # «Вставить» больше нет — поля принимают Ctrl+V из буфера обмена
        # (и меню правой кнопки мыши остаётся про запас)
        row = self._row(body)
        self._note(row, texts.VK_LOGIN_LABEL)
        self.ent_vk_login = self._entry(row, 22)
        self._help(row, texts.VK_CRED_HINT)
        row = self._row(body)
        self._note(row, texts.VK_PASSWORD_LABEL)
        self.ent_vk_password = self._entry(row, 22, show="•")
        self.ent_vk_password._keep_spaces = True
        self._help(row, texts.VK_PASSWORD_HINT)

        row = self._row(body)
        self._note(row, texts.VK_POLL_LABEL)
        self.var_vk_poll = tk.IntVar(value=5)
        self._spin(row, self.var_vk_poll, settings_mod.VK_POLL_MIN,
                   settings_mod.VK_POLL_MAX, 1)
        self._note(row, texts.UNIT_MINUTES)
        self._help(row, texts.VK_POLL_HINT)
        VistaButton(row, texts.VK_SYNC_BUTTON, command=self._vk_sync_now,
                    bg=BG).pack(side="left", padx=10)
        self.var_vk_status = tk.StringVar(value=texts.VK_STATUS_OFF)
        self.lbl_vk_status = tk.Label(body, textvariable=self.var_vk_status,
                                      font=theme.font(9, bold=True), bg=BG,
                                      fg=GLASS["text_soft"], wraplength=440,
                                      justify="left", anchor="w")
        self.lbl_vk_status.pack(fill="x", padx=4)

    def _section(self, parent, title):
        bar = tk.Frame(parent, bg=BG)
        bar.pack(fill="x", pady=(10, 2))
        tk.Label(bar, text=title, font=theme.font(10, bold=True), bg=BG,
                 fg=GLASS["title_text"]).pack(side="left")
        tk.Frame(bar, bg=GLASS["entry_border"], height=1).pack(
            fill="x", side="bottom", pady=(3, 0))

    def _row(self, parent):
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=3)
        return row

    def _note(self, parent, text):
        tk.Label(parent, text=text, font=theme.font(9), bg=BG,
                 fg=GLASS["text"]).pack(side="left")

    def _help(self, row, text):
        """Маленький знак вопроса в конце строки параметра.

        Наведение курсора (или щелчок по знаку) показывает подсказку:
        что это за параметр и для чего он нужен. Все длинные пояснения
        уехали из окна в эти подсказки — параметры перестали быть
        раздутыми, а смысл каждого пункта по-прежнему доступен.
        """
        mark = tk.Label(row, text=texts.HELP_MARK,
                        font=theme.font(8, bold=True), bg=BG,
                        fg=GLASS["accent"], cursor="question_arrow")
        mark.pack(side="left", padx=(7, 0))
        Tooltip.attach(mark, text, delay=120)
        # «по нажатию»: щелчок показывает ту же подсказку сразу,
        # не дожидаясь наведения; увод курсора — прячет
        mark.bind("<ButtonPress>", lambda e: Tooltip._show(mark), add="+")
        return mark

    def _pick_lead_minutes(self, minutes):
        """Метка «5 мин» / «15 мин» / «1 час» — быстрый выбор времени."""
        self.var_lead.set(int(minutes))
        self._sync_lead_chips()

    def _sync_lead_chips(self):
        """Подсветить метку, совпадающую с числом минут; своё число
        (например, 18) — ни одна из трёх не подсвечена, поле говорит
        само за себя."""
        try:
            value = int(self.var_lead.get())
        except (TypeError, ValueError, tk.TclError):
            return
        for chip in getattr(self, "_lead_chips", []):
            chip.set_selected(int(chip.key) == value)

    def _spin(self, parent, var, low, high, step):
        spin = tk.Spinbox(parent, from_=low, to=high, increment=step,
                          textvariable=var, width=6, font=theme.font(9),
                          bg=GLASS["white"], fg=GLASS["text"], relief="flat",
                          highlightthickness=1, buttonbackground="#E4F1FC",
                          highlightbackground=GLASS["entry_border"])
        spin.pack(side="left", padx=6)
        return spin

    def _combo(self, parent, values, var, width):
        combo = tk.OptionMenu(parent, var, *values)
        combo.configure(font=theme.font(9), bg=GLASS["white"],
                        fg=GLASS["text"], relief="flat",
                        highlightthickness=1, activebackground=GLASS["white"],
                        highlightbackground=GLASS["entry_border"], width=width)
        menu = combo["menu"]
        menu.configure(font=theme.font(9), bg=GLASS["white"],
                       fg=GLASS["text"], activebackground=GLASS["accent_soft"])
        combo.pack(side="left", padx=6)
        return combo

    # --- поля ввода: вставка из буфера обмена ---

    def _entry(self, parent, width, show=""):
        """Поле ввода с меню правой кнопки мыши (Вставить и прочее).

        Стандартная вставка Ctrl+V работает в поле сама — отдельные
        кнопки «Вставить» напротив логина и пароля убраны.
        """
        entry = tk.Entry(parent, font=theme.font(9), width=width,
                         bg=GLASS["white"], fg=GLASS["text"], relief="flat",
                         highlightthickness=1,
                         highlightbackground=GLASS["entry_border"],
                         highlightcolor=GLASS["accent"],
                         insertbackground=GLASS["text"])
        if show:
            entry.configure(show=show)
        entry.pack(side="left", padx=6)
        self._entry_menu(entry)
        return entry

    def _paste_into(self, entry):
        """Надёжная вставка из буфера обмена — с понятной диагностикой.

        В поля логина и пароля пользователь чаще всего именно вставляет
        текст, но стандартная комбинация Ctrl+V в чужих средах (терминал,
        политики безопасности, экранная клавиатура) порой не срабатывает.
        Эта вставка читает буфер напрямую и заменяет содержимое поля
        целиком — без молчаливых отказов.
        """
        try:
            text = self.clipboard_get()
        except tk.TclError:
            messagebox.showinfo(texts.APP_NAME, texts.PASTE_EMPTY,
                                parent=self)
            return
        if not text:
            messagebox.showinfo(texts.APP_NAME, texts.PASTE_EMPTY,
                                parent=self)
            return
        if not getattr(entry, "_keep_spaces", False):
            text = text.strip()
        entry.delete(0, "end")
        entry.insert(0, text)
        entry.icursor("end")
        entry.xview_moveto(1.0)

    def _entry_menu(self, entry):
        """Меню правой кнопки мыши: Вставить, Копировать, Очистить."""
        menu = tk.Menu(self, tearoff=0, font=theme.font(9),
                       bg=GLASS["white"], fg=GLASS["text"],
                       activebackground=GLASS["accent_soft"])

        def paste():
            self._paste_into(entry)

        def copy():
            self.clipboard_clear()
            self.clipboard_append(entry.get())

        def clear():
            entry.delete(0, "end")

        menu.add_command(label=texts.PASTE_MENU_PASTE, command=paste)
        menu.add_command(label=texts.PASTE_MENU_COPY, command=copy)
        menu.add_command(label=texts.PASTE_MENU_CLEAR, command=clear)

        def popup(event):
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        entry.bind("<Button-3>", popup)

    # ---------- значения ----------
    def _fill(self):
        options = self.app.settings
        self.var_side.set(options["panel_side"] if options["panel_side"] in
                          settings_mod.PANEL_SIDES else "right")
        self.var_width.set(int(options["panel_width"]))
        self.var_brow.set(int(options["brow_height"]))
        self.var_sound.set(self._label_by_name.get(
            options.get("notify_sound", ""),
            self._label_by_name.get("", texts.SOUND_NONE)))
        self.var_overdue.set(bool(options["show_overdue"]))
        self.var_low.set(bool(options["filter_low"]))
        self.var_medium.set(bool(options["filter_medium"]))
        self.var_high.set(bool(options["filter_high"]))
        self.var_lead.set(int(options.get("event_lead_min", 5)))
        track_mode = str(options.get("track_mode") or "all")
        self.var_track.set(track_mode if track_mode in settings_mod.TRACK_MODES
                           else "all")
        self.var_rsvp.set(bool(options.get("rsvp_enabled", True)))
        label = next((l for n, l in _LAST_N if n == int(options["last_n"])),
                     texts.LAST_N_ALL)
        self.var_last_n.set(label)
        self.var_vk_enabled.set(bool(options.get("vk_enabled", False)))
        self.ent_vk_url.delete(0, "end")
        self.ent_vk_url.insert(0, str(options.get("vk_url", "") or ""))
        self.ent_vk_login.delete(0, "end")
        self.ent_vk_login.insert(
            0, str(options.get("vk_login", "") or ""))
        self.ent_vk_password.delete(0, "end")
        self.ent_vk_password.insert(
            0, util.unprotect_secret(options.get("vk_password", "") or ""))
        self.var_vk_poll.set(int(options.get("vk_poll_min", 5)))
        self.var_debug.set(bool(options.get("debug_mode", False)))
        if self.app.sync.last_sync_at or self.app.sync.last_error:
            self.var_vk_status.set(self._vk_state_text())
        else:
            self.var_vk_status.set(
                texts.VK_STATUS_OFF if not options.get("vk_enabled")
                else "")

    def _collect(self):
        last_n = 0
        for value, label in _LAST_N:
            if label == self.var_last_n.get():
                last_n = value
        # одна пара учётных данных — только для календаря
        login = self.ent_vk_login.get().strip()
        password = self.ent_vk_password.get()
        protected = util.protect_secret(password)
        return {
            "panel_side": self.var_side.get(),
            "panel_width": self.var_width.get(),
            "brow_height": self.var_brow.get(),
            "notify_sound": self._sound_by_label.get(self.var_sound.get(), ""),
            "show_overdue": bool(self.var_overdue.get()),
            "filter_low": bool(self.var_low.get()),
            "filter_medium": bool(self.var_medium.get()),
            "filter_high": bool(self.var_high.get()),
            "last_n": last_n,
            "event_lead_min": self.var_lead.get(),
            "track_mode": self.var_track.get(),
            "rsvp_enabled": bool(self.var_rsvp.get()),
            "vk_enabled": bool(self.var_vk_enabled.get()),
            "vk_url": self.ent_vk_url.get().strip(),
            "vk_login": login,
            "vk_password": protected,
            "vk_poll_min": self.var_vk_poll.get(),
            "debug_mode": bool(self.var_debug.get()),
        }

    # ---------- обработчики ----------
    def _save(self):
        self.app.apply_settings(self._collect())
        self.close()

    def _reset(self):
        if not messagebox.askyesno(texts.RESET_TITLE, texts.RESET_CONFIRM,
                                   parent=self):
            return
        defaults = settings_mod.DEFAULTS
        self.var_side.set(defaults["panel_side"])
        self.var_width.set(defaults["panel_width"])
        self.var_brow.set(defaults["brow_height"])
        self.var_sound.set(self._label_by_name.get(defaults["notify_sound"],
                                                   texts.SOUND_NONE))
        self.var_overdue.set(defaults["show_overdue"])
        self.var_low.set(defaults["filter_low"])
        self.var_medium.set(defaults["filter_medium"])
        self.var_high.set(defaults["filter_high"])
        self.var_lead.set(defaults["event_lead_min"])
        self.var_track.set(defaults["track_mode"])
        self.var_rsvp.set(defaults["rsvp_enabled"])
        self.var_last_n.set(texts.LAST_N_ALL)
        self.var_vk_enabled.set(defaults["vk_enabled"])
        self.ent_vk_url.delete(0, "end")
        self.ent_vk_login.delete(0, "end")
        self.ent_vk_password.delete(0, "end")
        self.var_vk_poll.set(defaults["vk_poll_min"])
        self.var_vk_status.set(texts.VK_STATUS_OFF)
        self.var_debug.set(defaults["debug_mode"])

    def _test_sound(self):
        name = self._sound_by_label.get(self.var_sound.get(), "")
        sound.play(name)

    def _vk_sync_now(self):
        """Немедленная проверка календаря — в фоне.

        Прежде кнопка читала уже сохранённые настройки, и всё, что
        набрали в окне, но не нажали «Сохранить», игнорировалось —
        отсюда и была ошибка «не указан источник встреч». Теперь кнопка
        сама применяет значения окна перед проверкой: вводить дважды
        не нужно.
        """
        try:
            self.app.apply_settings(self._collect())
        except Exception as error:
            self.app.report_error(texts.MSG_UI_ERROR, error)
            return
        self.var_vk_status.set(texts.VK_STATUS_WAIT)
        self.lbl_vk_status.configure(fg=GLASS["text_soft"])
        self.app.sync.sync_now()

    def _open_journal(self):
        """Открыть «журнал работы.txt» — глазами пользователя.

        Журнал пишется всегда, а кнопка показывает, где он лежит:
        это снимает вопрос «файл лога не создаётся».
        """
        journal = getattr(self.app, "journal", None)
        if journal is None:
            return
        journal.write("Журнал открыт из настроек.")
        if not util.open_path(journal.path):
            messagebox.showinfo(
                texts.APP_NAME,
                texts.LOG_OPEN_FAIL.format(path=journal.path),
                parent=self)

    def _vk_show_help(self):
        """Пошаговая инструкция «Где взять ссылку?» — одно окно.

        Повторное нажатие не плодит копии: открытое окно просто
        поднимается наверх.
        """
        window = self._vk_help
        if window is not None and window.winfo_exists():
            window.lift()
            window.focus_force()
            return
        self._vk_help = _VkHelpWindow(self)

    def _on_vk_status(self, ok, message, _count, _changed=False):
        """Итог фоновой проверки — в окно настроек (поток интерфейса)."""
        if not self.winfo_exists():
            return
        self.var_vk_status.set(message)
        self.lbl_vk_status.configure(
            fg=GLASS["done_green"] if ok else GLASS["danger"])

    def _vk_state_text(self):
        if self.app.sync.last_error:
            return texts.VK_STATUS_ERROR.format(
                error=self.app.sync.last_error)
        when = util.zone_stamp("%H:%M",
                               self.app.sync.last_sync_at or time.time())
        return texts.VK_STATUS_OK_EMPTY.format(when=when)

    def _exit_app(self):
        self.close()
        self.app.quit_app()

    def close(self):
        if getattr(self, "_closing", False):
            return          # повторное закрытие не растворяет окно дважды
        self._closing = True
        try:
            self.app.sync.remove_status_listener(self._on_vk_status)
        except Exception:
            pass
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.app.settings_window = None
        # короткое растворение — и окно убрано; без прозрачности — сразу
        self.fader.fade_out(self.destroy)


def _wrapped_line_count(text, width_chars):
    """Сколько строк займёт текст в окне заданной ширины (в символах).

    У Tk в count(…, "displaylines") две беды: новые версии возвращают
    кортеж вместо числа (int() падает), а до раскладки окна перенос
    считается по нулевой ширине — выходило втрое больше правды.
    Прежнее окно из-за этого молча обрезало длинную справку без
    прокрутки. Здесь перенос считаем сами — по строкам текста.
    """
    width = max(1, width_chars)
    if not text:
        return 1
    total = 1
    for line in text.split("\n"):
        total += max(1, -(-len(line) // width))
    return total


class _VkHelpWindow(tk.Toplevel):
    """Инструкция «Где взять ссылку?»: шаги для VK WorkSpace (CalDAV)
    и веб-Outlook («Публикация календаря»).

    Текст можно выделить и скопировать — например, чтобы послать
    коллеге. Появление и закрытие — те же мягкие прозрачности,
    что и у остальных окон программы.
    """

    def __init__(self, owner):
        self._closing = False
        super().__init__(owner)
        # до конца постройки окно спрятано: появится готовым — с мягким
        # проявлением и без кадра «сырой» геометрии
        self.withdraw()
        self.fader = fade.Fader(self)
        self.title(texts.VK_HELP_TITLE)
        self.configure(bg=BG)
        self.attributes("-topmost", True)
        self.resizable(False, False)

        # текст и прокрутка живут в контейнере-рамке: упаковка полосы
        # ВНУТРИ самого Text — известная ловушка Tk: пакер в этом случае
        # считает нужный размер виджета по детям (10×1 у полосы), и окно
        # сжимается до спичечной коробки вместо 58×28 строк
        box = tk.Frame(self, bg=BG)
        text = tk.Text(box, font=theme.font(9), bg=GLASS["white"],
                       fg=GLASS["text"], relief="flat", highlightthickness=1,
                       highlightbackground=GLASS["entry_border"],
                       highlightcolor=GLASS["accent"], wrap="word",
                       width=58, height=17, padx=10, pady=8)
        text.insert("1.0", texts.VK_HELP_TEXT)
        # высота — по нашему подсчёту строк с переносами (см.
        # _wrapped_line_count); на низких экранах лишнее уходит
        # под прокрутку. Порог 26, а не 28: запас в две строки
        # страхует от обрезки, если реальный перенос чуть плотнее
        # нашего подсчёта
        need_lines = _wrapped_line_count(texts.VK_HELP_TEXT,
                                          int(text.cget("width")))
        text.configure(height=min(need_lines, 28))
        if need_lines > 26:
            scrollbar = tk.Scrollbar(box, orient="vertical", width=10,
                                    command=text.yview)
            text.configure(yscrollcommand=scrollbar.set)
            scrollbar.pack(side="right", fill="y")
        text.configure(state="disabled")     # только чтение и копирование
        text.pack(side="left", fill="both", expand=True)
        box.pack(fill="both", expand=True, padx=14, pady=(14, 0))

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", pady=(10, 12))
        VistaButton(bar, texts.VK_HELP_CLOSE, command=self.close,
                    bg=BG, padx=14).pack()
        self.bind("<Escape>", lambda _event: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.update_idletasks()
        self._center_over(owner)
        self.fader.prepare()
        self.deiconify()
        self.fader.fade_in()
        self.focus_force()

    def _center_over(self, owner):
        """По центру окна настроек; если его уже нет — по центру экрана."""
        width, height = self.winfo_reqwidth(), self.winfo_reqheight()
        try:
            x = owner.winfo_rootx() + (owner.winfo_width() - width) // 2
            y = owner.winfo_rooty() + \
                max(0, (owner.winfo_height() - height) // 3)
        except tk.TclError:
            x = y = -1
        if x < 0 or y < 0:
            x = (self.winfo_screenwidth() - width) // 2
            y = (self.winfo_screenheight() - height) // 3
        x = max(0, min(x, self.winfo_screenwidth() - width))
        y = max(0, min(y, self.winfo_screenheight() - height))
        self.geometry("{0}x{1}+{2}+{3}".format(width, height, x, y))

    def close(self):
        if self._closing:
            return          # повторное закрытие не растворяет окно дважды
        self._closing = True
        self.fader.fade_out(self.destroy)
