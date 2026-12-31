# -*- coding: utf-8 -*-
"""Скриншоты раунда 34: чистая карточка периодичности + полный обход
всех отрисовок для контроля границ.

Сценарии:
  — «Доп. параметры» свёрнуты и раскрыты;
  — календарь периодичности: первый день, день выбран, строка выбора;
  — предупреждение про февраль;
  — карточка списка с расписанием;
  — УВЕДОМЛЕНИЕ о периодичности БЕЗ подсказки про кружки (правка
    раунда: статичной строки нет, подсказки — только при наведении);
  — подсказка при наведении на кружок (как теперь узнают про кнопки);
  — зелёный кружок: окно живо, задача активна; красный — завершена;
  — «Период» — пикер двух дат;
  — вкладка «Календарь» со строкой RSVP;
  — обычное уведомление с метками переноса и просрочка;
  — карточка новой встречи;
  — настройки, вопрос выхода, бровка.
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

import main as main_mod  # noqa: E402
import util  # noqa: E402
import widgets as widgets_mod  # noqa: E402

OUT = os.environ.get("SHOT_DIR", os.path.join(BASE, "download"))
os.makedirs(OUT, exist_ok=True)

data_dir = tempfile.mkdtemp(prefix="napominalka_r34_shot_")
app = main_mod.App(data_dir=data_dir, with_lock=False)
app.settings["hide_delay_sec"] = 9999
app.settings["rsvp_enabled"] = True
app.settings["show_overdue"] = True
util.set_display_zone(util.pc_zone_offset_min())

now = time.time()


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


def grab(widget, name, pad=8):
    app.root.update()
    app.root.update_idletasks()
    _grab_rect(widget.winfo_rootx() - pad, widget.winfo_rooty() - pad,
               widget.winfo_rootx() + widget.winfo_width() + pad,
               widget.winfo_rooty() + widget.winfo_height() + pad, name)


def grab_union(name, pad, *widgets):
    app.root.update()
    app.root.update_idletasks()
    x1 = min(w.winfo_rootx() for w in widgets) - pad
    y1 = min(w.winfo_rooty() for w in widgets) - pad
    x2 = max(w.winfo_rootx() + w.winfo_width() for w in widgets) + pad
    y2 = max(w.winfo_rooty() + w.winfo_height() for w in widgets) + pad
    _grab_rect(x1, y1, x2, y2, name)


def descendants(w):
    out = []
    for child in w.winfo_children():
        out.append(child)
        out.extend(descendants(child))
    return out


panel = app.panel

# --- 1. поле ввода: «Доп. параметры» свёрнуты --------------------------
panel.show()
settle()
panel.toggle_input(True)
settle()
grab(panel.input_frame, "r34_01_dop_parametry_svernutye.png")

# --- 2. блок раскрыт ----------------------------------------------------
panel._toggle_extras()
settle()
grab(panel.input_frame, "r34_02_dop_parametry_raskryty.png")

# --- 3. календарь периодичности: красный первый день -------------------
panel._recur_chip_pressed("recur_week")
settle(0.3)
picker = app.pickers[0]
grab(picker, "r34_03_periodichnost_pervyj_den.png")

# --- 4. день выбран: время 14:30, кнопка «Выбрать» ---------------------
picker._pick_day(datetime.date.today())
picker._hour = 14
picker._minute = 30
picker._sync_time_fields()
picker._update_summary()
settle()
grab(picker, "r34_04_periodichnost_vybran_den.png")

# --- 5. строка выбора: «Неделя» в синем овале + расписание + крестик ---
picker._apply()
settle(0.25)
grab_union("r34_05_periodichnost_stroka_vybora.png", 6,
           panel._recur_row, panel._recur_state)

# --- 6. предупреждение про февраль (31-е число) -------------------------
panel._recur_chip_pressed("recur_month")
settle(0.3)
picker2 = app.pickers[0]
target = datetime.date(datetime.date.today().year + 1, 1, 31)
picker2._view_year, picker2._view_month = target.year, target.month
picker2._show_month()
settle()
picker2._pick_day(target)
picker2._apply()
settle(0.3)
ask = getattr(panel, "_recur_ask", None)
assert ask is not None and ask.winfo_exists()
settle()
grab_union("r34_06_preduprezhdenie_fevral.png", 10, ask, panel)

# снимаем «Месяц» крестиком и заводим недельный график для карточек
buttons = [w for w in descendants(ask)
           if isinstance(w, widgets_mod.VistaButton)]
buttons[0].command()                       # «Подтверждаю»
settle(0.25)
panel._clear_recur()
settle(0.2)

# --- 7. карточка списка с расписанием -----------------------------------
app.input_recur = ("week", now + 7 * 86400)
panel._switch_tab("active")
panel.entry.set_value("Сводка по проекту — каждую неделю")
panel.add_task()
settle()
recur_task = [t for t in app.store.active() if t.recur_kind][0]
grab(panel.inner, "r34_07_kartochka_spiska_periodichnost.png")

# --- 8. УВЕДОМЛЕНИЕ: карточка БЕЗ подсказки про кружки (правка) --------
panel.hide()
settle()
app.notifier.toast = None
recur_task.notified = False
recur_task.remind_at = now - 3
app.notifier.check()
settle(0.45)
toast = app.notifier.toast
assert toast is not None
grab(toast, "r34_08_uvedomlenie_chistaya_kartochka.png")

# --- 9. как теперь узнают про кружки: подсказка при наведении ----------
card = toast.cards[recur_task.id]
green = [w for w in descendants(card)
         if isinstance(w, widgets_mod.OrbButton) and w.kind == "green"][0]
widgets_mod.Tooltip._show(green)
settle(0.2)
tip = green._nap_tip_win
assert tip is not None and tip.winfo_exists()
grab_union("r34_09_podskazka_pri_navedenii.png", 8, toast, tip)
widgets_mod.Tooltip._hide(green)

# --- 10. зелёный кружок: карточка ушла, задача живёт --------------------
green.command()
settle(0.4)
assert recur_task.status == "active"
assert not toast.winfo_exists()
panel.show()
settle(0.4)
panel._switch_tab("active")
settle(0.3)
grab(panel, "r34_10_posle_zelenogo_panel_zhiva.png")

# --- 11. красный кружок: задача завершена положительно ------------------
app.notifier.toast = None
recur_task.notified = False
recur_task.remind_at = now - 3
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
settle(0.4)
grab(panel.inner, "r34_11_zavershennye_polozhitelno.png")

# --- 12. «Период»: пикер двух дат ---------------------------------------
panel.show()
settle()
panel.toggle_input(True)
settle()
panel._toggle_extras()
settle()
panel._open_period_picker()
settle(0.3)
p3 = app.pickers[0]
p3._pick_day(datetime.date.today())
settle()
p3._pick_day(datetime.date.today() + datetime.timedelta(days=6))
p3._update_summary()
settle()
grab(p3, "r34_12_period_dve_daty.png")
p3.close()
settle()

# --- 13. вкладка «Календарь» со строкой RSVP ----------------------------
def meeting(uid, title, start, room=""):
    return {"uid": uid, "title": title, "start": start,
            "end": start + 1800, "all_day": False, "location": "",
            "room": room, "source": "vk", "lead_min": None,
            "notified": False, "start_notified": False, "rsvp": None}


app.update_calendar_events(
    [meeting("plan-uid", "Планинг недели", now + 40 * 60,
             room="https://dion.vc/event/planning-room"),
     meeting("demo-uid", "Демо для заказчика", now + 2 * 3600,
             room="https://dion.vc/event/demo-room-42")], "vk")
app._split_events_from_tasks()
panel._switch_tab("calendar")
panel.refresh()
settle(0.4)
grab(panel, "r34_13_kalendar_stroka_rsvp.png")

# --- 14. обычное уведомление: метки переноса и комментарий --------------
panel.hide()
settle()
regular = app.add_task_at("Созвон по проекту «Морской»", "medium", now - 5)
app.notifier.toast = None
regular.notified = False
app.notifier.check()
settle(0.45)
toast = app.notifier.toast
assert toast is not None
grab(toast, "r34_14_uvedomlenie_metki_perenosa.png")

# --- 15. просроченное напоминание ---------------------------------------
overdue = app.add_task_at("Просроченный отчёт", "high", now - 3600)
app.notifier.toast = None
regular.status = "done"
overdue.notified = False
app.notifier.check()
settle(0.45)
toast = app.notifier.toast
assert toast is not None
grab(toast, "r34_15_uvedomlenie_prosrochka.png")

# --- 16. карточка новой встречи (RSVP) -----------------------------------
app.notifier.toast = None
overdue.status = "done"
app.save()
app.update_calendar_events(
    [meeting("plan-uid", "Планинг недели", now + 40 * 60,
             room="https://dion.vc/event/planning-room"),
     meeting("new-uid", "Встреча один на один", now + 30 * 60,
             room="")], "vk")
settle(0.4)
app.notifier.check()
settle(0.5)
toast = app.notifier.toast
if toast is not None and toast.winfo_exists():
    grab(toast, "r34_16_kartochka_novoy_vstrechi.png")
app.notifier.toast = None

# --- 17. настройки -------------------------------------------------------
panel.show()
settle()
app.open_settings()
settle(0.4)
grab(app.settings_window, "r34_17_nastrojki.png")

# --- 18. вопрос выхода ---------------------------------------------------
panel._exit_app()
settle(0.3)
exit_ask = getattr(panel, "_exit_ask", None)
assert exit_ask is not None and exit_ask.winfo_exists()
grab_union("r34_18_vopros_vyhoda.png", 10, exit_ask, panel)
panel._exit_no()
settle()

# --- 19. бровка у края экрана --------------------------------------------
panel.hide()
settle()
brow = getattr(app, "brow", None)
assert brow is not None
settle(0.5)
img = ImageGrab.grab(xdisplay=os.environ.get("DISPLAY"))
img.save(os.path.join(OUT, "r34_19_brovka_ekran.png"))
print("r34_19_brovka_ekran.png", img.size)

app.quit_app()
print("done")
