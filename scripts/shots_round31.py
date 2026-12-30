# -*- coding: utf-8 -*-
"""Скриншоты раунда 31: «Не иду» — тихое исчезновение встречи.

Сценарии:
  1. Вкладка «Календарь»: строка «Пойдёте?» с кнопками «Иду» /
     «Не иду» / «Может быть» у каждой будущей встречи.
  2. Ответ «Не иду» нажат: статус «вы не идёте», ответ отправлен
     в календарь (организатор видит отказ).
  3. Синхронизация: сервер убрал отклонённую встречу из календаря
     участника — уведомления «встреча удалена» НЕТ (весь экран,
     вместе с панелью), встреча просто ушла из списка.
  4. Карточка «Новая встреча»: RSVP-кнопки и «Понятно» без ответа.
  5. Контроль: организатор удалил чужую встречу — карточка
     «встреча удалена из календаря» появляется, как и раньше.
  6. Итог вкладки после контрольного удаления.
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

import ical  # noqa: E402
import main as main_mod  # noqa: E402
import util  # noqa: E402

OUT = os.environ.get("SHOT_DIR", os.path.join(BASE, "download"))
os.makedirs(OUT, exist_ok=True)

data_dir = tempfile.mkdtemp(prefix="napominalka_r31_shots_")
app = main_mod.App(data_dir=data_dir, with_lock=False)
app.settings["hide_delay_sec"] = 9999
app.settings["rsvp_enabled"] = True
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


def meeting(uid, title, start, room="", rsvp=None):
    return {"uid": uid, "title": title, "start": start, "end": start + 1800,
            "all_day": False, "location": "", "room": room, "source": "vk",
            "lead_min": None, "notified": False, "start_notified": False,
            "rsvp": rsvp}


def fresh(uid, title, start, room=""):
    return {"uid": uid, "title": title, "start": start, "end": start + 1800,
            "all_day": False, "location": "", "room": room}


panel = app.panel
now = time.time()

# --- 1. Календарь: строки «Пойдёте?» у обеих встреч -------------------
planning = meeting("plan-uid", "Планинг недели", now + 40 * 60,
                    room="https://dion.vc/event/planning-room")
demo = meeting("demo-uid", "Демо для заказчика", now + 2 * 3600,
               room="https://dion.vc/event/demo-room-42")
app.calendar_events = [planning, demo]
panel.show()
panel._switch_tab("calendar")
panel.refresh()
settle(0.4)
grab(panel, "r31_01_rsvp_poidete_stroka.png")

# --- 2. «Не иду»: статус и отправка ответа ----------------------------
app.set_event_rsvp(demo, "declined")
demo["rsvp_send"] = "sent"      # ответ ушёл организатору — как на связи
panel.refresh()
settle(0.4)
grab(panel, "r31_02_ne_idu_otvet_otpravlen.png")
print("rsvp демонстрации:", ical.event_rsvp(demo))

# --- 3. Синхронизация: отклонённая встреча исчезает ТИХО ---------------
app.update_calendar_events(
    [fresh("plan-uid", "Планинг недели", now + 40 * 60,
           room="https://dion.vc/event/planning-room")], "vk")
app.notifier.check()
settle(0.5)
uids = [event.get("uid") for event in app.calendar_events]
print("после синхронизации в кэше:", uids)
print("призраков «встреча удалена»:", app.calendar_changes)
print("окно уведомлений:", app.notifier.toast)
panel.refresh()
settle(0.4)
grab_screen("r31_03_tishina_ves_ekran.png")
grab(panel, "r31_04_kalendar_bez_demo.png")

# --- 4. Карточка «Новая встреча»: RSVP + «Понятно» ----------------------
sozvon = meeting("rel-uid", "Созвон по релизу", now + 3 * 3600,
                 room="https://dion.vc/event/release-room")
sozvon["new_flag"] = {"at": time.time()}
app.calendar_events.append(sozvon)
app.notifier.check()
settle(0.5)
toast = app.notifier.toast
print("карточки новой встречи:",
      None if toast is None else list(toast.cards))
if toast is not None:
    grab(toast, "r31_05_novaya_vstrecha_rsvp_ponyatno.png")
    records = app.pending_new_events()
    if records:
        toast._ack_new(records[0])     # «Понятно» — без ответа об участии
settle(0.5)

# --- 5. Контроль: чужое удаление по-прежнему с карточкой ---------------
app.update_calendar_events(
    [fresh("rel-uid", "Созвон по релизу", now + 3 * 3600,
           room="https://dion.vc/event/release-room")], "vk")
print("призраков после чужого удаления:", len(app.calendar_changes))
if app.calendar_changes:
    print("удалена:", app.calendar_changes[0].get("title"))
app.notifier.check()
settle(0.5)
toast = app.notifier.toast
if toast is not None:
    grab(toast, "r31_06_chuzhoe_udalenie_kartochka.png")
settle(0.3)

# --- 6. Итог вкладки ----------------------------------------------------
panel.show()
panel._switch_tab("calendar")
panel.refresh()
settle(0.4)
grab(panel, "r31_07_itog_kalendar.png")

app.quit_app()
try:
    app.root.destroy()
except Exception:
    pass
print("ГОТОВО: кадры раунда 31 в", OUT)
