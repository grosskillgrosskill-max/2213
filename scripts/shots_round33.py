# -*- coding: utf-8 -*-
"""Скриншоты раунда 33: «Периодичность» и блок «Доп. параметры».

Сценарии:
  — поле ввода со свёрнутым блоком «Доп. параметры»;
  — раскрытый блок: «В течении», «Период», «Периодичность»;
  — календарь периодичности: красное «Выберите первый день»;
  — день выбран: «Выбрано: …», кнопка «Выбрать»;
  — строка выбора: «Неделя» в синем овале, метка расписания, крестик;
  — «Месяц» на 31-е: окно про февраль с кнопкой «Подтверждаю»;
  — уведомление о периодичности: без меток переноса, кружки-подсказки;
  — карточка списка: строка расписания, янтарного переноса нет;
  — один параметр: периодичность снимает «Период» и «В течении»;
  — красный кружок: задача положительно завершена.
"""
import datetime
import os
import sys
import tempfile
import time

BASE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    ".."))
APP = os.path.join(BASE, "napominalka", "app")
sys.path.insert(0, APP)

from PIL import ImageGrab  # noqa: E402

import calendar_picker  # noqa: E402
import main as main_mod  # noqa: E402
import scheduler  # noqa: E402
import widgets as widgets_mod  # noqa: E402

OUT = os.environ.get("SHOT_DIR", "/tmp/render")
os.makedirs(OUT, exist_ok=True)

data_dir = tempfile.mkdtemp(prefix="napominalka_r33_shot_")
app = main_mod.App(data_dir=data_dir, with_lock=False)
app.settings["hide_delay_sec"] = 9999


def settle(seconds=0.35):
    end = time.time() + seconds
    while time.time() < end:
        try:
            app.root.update()
        except Exception:
            return
        time.sleep(0.02)


def _crop_shot(x1, y1, x2, y2, name):
    img = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
    img = img.crop((max(0, x1), max(0, y1), x2, y2))
    img.save(os.path.join(OUT, name))
    print(name, img.size)


def grab(widget, name, pad=8):
    app.root.update()
    app.root.update_idletasks()
    _crop_shot(widget.winfo_rootx() - pad, widget.winfo_rooty() - pad,
               widget.winfo_rootx() + widget.winfo_width() + pad,
               widget.winfo_rooty() + widget.winfo_height() + pad, name)


def grab_union(name, pad, *widgets):
    app.root.update()
    app.root.update_idletasks()
    x1 = min(w.winfo_rootx() for w in widgets) - pad
    y1 = min(w.winfo_rooty() for w in widgets) - pad
    x2 = max(w.winfo_rootx() + w.winfo_width() for w in widgets) + pad
    y2 = max(w.winfo_rooty() + w.winfo_height() for w in widgets) + pad
    _crop_shot(x1, y1, x2, y2, name)


def descendants(w):
    out = []
    for child in w.winfo_children():
        out.append(child)
        out.extend(descendants(child))
    return out


panel = app.panel
panel.show()
settle()
panel.toggle_input(True)
settle()

# --- 1. «Доп. параметры» свёрнуты: под «Напомнить:» одна кнопка
grab(panel.input_frame, "r33_01_dop_parametry_svernutye.png")

# --- 2. блок раскрыт: «В течении», «Период», «Периодичность»
panel._toggle_extras()
settle()
grab(panel.input_frame, "r33_02_dop_parametry_raskryty.png")

# --- 3. календарь периодичности: красное «Выберите первый день»
panel._recur_chip_pressed("recur_week")
settle(0.3)
picker = app.pickers[0]
grab(picker, "r33_03_periodichnost_kalendar_pervyj_den.png")

# --- 4. день выбран: «Выбрано: …», время 14:30, кнопка «Выбрать»
#        дата — из показанного месяца, как щёлкнул бы человек
today = datetime.date.today()
picker._pick_day(today)
picker._hour = 14
picker._minute = 30
picker._sync_time_fields()
picker._update_summary()
settle()
grab(picker, "r33_04_periodichnost_vybran_den.png")

