# -*- coding: utf-8 -*-
"""Контроль границ отрисовок, раунд 34: «текст не выходит за видимые
границы» — проверка МАШИННАЯ, по всем окнам и всем состояниям.

Для каждого состояния интерфейса проходим КАЖДЫЙ виджет каждого окна
и проверяем два правила:
  1) виджет целиком лежит внутри своего окна (запас 1 пиксель);
  2) у однострочного текста фактическая ширина не шире виджета
     (надписи без wraplength не обрезаются краем).

Окна со списками (панель задач) проверяем в «покое» прокрутки: сверху.
"""
import datetime
import os
import sys
import tempfile
import time
import tkinter as tk
import tkinter.font as tkfont

BASE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    ".."))
APP = os.path.join(BASE, "napominalka", "app")
sys.path.insert(0, APP)
os.environ.setdefault("DISPLAY", ":99")

import main as main_mod  # noqa: E402
import util  # noqa: E402

VIOLATIONS = []
AUDITED = {}


def font_of(widget):
    try:
        return tkfont.Font(font=widget.cget("font"))
    except Exception:
        return None


def walk(widget, out):
    for child in widget.winfo_children():
        out.append(child)
        walk(child, out)


def visible_chain(widget):
    """True, если сам виджет и все предки отображены."""
    cur = widget
    while cur is not None:
        try:
            if not cur.winfo_ismapped():
                return False
        except Exception:
            return False
        cur = cur.master
    return True


def audit(app, state, extra_windows=(), skip_scrollables=True):
    """Проверить все живые окна в текущем состоянии."""
    windows = [w for w in [app.root, app.panel, getattr(app.notifier, "toast", None)]
               if w is not None]
    windows += list(getattr(app, "pickers", []) or [])
    windows += [getattr(app.panel, "_recur_ask", None),
                getattr(app.panel, "_exit_ask", None),
                getattr(app, "settings_window", None),
                getattr(app.panel, "_postpone_menu", None)]
    windows += list(extra_windows)
    seen = set()
    checked = 0
    widgets_seen = 0
    for win in windows:
        if win is None or win is app.root and not win.winfo_ismapped():
            continue
        try:
            if not win.winfo_exists() or not win.winfo_ismapped():
                continue
        except Exception:
            continue
        if id(win) in seen:
            continue
        seen.add(id(win))
        checked += 1
        try:
            wx, wy = win.winfo_rootx(), win.winfo_rooty()
            ww, wh = win.winfo_width(), win.winfo_height()
        except Exception:
            continue
        # окно целиком на экране (виртуальный экран Xvfb)
        try:
            sw = win.winfo_vrootwidth()
            sh = win.winfo_vrootheight()
            if wx < -1 or wy < -1 or wx + ww > sw + 1 or wy + wh > sh + 1:
                # бровка у края экрана — исключение по конструкции
                name = type(win).__name__
                if name != "Brow":
                    VIOLATIONS.append(
                        "[%s] окно %s #%d вылезает за экран: %d,%d %dx%d "
                        "(экран %dx%d)" % (state, name, id(win) % 10000,
                                           wx, wy, ww, wh, sw, sh))
        except Exception:
            pass
        all_w = []
        walk(win, all_w)
        widgets_seen += len(all_w)
        for w in all_w:
            if not visible_chain(w):
                continue
            try:
                x, y = w.winfo_rootx(), w.winfo_rooty()
                wd, ht = w.winfo_width(), w.winfo_height()
            except Exception:
                continue
            if wd <= 0 or ht <= 0:
                continue
            # содержимое скроллируемого списка ниже сгиба — не дефект
            if skip_scrollables and y + ht > wy + wh + 1:
                master = w.master
                scrollable = False
                while master is not None and master is not win:
                    if isinstance(master, tk.Canvas):
                        scrollable = True
                        break
                    master = master.master
                if scrollable:
                    continue
            if (x < wx - 1 or y < wy - 1
                    or x + wd > wx + ww + 1 or y + ht > wy + wh + 1):
                VIOLATIONS.append(
                    "[%s] виджет %s '%s' вылезает за окно %s: "
                    "виджет %d,%d %dx%d, окно %d,%d %dx%d"
                    % (state, type(w).__name__,
                       (w.cget("text")[:40] if "text" in w.configure()
                        else ""), type(win).__name__,
                       x, y, wd, ht, wx, wy, ww, wh))
                continue
            # однострочный текст не шире своего виджета
            if isinstance(w, tk.Label):
                text = w.cget("text")
                if text and not int(w.cget("wraplength") or 0):
                    f = font_of(w)
                    if f is not None and f.measure(text) > wd + 2:
                        VIOLATIONS.append(
                            "[%s] надпись обрезается: '%s…' текст %dpx, "
                            "виджет %dpx (окно %s)"
                            % (state, text[:36], f.measure(text), wd,
                               type(win).__name__))
            if isinstance(w, tk.Button):
                text = w.cget("text")
                if text:
                    f = font_of(w)
                    if f is not None and f.measure(text) > wd - 2:
                        VIOLATIONS.append(
                            "[%s] кнопка обрезается: '%s' текст %dpx, "
                            "кнопка %dpx" % (state, text, f.measure(text), wd))
    AUDITED[state] = (checked, widgets_seen)
    if checked == 0:
        VIOLATIONS.append("[%s] аудит не нашёл живых окон — проверка "
                           "пуста, состояние не открыто" % state)


