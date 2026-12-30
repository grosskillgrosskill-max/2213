# -*- coding: utf-8 -*-
"""Раунд 17: комната встречи из «Видеосвязи» и трей под уведомлением.

Две беды с фото пользователя:
 — встреча «тест2» в календаре VK WorkSpace имеет ссылку на комнату
   (https://dion.vc/event/marakushin), а уведомление «Скоро встречи»
   комнаты не показывало: ссылка жила в поле «Видеосвязь», а ищущий
   код смотрел только в «Месте» (LOCATION). Теперь парсер собирает
   ссылку на комнату из любого поля приглашения и приносит её
   в поле room — карточка и уведомление показывают «Комната: …»
   даже при пустом «Месте»;
 — уведомление должно держаться НАД панелью задач и никогда не
   налезать на трей с часами, каким бы большим ни стало окно:
   положение считается от рабочей области экрана (без панели задач),
   а не от физического края.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))

import ical    # noqa: E402
import notify  # noqa: E402


def _vevent(summary="тест2", start="20260102T090000",
            end="20260102T093000", uid="meet-video-1@vk",
            extra=()):
    """Сборка VEVENT: extra — строки дополнительных свойств."""
    lines = ["BEGIN:VCALENDAR", "BEGIN:VEVENT",
             "UID:{0}".format(uid),
             "SUMMARY:{0}".format(summary),
             "DTSTART:{0}".format(start),
             "DTEND:{0}".format(end)]
    lines.extend(extra)
    lines.extend(["END:VEVENT", "END:VCALENDAR"])
    return "\n".join(lines)


def _parse_one(text, now):
    import datetime as _dt
    events = ical.parse_events(text, now=now)
    assert len(events) == 1, "ожидалась ровно одна встреча"
    return events[0]


class TestRoomFromAnyField(unittest.TestCase):
    """Комната Dion ищется во всём приглашении, не только в «Месте»."""

    def setUp(self):
        import datetime as _dt
        self.now = _dt.datetime(2026, 1, 1).timestamp()

    def test_room_from_video_link_field(self):
        # случай с фото: ссылка — в поле «Видеосвязь» (URL),
        # «Место» пусто; календарь VK WorkSpace делает именно так
        text = _vevent(extra=["URL:https://dion.vc/event/marakushin"])
        event = _parse_one(text, self.now)
        self.assertEqual(event["location"], "")
        self.assertEqual(event["room"], "https://dion.vc/event/marakushin")

    def test_room_from_description(self):
        # ссылку бывает оставляют в описании — найдётся и там
        text = _vevent(extra=[
            "DESCRIPTION:Созвон в Dion: https://dion.vc/event/ops42 — быть всем"])
        event = _parse_one(text, self.now)
        self.assertEqual(event["room"], "https://dion.vc/event/ops42")

    def test_room_from_unfamiliar_property(self):
        # сервер может положить ссылку в незнакомое свойство (ATTACH,
        # X-…): собираем комнаты отовсюду, где нашлась ссылка
        text = _vevent(extra=[
            "X-CONFERENCE:https://dion.vc/event/room77"])
        event = _parse_one(text, self.now)
        self.assertEqual(event["room"], "https://dion.vc/event/room77")

    def test_place_text_and_video_link_together(self):
        # «Место» — переговорная, «Видеосвязь» — комната: встреча
        # сохраняет обе, комната берётся из «Видеосвязи»
        text = _vevent(extra=[
            "LOCATION:Переговорная 3-12",
            "URL:https://dion.vc/event/marakushin"])
        event = _parse_one(text, self.now)
        self.assertEqual(event["location"], "Переговорная 3-12")
        self.assertEqual(event["room"], "https://dion.vc/event/marakushin")

    def test_location_room_wins_over_url(self):
        # порядок устойчив: «Место» важнее «Видеосвязи»
        text = _vevent(extra=[
            "LOCATION:https://dion.vc/event/first",
            "URL:https://dion.vc/event/second"])
        event = _parse_one(text, self.now)
        self.assertEqual(event["room"], "https://dion.vc/event/first")

    def test_no_room_anywhere(self):
        # без ссылок поле room пусто, а не None
        event = _parse_one(_vevent(), self.now)
        self.assertEqual(event["room"], "")

    def test_event_room_falls_back_to_location(self):
        # событие «со стороны» (без поля room) показывает комнату
        # по месту встречи — прежние карточки не потеряли ссылку
        room = ical.event_room({"location": "https://dion.vc/event/voiceroom"})
        self.assertEqual(room, ("voiceroom", "https://dion.vc/event/voiceroom"))
        self.assertIsNone(ical.event_room({"location": "переговорная"}))
        self.assertIsNone(ical.event_room({}))


class TestRoomInRecurrenceAndMerge(unittest.TestCase):
    """Повторы несут комнату серии; слияние замечает её смену."""

    def setUp(self):
        import datetime as _dt
        self.now = _dt.datetime(2026, 1, 1).timestamp()

    def test_recurrence_carries_room(self):
        # ежедневная планёрка с «Видеосвязью»: каждый день недели —
        # со своей комнатой, без визита к серверу за каждым днём
        text = _vevent(extra=[
            "RRULE:FREQ=DAILY",
            "URL:https://dion.vc/event/daily-ops"])
        events = ical.parse_events(text, now=self.now)
        self.assertGreaterEqual(len(events), 2)
        for event in events:
            self.assertEqual(event["room"], "https://dion.vc/event/daily-ops")

    def test_merge_keeps_room_of_unchanged_event(self):
        now = self.now
        stored = [{"uid": "m1", "title": "тест2", "start": now + 7200,
                   "end": None, "all_day": False, "location": "",
                   "room": "https://dion.vc/event/marakushin",
                   "source": "vk", "lead_min": None, "notified": True}]
        fresh = [{"uid": "m1", "title": "тест2", "start": now + 7200,
                  "end": None, "all_day": False, "location": "",
                  "room": "https://dion.vc/event/marakushin"}]
        merged = ical.merge_events(stored, fresh, "vk", now=now)
        self.assertIs(merged[0], stored[0])
        self.assertTrue(merged[0]["notified"])

    def test_merge_updates_room_quietly(self):
        # встреча получила «Видеосвязь» после того, как уведомление
        # уже отработало: комната обновится в карточке (как и правка
        # названия), но повторного уведомления не будет —
        # будит только перенос времени, а не правка ссылки
        now = self.now
        stored = [{"uid": "m1", "title": "тест2", "start": now + 7200,
                   "end": None, "all_day": False, "location": "",
                   "source": "vk", "lead_min": 15, "notified": True}]
        fresh = [{"uid": "m1", "title": "тест2", "start": now + 7200,
                  "end": None, "all_day": False, "location": "",
                  "room": "https://dion.vc/event/marakushin"}]
        merged = ical.merge_events(stored, fresh, "vk", now=now)
        self.assertIsNot(merged[0], stored[0])
        self.assertEqual(merged[0]["room"], "https://dion.vc/event/marakushin")
        self.assertTrue(merged[0]["notified"])
        self.assertEqual(merged[0]["lead_min"], 15)

    def test_fresh_event_with_room_keeps_own_notified(self):
        # новая встреча с «Видеосвязью» — без тихого «погашения»:
        # уведомление сработает и покажет комнату
        now = self.now
        fresh = [{"uid": "m9", "title": "тест2", "start": now + 7200,
                  "end": None, "all_day": False, "location": "",
                  "room": "https://dion.vc/event/marakushin"}]
        merged = ical.merge_events([], fresh, "vk", now=now)
        self.assertEqual(merged[0]["room"], "https://dion.vc/event/marakushin")
        self.assertFalse(merged[0]["notified"])

    def test_signature_notices_room(self):
        # панель перестраивается, когда у встречи появилась комната:
        # комната входит в сигнатуру кэша
        base = {"uid": "m1", "title": "тест2", "start": 1, "end": None,
                "all_day": False, "location": "", "source": "vk",
                "lead_min": None, "notified": False}
        with_room = dict(base, room="https://dion.vc/event/marakushin")
        self.assertNotEqual(ical.events_signature([base]),
                            ical.events_signature([with_room]))


class TestRoomSurvivesStorage(unittest.TestCase):
    """Комната из «Видеосвязи» переживает запись и чтение кэша."""

    def test_roundtrip(self):
        import storage
        data_dir = tempfile.mkdtemp(prefix="napominalka_r17_store_")
        try:
            store = storage.Storage(data_dir)
            event = {"uid": "m1", "title": "тест2", "start": 2000000000,
                     "end": None, "all_day": False, "location": "",
                     "room": "https://dion.vc/event/marakushin",
                     "lead_min": None, "notified": False, "source": "vk"}
            store.save_calendar_events([event])
            loaded = store.load_calendar_events()
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["room"],
                             "https://dion.vc/event/marakushin")
        finally:
            shutil.rmtree(data_dir, ignore_errors=True)

    def test_old_cache_without_room_still_loads(self):
        # кэш прошлой версии не знает поля room: чтение не падает,
        # комната подъедет первой же синхронизацией
        import storage
        data_dir = tempfile.mkdtemp(prefix="napominalka_r17_old_")
        try:
            store = storage.Storage(data_dir)
            event = {"uid": "m1", "title": "тест2", "start": 2000000000,
                     "end": None, "all_day": False, "location": "",
                     "lead_min": None, "notified": False, "source": "vk"}
            store.save_calendar_events([event])
            loaded = store.load_calendar_events()
            self.assertEqual(loaded[0]["room"], "")
        finally:
            shutil.rmtree(data_dir, ignore_errors=True)


class TestToastGeometryBounds(unittest.TestCase):
    """Геометрия уведомления: трей не перекрыт ни при каких размерах.

    Окно прижато к нижнему краю рабочей области: растёт вверх
    и сжимается вниз, всегда оставаясь над панелью задач.
    """

    WORK = (0, 0, 1600, 854)     # экран 1600x900, панель задач 46 px

    def test_default_position_hovers_above_tray(self):
        x, y, height = notify.toast_geometry(self.WORK, 340, 220)
        self.assertEqual(x + 340, 1600 - 14)
        self.assertEqual(y + height, 854 - notify.TRAY_GAP_PX)

    def test_growth_is_upward_and_bottom_is_fixed(self):
        # новые карточки наращивают окно вверх: нижний край стоит,
        # верх уезжает выше верха прежнего, меньшего окна
        _, y_small, _h = notify.toast_geometry(self.WORK, 340, 120)
        x, y, height = notify.toast_geometry(self.WORK, 340, 700)
        self.assertEqual(y + height, 854 - notify.TRAY_GAP_PX)
        self.assertEqual(y, 854 - notify.TRAY_GAP_PX - 700)
        self.assertLess(y, y_small)

    def test_shrink_drops_window_to_bottom(self):
        # подтверждение нижней карточки: окно сжалось и ОПУСТИЛОСЬ
        # к нижнему краю, а не осталось висеть у верхнего якоря
        _, y0, _h = notify.toast_geometry(self.WORK, 340, 700)
        x, y, height = notify.toast_geometry(self.WORK, 340, 240)
        self.assertEqual(y + height, 854 - notify.TRAY_GAP_PX)
        self.assertGreater(y, y0)      # верх спустился вслед за окном

    def test_oversized_window_is_capped_above_tray(self):
        # несусветно большое окно укорачивается до рабочей области:
        # карточки листаются в холсте, трей остаётся на виду
        x, y, height = notify.toast_geometry(self.WORK, 340, 5000)
        self.assertLessEqual(height, 854 - notify.TRAY_GAP_PX - 8)
        self.assertEqual(y + height, 854 - notify.TRAY_GAP_PX)

    def test_side_taskbar_respected(self):
        # панель задач у правого края: окно не заходит на неё
        work = (0, 0, 1540, 900)     # 60 px панель справа
        x, y, height = notify.toast_geometry(work, 340, 220)
        self.assertLessEqual(x + 340, 1540)
        self.assertGreaterEqual(x, 0)

    def test_top_taskbar_respected(self):
        # панель задач наверху: окно не уезжает выше рабочей области
        work = (0, 60, 1600, 900)
        _x, y, _height = notify.toast_geometry(work, 340, 220)
        self.assertGreaterEqual(y, 60 + 8)

    def test_no_size_covers_tray(self):
        # перебор размеров: нижний край никогда не опускается ниже
        # рабочей области минус зазор
        left, top, right, bottom = self.WORK
        for width in (340, 500):
            for height in range(84, 2000, 97):
                x, y, h = notify.toast_geometry(self.WORK, width, height)
                self.assertLessEqual(y + h, bottom - notify.TRAY_GAP_PX)
                self.assertLessEqual(x + width, right)
                self.assertGreaterEqual(x, left)
                self.assertGreaterEqual(y, top + 8)


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestRoomInToastAndCard(unittest.TestCase):
    """Комната из «Видеосвязи» — в уведомлении и в карточке календаря."""

    @staticmethod
    def _descendants(widget):
        out = []
        for child in widget.winfo_children():
            out.append(child)
            out.extend(TestRoomInToastAndCard._descendants(child))
        return out

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r17_ui_")
        import main as main_mod
        self.main = main_mod
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        self.app.settings["hide_delay_sec"] = 9999
        self.app.root.update()

    def tearDown(self):
        try:
            self.app.quit_app()
        except Exception:
            try:
                self.app.root.destroy()
            except Exception:
                pass
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def _toast_with(self, event):
        app = self.app
        app.update_calendar_events([event], "vk")
        app.settings["event_lead_min"] = 30
        app.notifier.check()
        app.root.update()
        self.assertIsNotNone(app.notifier.toast)
        return app.notifier.toast

    def _links(self, root, text=None):
        import widgets
        return [item for item in TestRoomInToastAndCard._descendants(root)
                if isinstance(item, widgets.LinkLabel)
                and (text is None or item.cget("text") == text)]

    def test_room_from_video_link_in_notification(self):
        # точный случай с фото: «Место» пусто, ссылка — в «Видеосвязи»,
        # в уведомлении видна «Комната: marakushin» и открывается
        # одним щелчком
        start = time.time() + 25 * 60
        event = {"uid": "video-1", "title": "тест2",
                 "start": start, "end": None, "all_day": False,
                 "location": "",
                 "room": "https://dion.vc/event/marakushin"}
        toast = self._toast_with(event)
        links = self._links(toast.inner, "marakushin")
        self.assertEqual(len(links), 1)
        with mock.patch("util.open_url") as opener:
            links[0].command()
        opener.assert_called_once_with("https://dion.vc/event/marakushin")

    def test_place_text_plus_room_rows_in_notification(self):
        # «Место» — переговорная, комната — из «Видеосвязи»: в окне
        # обе строки, каждая на своём месте
        start = time.time() + 25 * 60
        event = {"uid": "video-2", "title": "тест2",
                 "start": start, "end": None, "all_day": False,
                 "location": "Переговорная 3-12",
                 "room": "https://dion.vc/event/marakushin"}
        toast = self._toast_with(event)
        self.assertEqual(len(self._links(toast.inner, "marakushin")), 1)
        labels = [str(item.cget("text"))
                  for item in TestRoomInToastAndCard._descendants(toast.inner)
                  if isinstance(item, tk.Label)]
        self.assertTrue(any("Переговорная 3-12" in text
                            for text in labels))
        self.assertTrue(any("Комната:" in text for text in labels))

    def test_room_from_video_link_in_card(self):
        # карточка календаря показывает ту же комнату, что и окно
        start = time.time() + 25 * 60
        event = {"uid": "video-3", "title": "тест2",
                 "start": start, "end": None, "all_day": False,
                 "location": "",
                 "room": "https://dion.vc/event/marakushin"}
        holder = tk.Frame(self.app.panel.inner)
        self.app.panel._cal_place_row(event, holder, "#FFFFFF")
        links = self._links(holder, "marakushin")
        self.assertEqual(len(links), 1)
        with mock.patch("util.open_url") as opener:
            links[0].command()
        opener.assert_called_once_with("https://dion.vc/event/marakushin")


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestToastNeverCoversTray(unittest.TestCase):
    """Живое окно уведомления не налезает на область трея."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r17_tray_")
        import main as main_mod
        self.main = main_mod
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        self.app.settings["hide_delay_sec"] = 9999
        self.app.root.update()

    def tearDown(self):
        try:
            self.app.quit_app()
        except Exception:
            try:
                self.app.root.destroy()
            except Exception:
                pass
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def test_real_toast_stays_above_tray(self):
        app = self.app
        start = time.time() + 25 * 60
        event = {"uid": "tray-1", "title": "тест2",
                 "start": start, "end": None, "all_day": False,
                 "location": "", "room": "https://dion.vc/event/marakushin"}
        app.update_calendar_events([event], "vk")
        app.settings["event_lead_min"] = 30
        app.notifier.check()
        app.root.update()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        app.root.update_idletasks()
        screen_h = toast.winfo_screenheight()
        left, top, right, bottom = toast._work_rect()
        self.assertLessEqual(bottom, screen_h)
        # нижний край окна — над границей рабочей области минус зазор:
        # панель задач (трей) остаётся целиком на виду
        self.assertLessEqual(toast.winfo_rooty() + toast.winfo_height(),
                             bottom - notify.TRAY_GAP_PX + 1)
        self.assertGreaterEqual(toast.winfo_rooty(), top + 8 - 1)


if __name__ == "__main__":
    unittest.main()