# --- 5. строка выбора: «Неделя» в синем овале + метка расписания
#        ниже строкой — с крестиком снятия
picker._apply()
settle(0.25)
grab_union("r33_05_periodichnost_stroka_vybora.png", 6,
           panel._recur_row, panel._recur_state)
grab(panel.input_frame, "r33_05b_periodichnost_v_strake_parametrov.png")

# --- 6. один параметр: периодичность выбралась, «В течении» и
#        «Период» при этом снимаются автоматически
app.input_period = scheduler.within_days_span(6)   # как будто выбрали период
panel._sync_period_state()
settle()
panel._recur_chip_pressed("recur_week")            # новый выбор — всё прежнее снято
settle(0.3)
picker2 = app.pickers[0]
picker2._pick_day(datetime.date.today())
picker2._hour = 10
picker2._minute = 15
picker2._sync_time_fields()
picker2._update_summary()
picker2._apply()
settle(0.25)
assert app.input_period is None and app.input_recur is not None
grab(panel.input_frame, "r33_06_odin_parametr_pobezhdaet.png")

# --- 7. «Месяц» на 31-е: окно про февраль с кнопкой «Подтверждаю»
panel._recur_chip_pressed("recur_month")
settle(0.3)
picker3 = app.pickers[0]
target = datetime.date(datetime.date.today().year + 1, 1, 31)
picker3._view_year, picker3._view_month = target.year, target.month
picker3._show_month()
settle()
picker3._pick_day(target)
settle()
picker3._apply()
settle(0.3)
ask = getattr(panel, "_recur_ask", None)
assert ask is not None and ask.winfo_exists()
settle()
grab_union("r33_07_preduprezhdenie_fevral.png", 10, ask, panel)

# «Подтверждаю» — график месяца принят; снимаем его крестиком
# и заводим чистый НЕДЕЛЬНЫЙ график для карточек
buttons = [w for w in descendants(ask)
           if isinstance(w, widgets_mod.VistaButton)]
buttons[0].command()
settle(0.25)
panel._clear_recur()
settle(0.2)
panel._recur_chip_pressed("recur_week")
settle(0.3)
picker4 = app.pickers[0]
picker4._pick_day(datetime.date.today())
picker4._hour = 10
picker4._minute = 15
picker4._sync_time_fields()
picker4._update_summary()
picker4._apply()
settle(0.25)

# --- 8. карточка списка с расписанием (янтарного переноса нет)
panel._switch_tab("active")
panel.entry.set_value("Сводка по проекту — каждую неделю")
panel.add_task()
settle()
recur_task = app.store.active()[0]
grab(panel.inner, "r33_08_kartochka_spiska_periodichnost.png")

# --- 9. уведомление о периодичности: без меток переноса
app.notifier.toast = None
recur_task.notified = False
recur_task.remind_at = time.time() - 3
app.notifier.check()
settle(0.45)
toast = app.notifier.toast
assert toast is not None
grab(toast, "r33_09_uvedomlenie_bez_perenosa.png")

# зелёный кружок в уведомлении — карточка ушла, задача живёт
card = toast.cards[recur_task.id]
green = [w for w in descendants(card)
         if isinstance(w, widgets_mod.OrbButton) and w.kind == "green"][0]
green.command()
settle(0.4)
assert recur_task.status == "active"
grab(toast if toast.winfo_exists() else panel,
     "r33_10_posle_zelenogo_okno_zhivo.png")

# --- 10. красный кружок — задача положительно завершена
app.notifier.toast = None
recur_task.notified = False
recur_task.remind_at = time.time() - 3
app.notifier.check()
settle(0.45)
toast = app.notifier.toast
card = toast.cards[recur_task.id]
red = [w for w in descendants(card)
       if isinstance(w, widgets_mod.OrbButton) and w.kind == "red"][0]
red.command()
settle(0.4)
assert recur_task.status == "done"
panel._switch_tab("completed")
settle()
grab(panel.inner, "r33_11_zavershennye_polozhitelno.png")

app.quit_app()
print("done")