def pump(app, seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        try:
            app.root.update()
        except Exception:
            return
        time.sleep(0.02)


data_dir = tempfile.mkdtemp(prefix="napominalka_bounds_")
app = main_mod.App(data_dir=data_dir, with_lock=False)
app.settings["hide_delay_sec"] = 9999
app.settings["rsvp_enabled"] = True
app.settings["show_overdue"] = True
util.set_display_zone(util.pc_zone_offset_min())

now = time.time()
LONG = ("Очень длинное название задачи, которое обязано аккуратно "
        "переноситься на несколько строк карточки, а не вылезать "
        "за её край ни на пиксель — проверяем перенос в списке")

# --- состояние 1: панель, ввод открыт, «Доп. параметры» свёрнуты ------
app.panel.show()
pump(app)
app.panel.toggle_input(True)
pump(app)
audit(app, "ввод-свёрнуто")

# --- состояние 2: «Доп. параметры» раскрыты ----------------------------
app.panel._toggle_extras()
pump(app)
audit(app, "доп-параметры-раскрыты")

# --- состояние 3: периодичность «Неделя» выбрана -----------------------
app.panel._recur_chip_pressed("recur_week")
pump(app, 0.3)
picker = app.pickers[0]
audit(app, "календарь-периодичности")
picker._pick_day(datetime.date.today())
picker._hour = 14
picker._minute = 30
picker._sync_time_fields()
picker._update_summary()
pump(app)
audit(app, "календарь-периодичности-день")
picker._apply()
pump(app, 0.25)
audit(app, "периодичность-выбрана")

# --- состояние 4: меню часов и минут в календаре -----------------------
app.panel._recur_chip_pressed("recur_week")
pump(app, 0.3)
picker2 = app.pickers[0]
picker2._open_time_menu("hour")
pump(app, 0.25)
menu_hour = getattr(picker2, "_time_menu", None)
audit(app, "меню-часов", extra_windows=[menu_hour] if menu_hour else [])
picker2._open_time_menu("minute")
pump(app, 0.25)
menu_min = getattr(picker2, "_time_menu", None)
audit(app, "меню-минут", extra_windows=[menu_min] if menu_min else [])
picker2._apply()
pump(app, 0.25)

# --- состояние 5: «Месяц» на 31-е — окно про февраль -------------------
app.panel._clear_recur()
pump(app)
app.panel._recur_chip_pressed("recur_month")
pump(app, 0.3)
picker3 = app.pickers[0]
target = datetime.date(datetime.date.today().year + 1, 1, 31)
picker3._view_year, picker3._view_month = target.year, target.month
picker3._show_month()
pump(app)
picker3._pick_day(target)
picker3._apply()
pump(app, 0.3)
ask = getattr(app.panel, "_recur_ask", None)
if ask is not None and ask.winfo_exists():
    audit(app, "предупреждение-февраль", extra_windows=[ask])

# --- состояние 6: «Период» — пикер двух дат -----------------------------
from calendar_picker import DatePicker  # noqa: E402

span_picker = DatePicker(app, None,
                         lambda *a, **k: None, single=False)
pump(app, 0.2)
audit(app, "календарь-периода")
span_picker._pick_day(datetime.date.today())
pump(app)
audit(app, "календарь-периода-первая-дата")
span_picker._pick_day(datetime.date.today() + datetime.timedelta(days=6))
span_picker._update_summary()
pump(app)
audit(app, "календарь-периода-две-даты")
try:
    span_picker._close()
except Exception:
    pass
pump(app)

# --- состояние 7: список задач со всеми видами карточек -----------------
app.panel._clear_recur()
pump(app)
app.panel._switch_tab("active")
pump(app)
app.panel.entry.set_value(LONG)
app.panel.add_task()
pump(app)
task_long = app.store.active()[0]
task_long.tags = ["работа", "оченьдлинныйтегдляпроверки", "проект",
                  "ещётег", "пятыйтег", "лишний"]
app.save()
app.panel.refresh()
pump(app, 0.4)
audit(app, "список-длинная-задача")

app.input_recur = ("week", now + 7 * 86400)
app.panel.entry.set_value("Сводка по проекту — каждую неделю")
app.panel.add_task()
pump(app)
recur_task = [t for t in app.store.active() if t.recur_kind][0]
app.panel.refresh()
pump(app)
audit(app, "список-периодичность")

# --- состояние 7b: строка расписания НЕ шире карточки (анти-фолд) -----
import tkinter.font as _tkfont  # noqa: E402


def check_line_fits(state, fragment):
    """Строка внутри карточки: текст не шире виджета — нет обрезания."""
    allw = []
    walk(app.panel.inner, allw)
    for w in allw:
        if isinstance(w, tk.Label) and fragment in w.cget("text"):
            f = _tkfont.Font(font=w.cget("font"))
            tw = f.measure(w.cget("text"))
            if int(w.cget("wraplength") or 0):
                # перенос включён: каждая СТРОКА текста не шире лимита
                for line in w.cget("text").split("\n"):
                    if f.measure(line) > int(w.cget("wraplength")) + 2 \
                            and " " not in line:
                        VIOLATIONS.append(
                            "[%s] слово '%s' (%dpx) длиннее переноса %dpx"
                            % (state, line[:30], f.measure(line),
                               int(w.cget("wraplength"))))
            elif tw > w.winfo_width() + 2:
                VIOLATIONS.append(
                    "[%s] строка '%s' текст %dpx шире виджета %dpx"
                    % (state, w.cget("text")[:40], tw, w.winfo_width()))
            return
    VIOLATIONS.append("[%s] строка '%s' не найдена в карточке"
                      % (state, fragment))


def check_no_fold(state):
    """Список без прокрутки обязан показывать контент ЦЕЛИКОМ:
    высота канвы >= высоты контента, иначе последняя строка режется."""
    canvas = None
    panel_widgets = []
    walk(app.panel, panel_widgets)
    for w in panel_widgets:
        if isinstance(w, tk.Canvas) and w.cget("yscrollcommand"):
            canvas = w
    if canvas is None:
        VIOLATIONS.append("[%s] канва списка не найдена" % state)
        return
    box = canvas.bbox("all")
    content_h = (box[3] - box[1]) if box else 0
    cap_list = max(240, app.panel.winfo_screenheight() - 260)
    if content_h <= cap_list and canvas.winfo_height() + 1 < content_h:
        VIOLATIONS.append(
            "[%s] канва %dpx ниже контента %dpx — низ списка срезан"
            % (state, canvas.winfo_height(), content_h))


check_line_fits("строка-недели-влезает", "Периодичность: каждую неделю")
check_no_fold("список-влезает-целиком")

# --- состояние 7c: месячная периодичность на 31-е — длинная строка -----
import model as model_mod  # noqa: E402
month_task = app.add_task_at("Оплата связи", "medium", None,
                             recur_kind="month",
                             recur_at=now + 31 * 86400)
app.panel.refresh()
pump(app, 0.4)
audit(app, "список-месячная-периодичность")
check_line_fits("строка-месяца-влезает", "Периодичность: каждый месяц")

# --- состояние 7d: длинный период «с … по …» ----------------------------
import datetime as _dt  # noqa: E402
period_task = app.add_task_at("Отчёт по договору", "medium",
                              now + 86400, period_end=now + 370 * 86400,
                              span_kind="period")
app.panel.refresh()
pump(app, 0.4)
audit(app, "список-длинный-период")
check_line_fits("строка-периода-влезает", "Период: с")
for t in (month_task, period_task):
    t.status = "done"
app.save()
app.panel.refresh()
pump(app)

# --- состояние 7e: подсказка календаря при видимой строке расписания ---
app.panel._switch_tab("calendar")
pump(app)
check_no_fold("календарь-подсказка-без-среза")
audit(app, "вкладка-календарь-подсказка")

# --- состояние 8: уведомление — обычная карточка + периодичность + RSVP -
app.panel.hide()
pump(app)
regular = app.add_task_at("Созвон по проекту «Морской»", "medium",
                          now - 5)
overdue = app.add_task_at("Просроченный отчёт", "high", now - 3600)
recur_task.notified = False
recur_task.remind_at = now - 3
app.notifier.check()
pump(app, 0.45)
toast = app.notifier.toast
assert toast is not None
audit(app, "уведомление-периодичность", extra_windows=[toast])
recur_task.status = "done"
app.save()
app.notifier.toast = None
regular.notified = False
regular.remind_at = now - 2
app.notifier.check()
pump(app, 0.45)
toast = app.notifier.toast
audit(app, "уведомление-обычная", extra_windows=[toast])
overdue.notified = False
overdue.remind_at = now - 3600
app.notifier.check()
pump(app, 0.45)
audit(app, "уведомление-просрочка", extra_windows=[toast])
app.notifier.toast = None

# --- состояние 9: RSVP-карточка новой встречи ---------------------------
def meeting(uid, title, start, room=""):
    return {"uid": uid, "title": title, "start": start,
            "end": start + 1800, "all_day": False, "location": "",
            "room": room, "source": "vk", "lead_min": None,
            "notified": False, "start_notified": False, "rsvp": None}


app.update_calendar_events(
    [meeting("plan-uid", "Планинг недели", now + 40 * 60,
             room="https://dion.vc/event/planning-room")], "vk")
app.notifier.check()
pump(app, 0.45)
toast = app.notifier.toast
audit(app, "уведомление-новая-встреча", extra_windows=[toast])
app.notifier.toast = None

# --- состояние 10: вкладка «Календарь» со строкой RSVP ------------------
app.panel.show()
pump(app)
app.panel._switch_tab("calendar")
app.panel.refresh()
pump(app, 0.4)
audit(app, "вкладка-календарь")

# --- состояние 11: настройки --------------------------------------------
app.open_settings()
pump(app, 0.4)
audit(app, "настройки")

# --- состояние 12: подсказка VK (окно помощи) ---------------------------
app.settings_window._vk_show_help()
pump(app, 0.3)
help_win = app.settings_window._vk_help
if help_win is not None and help_win.winfo_exists():
    audit(app, "окно-помощи-vk", extra_windows=[help_win])

# --- состояние 13: вопрос выхода ----------------------------------------
app.panel._exit_app()
pump(app, 0.3)
exit_ask = getattr(app.panel, "_exit_ask", None)
if exit_ask is not None and exit_ask.winfo_exists():
    audit(app, "вопрос-выхода", extra_windows=[exit_ask])
    app.panel._exit_no()
    pump(app)

# --- состояние 14: бровка у края экрана ----------------------------------
app.panel.hide()
pump(app)
brow = getattr(app, "brow", None)
if brow is not None:
    pump(app, 0.4)
    audit(app, "бровка", extra_windows=[brow])

print("=" * 64)
for st, (wc, wcnt) in AUDITED.items():
    print("состояние %-32s окон: %d, виджетов: %d" % (st, wc, wcnt))
if VIOLATIONS:
    print("НАРУШЕНИЙ ГРАНИЦ: %d" % len(VIOLATIONS))
    for v in VIOLATIONS:
        print("  *", v)
else:
    print("НАРУШЕНИЙ ГРАНИЦ НЕТ: все окна и тексты в границах")

app.quit_app()
print("done")
sys.exit(1 if VIOLATIONS else 0)
