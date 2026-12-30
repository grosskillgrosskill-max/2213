# -*- coding: utf-8 -*-
"""Скриншоты раунда 32: вкладки без само-скрытия; календарь «Периода»
— единое целое с приложением; новый период без переоткрытия; метка
периода — «изменить»; уведомление срока — чистое; перенос — компактный.

Сценарии:
  1-2.  Вкладка «Завершённые» (высокий список) → щелчок по вкладке
        «Активные»: окно возвращается в центр экрана, курсор остаётся
        снаружи — панель НЕ прячется (раньше исчезала, как будто
        щёлкнули мимо приложения).
  3.    Календарь «Периода» — без заголовка и рамки диспетчера окон,
        как сама Напоминалка: у курсора, перетащить нельзя.
  4-6.  Период всегда един: ошибка в дате — щелчок по другой дате
        тут же начинает НОВЫЙ период, две даты — и готово, без
        закрытия календаря.
  7-8.  Метка выбранного периода: щелчок — снова календарь (с прежним
        выбором), крестик рядом — снять.
  9.    Уведомление о задаче-сроке — как об обычной задаче: строки
        «Период»/«В течении» из уведомлений убраны.
  10.   Блок переноса — только быстрые метки и приоритет.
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
import util  # noqa: E402

OUT = os.environ.get("SHOT_DIR", os.path.join(BASE, "download"))
os.makedirs(OUT, exist_ok=True)

data_dir = tempfile.mkdtemp(prefix="napominalka_r32_shots_")
app = main_mod.App(data_dir=data_dir, with_lock=False)
app.settings["hide_delay_sec"] = 9999
app.settings["show_overdue"] = True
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


def grab_screen(name):
    app.root.update()
    img = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
    img.save(os.path.join(OUT, name))
    print(name, img.size)
    return img


def grab_rect_span(top_widget, bottom_widget, name, pad=10):
    """Прямоугольник от верхней до нижней рамки: панель и календарь
    одним кадром — видно, что календарь неотделим от приложения."""
    app.root.update()
    app.root.update_idletasks()
    x1 = min(top_widget.winfo_rootx(), bottom_widget.winfo_rootx()) - pad
    y1 = min(top_widget.winfo_rooty(), bottom_widget.winfo_rooty()) - pad
    x2 = max(top_widget.winfo_rootx() + top_widget.winfo_width(),
             bottom_widget.winfo_rootx() + bottom_widget.winfo_width()) + pad
    y2 = max(top_widget.winfo_rooty() + top_widget.winfo_height(),
             bottom_widget.winfo_rooty() + bottom_widget.winfo_height()) + pad
    return _grab_rect(x1, y1, x2, y2, name)


def warp(widget):
    """Поставить настоящий курсор на середину виджета."""
    widget.event_generate("<Motion>", warp=True,
                          x=widget.winfo_width() // 2,
                          y=widget.winfo_height() // 2)
    for _ in range(6):
        app.root.update()
        time.sleep(0.02)


def descendants(widget):
    out = []
    for child in widget.winfo_children():
        out.append(child)
        out.extend(descendants(child))
    return out


# --- 1-2. Вкладка «Активные» не прячет панель --------------------------
panel = app.panel
for index in range(12):
    task = app.add_task("Сделать отчёт {0} за декабрь".format(index + 1),
                        "medium", "2h")
    app.complete(task, True, "готово")
for index in range(3):
    app.add_task("Текущая задача {0}".format(index + 1), "high", "2h")

panel.show()
panel._switch_tab("completed")
settle(0.4)
active_chip = panel.tab_chips["active"]
warp(active_chip)
settle(0.1)
grab_screen("r32_01_vkladka_zavershennye_kursor_na_aktivnyh.png")

# щелчок по вкладке: окно уезжает в центр, курсор остался снаружи —
# панель больше не исчезает
panel._switch_tab("active")
settle(0.5)
grab_screen("r32_02_vkladka_aktivnye_panel_ostalas.png")

# --- 3. Календарь «Периода» — единое целое с приложением --------------
panel.toggle_input(True)
settle(0.3)
import widgets  # noqa: E402
cal_btn = [item for item in descendants(panel.chip_rows_frame)
           if isinstance(item, widgets.FlatButton)
           and item.icon == "calendar"][0]
warp(cal_btn)
settle(0.05)
panel._open_period_picker(cal_btn)
settle(0.45)
picker = app.pickers[0]
grab_rect_span(panel, picker, "r32_03_kalendar_u_kursora_bez_ramki.png")

# --- 4. Период из двух дат ----------------------------------------------
wall = calendar_picker.wall_now()
picker._month_fwd()                       # январь 2027
settle(0.15)
first = datetime.date(2027, 1, 4)
last = datetime.date(2027, 1, 8)
picker._pick_day(first)
picker._pick_day(last)
settle(0.15)
grab(picker, "r32_04_period_iz_dvuh_dat.png", pad=12)

# --- 5. Ошибка в дате — щелчок начинает новый период --------------------
# ошибся в конце: щёлкнул другое число — прежний период ушёл ЦЕЛИКОМ,
# новое число стало первым концом нового периода
other_end = datetime.date(2027, 1, 15)
picker._pick_day(other_end)
settle(0.15)
grab(picker, "r32_05_drugoe_chislo_nachalo_novogo.png", pad=12)

# --- 6. Вторая дата — новый период готов, без переоткрытия --------------
picker._pick_day(datetime.date(2027, 1, 19))
settle(0.15)
grab(picker, "r32_06_novy_period_gotov_srazu.png", pad=12)

# --- 7. «Выбрать»: метка периода и крестик снятия -----------------------
picker._apply()
settle(0.4)
panel.update_idletasks()
settle(0.2)
grab(panel.input_frame, "r32_07_metka_perioda_i_krestik.png", pad=10)

# --- 8. Щелчок по метке — календарь снова, с прежним выбором ------------
period_chips = [item for item in descendants(panel.input_frame)
                if isinstance(item, widgets.TextChip)
                and item.key == "period"]
warp(period_chips[0])
settle(0.05)
period_chips[0].event_generate("<Button-1>")
settle(0.45)
picker2 = app.pickers[0]
grab_rect_span(panel, picker2, "r32_08_metka_otkryvaet_kalendar.png")
picker2.close()
settle(0.2)

# --- 9. Уведомление о задаче-сроке — как об обычной ----------------------
now = time.time()
app.add_task_at("Ежедневная зарядка", "medium", now - 10, None,
                period_end=now + 3 * 86400, span_kind="within")
app.notifier.check()
settle(0.5)
toast = app.notifier.toast
grab(toast, "r32_09_uvedomlenie_sroka_chistoe.png", pad=10)

# --- 10. Блок переноса — только метки и приоритет ------------------------
panel.postponing.add(app.store.active()[0].id)
panel.refresh()
settle(0.4)
panel.update_idletasks()
settle(0.2)
grab(panel, "r32_10_perenos_bez_perioda_i_techenia.png", pad=10)

app.quit_app()
try:
    app.root.destroy()
except Exception:
    pass
print("done")
