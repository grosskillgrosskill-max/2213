# -*- coding: utf-8 -*-
"""Скриншоты раунда 30: бровка без открытия по наведению; «В течении»
как срок (первое упоминание завтра, повтор каждый день); период
с прошедшим временем — тоже завтра; карточки сроков в списке
и в уведомлении; перенос срока в карточке задачи."""
import datetime
import os
import sys
import tempfile
import time

BASE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    ".."))
APP = os.path.join(BASE, "napominalka", "app")
sys.path.insert(0, APP)

from PIL import ImageGrab, Image, ImageDraw  # noqa: E402

import calendar_picker  # noqa: E402
import main as main_mod  # noqa: E402
import scheduler  # noqa: E402
import util  # noqa: E402

OUT = os.environ.get("SHOT_DIR", os.path.join(BASE, "download"))
os.makedirs(OUT, exist_ok=True)

data_dir = tempfile.mkdtemp(prefix="napominalka_r30_all_")
app = main_mod.App(data_dir=data_dir, with_lock=False)
app.settings["hide_delay_sec"] = 9999
util.set_display_zone(util.pc_zone_offset_min())


def settle(seconds=0.35):
    end = time.time() + seconds
    while time.time() < end:
        try:
            app.root.update()
        except Exception:
            return
        time.sleep(0.02)


def _grab_rect(x1, y1, x2, y2, name):
    img = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
    img = img.crop((max(0, x1), max(0, y1), x2, y2))
    img.save(os.path.join(OUT, name))
    print(name, img.size)
    return img


def grab(widget, name, pad=8):
    app.root.update()
    app.root.update_idletasks()
    return _grab_rect(widget.winfo_rootx() - pad, widget.winfo_rooty() - pad,
                      widget.winfo_rootx() + widget.winfo_width() + pad,
                      widget.winfo_rooty() + widget.winfo_height() + pad, name)


def grab_two(widget_a, widget_b, name, pad=10):
    app.root.update()
    app.root.update_idletasks()
    x1 = min(widget_a.winfo_rootx(), widget_b.winfo_rootx()) - pad
    y1 = min(widget_a.winfo_rooty(), widget_b.winfo_rooty()) - pad
    x2 = max(widget_a.winfo_rootx() + widget_a.winfo_width(),
             widget_b.winfo_rootx() + widget_b.winfo_width()) + pad
    y2 = max(widget_a.winfo_rooty() + widget_a.winfo_height(),
             widget_b.winfo_rooty() + widget_b.winfo_height()) + pad
    return _grab_rect(x1, y1, x2, y2, name)


# --- 1. Бровка: наведение подсвечивает, панель НЕ открывается ------
brow = app.brow
settle(0.3)
brow._on_enter()          # курсор «наведён» — только подсветка
settle(0.3)
print("после наведения панель открыта?", app.panel.visible)
grab(brow, "r30_01_brovka_navedenie_bez_paneli.png", pad=14)
brow._paint("normal")

# --- 2. Бровка: явный щелчок — панель открылась ----------------------
app.show_panel()
settle(0.5)
print("после щелчка панель открыта?", app.panel.visible)
grab_two(brow, app.panel, "r30_02_brovka_shhelchok_panel_otkryta.png")

panel = app.panel
panel.hide()
settle(0.2)
panel.show()
panel._switch_tab("active")
settle(0.25)

# --- 3. Строка «В течении: 6 дн.» в поле ввода -----------------------
panel.show()
panel._switch_tab("active")
panel.toggle_input(True)
settle(0.25)
panel.entry.set_value("Полить цветы на даче")
entry = panel._within_entry
entry.set_value("6")
entry.focus_set()
settle(0.1)
entry.event_generate("<Return>")
settle(0.25)
grab(panel, "r30_03_v_techenie_vvod_stroki.png")

# --- 4. Карточка задачи-срока в списке -------------------------------
panel.add_task()
settle(0.25)
# строка ввода сложена, панель ниже — карточка со сроком на виду
panel.toggle_input(False)
settle(0.3)
grab(panel, "r30_04_v_techenie_kartochka_v_spiske.png")

# --- 5. Период-задача в списке ----------------------------------------
ts, end = scheduler.period_range_remind_at(
    datetime.datetime(2027, 1, 4, 9, 30), datetime.date(2027, 1, 8))
app.add_task_at("Командировка в Нижний Новгород", "high", ts, None,
                period_end=end, span_kind="period")
panel.refresh()
settle(0.35)
grab(panel, "r30_05_period_kartochka_v_spiske.png")

# --- 6. Уведомление с задачей-сроком: напоминание уже
#        переставлено на завтра, карточка подписана сроком ------------
now = time.time()
app.add_task_at("Купить подарок коллеге", "medium", now - 5, None,
                period_end=now + 5 * 86400, span_kind="within")
app.notifier.check()
settle(0.4)
toast = app.notifier.toast
print("toast:", None if toast is None else list(toast.cards))
if toast is not None:
    grab(toast, "r30_06_uvedomlenie_srok_povtor.png")
    task = app.store.active()[1]
    print("следующее упоминание через %.2f ч"
          % ((task.remind_at - time.time()) / 3600.0))

# --- 7. Календарь «Периода» у курсора: сегодня с прошедшим
#        временем — первое напоминание завтра --------------------------
holder_x, holder_y = 980, 420
import tkinter as tk  # noqa: E402
holder = tk.Toplevel(app.root)
holder.overrideredirect(True)
holder.geometry("22x22+{0}+{1}".format(holder_x, holder_y))
holder.update()
btn = tk.Canvas(holder, width=22, height=22, bg="#00ff00")
btn.pack()
holder.update()
btn.event_generate("<Motion>", warp=True, x=11, y=11)
settle(0.2)
picked = []
picker = calendar_picker.DatePicker(app, btn,
                                   lambda s, e: picked.append((s, e)))
settle(0.3)
wall = calendar_picker.wall_now()
picker._pick_day(wall.date())
picker._pick_day(wall.date() + datetime.timedelta(days=7))
# время — три часа назад: «сегодня» уже прошло
picker._hour = max(0, wall.hour - 3)
picker._minute = 0
picker._update_summary()
settle(0.2)
grab_two(btn, picker, "r30_07_kalendar_segodnya_proshedshee_vremya.png")
picker._apply()
settle(0.2)
print("picked start через %.2f ч (должно быть ~20-24)"
      % ((picked[0][0] - time.time()) / 3600.0 if picked else -1))
holder.destroy()

# --- 8. Перенос в карточке задачи: «В течении» и «Период» -------------
task = app.store.active()[0]
panel.show()
panel._switch_tab("active")
panel.postponing.add(task.id)
panel.refresh()
settle(0.35)
grab(panel, "r30_08_perenos_srok_v_kartochke.png")

app.quit_app()
try:
    app.root.destroy()
except tk.TclError:
    pass
print("ГОТОВО: кадры раунда 30 в", OUT)
