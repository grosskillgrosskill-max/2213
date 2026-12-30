# -*- coding: utf-8 -*-
"""Тесты раунда 23: верная дата переноса и новое место встречи.

Пользовательские требования этого раунда:
  — в карточке «Встреча изменена» слово «завтра» показывается только
    когда встреча действительно завтра: если её перенесли на два дня
    и дальше, выводится календарная дата со временем, а не «новое
    время завтра в 18:10», каким бы ни было прежнее время встречи;
  — изменение анализируется не только по времени, но и по месту
    проведения: смена ссылки на комнату видеосвязи (https) или поля
    «Место» тоже замечается после синхронизации;
  — если ссылка на комнату изменилась, в уведомлении под строкой
    «Новое время: …» появляется строка «Новая комната: <имя>»
    со значком копирования.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

import ical
import texts
import util

try:
    import tkinter as tk
    import widgets
except ImportError:
    tk = None
    widgets = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))

DAY = 86400


def _event(uid, title, start, end=None, **extra):
    record = {"uid": uid, "title": title, "start": start,
              "end": end, "all_day": False, "location": "",
              "room": "", "source": "vk", "lead_min": None,
              "notified": False, "start_notified": False}
    record.update(extra)
    return record


class TestChangedTimeFromToday(unittest.TestCase):
    """«Завтра» в карточке изменения — от сегодняшнего дня.

    Прежний код передавал в remind_when старое время встречи как
    «сейчас»: встреча, уехавшая со «завтра» на послезавтра, писалась
    «новое время завтра в 18:10» — слово «завтра» было относительно
    прежнего дня встречи, а не сегодняшнего.
    """

    def setUp(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)
        # фиксированное «сегодня» 15:00 по Москве — от времени суток
        # запуска тест не зависит
        self.now = ical.day_start(1799999999) + 15 * 3600
        self.today = ical.day_start(self.now)

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def _at(self, day_offset, hour=18, minute=10):
        return self.today + day_offset * DAY + hour * 3600 + minute * 60

    def test_same_day_shows_time_only(self):
        self.assertEqual(util.remind_when(self._at(0), self.now),
                         "в 18:10")

    def test_tomorrow_shows_tomorrow(self):
        self.assertEqual(util.remind_when(self._at(1), self.now),
                         "завтра в 18:10")

    def test_two_days_ahead_shows_calendar_date(self):
        when = util.remind_when(self._at(2), self.now)
        self.assertNotIn("завтра", when)
        self.assertIn(", 18:10", when)
        self.assertIn(util.MONTHS_GEN[
            util._dt.datetime.fromtimestamp(
                util._pseudo(self._at(2)),
                util._dt.timezone.utc).date().month - 1], when)

    def test_meeting_moved_from_tomorrow_on_two_days_is_not_tomorrow(self):
        # сценарий пользователя: встреча стояла на завтра, потом её
        # увезли ещё на несколько дней — «завтра в 18:10» оставалось
        # в сообщении; теперь показывается календарная дата
        old_start = self._at(1)
        new_start = self._at(3)
        self.assertEqual(util.remind_when(new_start, self.now),
                         util.remind_when(new_start, self.now))
        when = util.remind_when(new_start, self.now)
        self.assertNotEqual(when, "завтра в 18:10")
        self.assertIn(", 18:10", when)

    def test_old_start_is_not_used_as_now(self):
        # регресс: вторым аргументом remind_when получает текущий
        # момент, а не прежнее время встречи — иначе «завтра»
        # считалось бы от старого дня
        new_start = self._at(2)
        good = util.remind_when(new_start, self.now)
        bad = util.remind_when(new_start, self._at(1))
        self.assertNotEqual(good, bad)
        self.assertNotIn("завтра", good)
        self.assertIn("завтра", bad)      # прежнее поведение — ошибка


class TestVenueChangeDetection(unittest.TestCase):
    """Изменение места встречи замечается наравне со временем."""

    def setUp(self):
        self.now = time.time()

    def test_room_link_change_is_a_change(self):
        old = [_event("a", "Планинг", self.now + 3600,
                      room="https://dion.vc/event/oldroom")]
        new = [_event("a", "Планинг", self.now + 3600,
                      room="https://dion.vc/event/newroom")]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(len(moved), 1)
        event, record = moved[0]
        self.assertEqual(record["kind"], "moved")
        self.assertTrue(record["room_changed"])
        # время не трогали — в записи оно прежнее
        self.assertEqual(record["old_start"], record["new_start"])
        self.assertEqual(deleted, [])

    def test_room_added_is_a_change(self):
        old = [_event("a", "Планинг", self.now + 3600)]
        new = [_event("a", "Планинг", self.now + 3600,
                      room="https://dion.vc/event/room1")]
        moved, _ = ical.detect_meeting_changes(old, new, "all", self.now)
        self.assertEqual(len(moved), 1)
        self.assertTrue(moved[0][1]["room_changed"])

    def test_place_text_change_is_a_change(self):
        old = [_event("a", "Планинг", self.now + 3600,
                      location="Переговорная 3")]
        new = [_event("a", "Планинг", self.now + 3600,
                      location="Переговорная 7")]
        moved, _ = ical.detect_meeting_changes(old, new, "all", self.now)
        self.assertEqual(len(moved), 1)
        self.assertTrue(moved[0][1]["room_changed"])

    def test_unchanged_meeting_with_room_is_not_a_change(self):
        room = "https://dion.vc/event/room1"
        old = [_event("a", "Планинг", self.now + 3600, room=room)]
        new = [_event("a", "Планинг", self.now + 3600, room=room)]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(deleted, [])

    def test_time_move_without_room_change_flags_room_false(self):
        old = [_event("a", "Планинг", self.now + 3600,
                      room="https://dion.vc/event/room1")]
        new = [_event("a", "Планинг", self.now + 7200,
                      room="https://dion.vc/event/room1")]
        moved, _ = ical.detect_meeting_changes(old, new, "all", self.now)
        self.assertEqual(len(moved), 1)
        self.assertFalse(moved[0][1]["room_changed"])

    def test_new_uid_same_title_room_change_matched_by_title(self):
        # сервер пересоздал встречу и сменил комнату: время то же —
        # сравнение по названию должно заметить смену места
        old = [_event("old-uid", "Планинг",
                      self.now + 3600, room="https://dion.vc/event/room1")]
        new = [_event("new-uid", "Планинг",
                      self.now + 3600, room="https://dion.vc/event/room2")]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(len(moved), 1)
        self.assertTrue(moved[0][1]["room_changed"])
        self.assertEqual(deleted, [])

    def test_new_uid_same_title_same_venue_is_not_a_move(self):
        # регресс: пересоздание записи без изменений места
        # по-прежнему не считается переносом
        old = [_event("old-uid", "Планинг", self.now + 3600)]
        new = [_event("new-uid", "Планинг", self.now + 3600)]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(deleted, [])

    def test_location_with_link_counts_room_not_text(self):
        # ссылка на комнату живёт в поле «Место»: та же комната
        # вокруг другого текста изменением места не считается,
        # сменившаяся комната — считается
        same = "Звонок в https://dion.vc/event/room1, не опаздывать"
        old = [_event("a", "Планинг", self.now + 3600, location=same,
                      room="https://dion.vc/event/room1")]
        new = [_event("a", "Планинг", self.now + 3600, location=same,
                      room="https://dion.vc/event/room1")]
        moved, _ = ical.detect_meeting_changes(old, new, "all", self.now)
        self.assertEqual(moved, [])
        other = "Звонок в https://dion.vc/event/room2, не опаздывать"
        new2 = [_event("a", "Планинг", self.now + 3600, location=other,
                       room="https://dion.vc/event/room2")]
        moved2, _ = ical.detect_meeting_changes(old, new2, "all", self.now)
        self.assertEqual(len(moved2), 1)
        self.assertTrue(moved2[0][1]["room_changed"])

    def test_venue_change_record_survives_merge(self):
        # запись об изменении с флагом комнаты переживает пересоздание
        # кэша при следующем опросе — как и остальные поля записи
        stored = [_event("a", "Планинг", ical.day_start(self.now) + 3600,
                         tracked=True,
                         change={"kind": "moved", "old_start": 1,
                                 "new_start": 2, "room_changed": True,
                                 "at": self.now})]
        fresh = [{"uid": "a", "title": "Планинг",
                  "start": ical.day_start(self.now) + 7200, "end": None,
                  "all_day": False, "location": "", "room": ""}]
        merged = ical.merge_events(stored, fresh, "vk", self.now)
        self.assertTrue(merged[0]["change"]["room_changed"])


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestRound23Ui(unittest.TestCase):
    """Живой прогон: дата в карточке изменения и строка новой комнаты."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r23_")
        import main as main_mod
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        self.app.settings["hide_delay_sec"] = 9999
        self.texts = texts

    def tearDown(self):
        try:
            self.app.quit_app()
        except Exception:
            pass
        try:
            self.app.root.destroy()
        except Exception:
            pass
        shutil.rmtree(self.data_dir, ignore_errors=True)

    @staticmethod
    def _labels(window):
        out = []
        for child in window.winfo_children():
            if isinstance(child, tk.Label):
                out.append(str(child.cget("text")))
            out.extend(TestRound23Ui._labels(child))
        return out

    @staticmethod
    def _widgets_of(window, cls):
        out = []
        for child in window.winfo_children():
            if isinstance(child, cls):
                out.append(child)
            out.extend(TestRound23Ui._widgets_of(child, cls))
        return out

    def test_moved_two_days_card_shows_calendar_date(self):
        app = self.app
        now = time.time()
        today = ical.day_start(now)
        at_1810 = today + 2 * DAY + 18 * 3600 + 10 * 60
        old = _event("far", "Планинг недели", today + DAY + 18 * 3600 + 600)
        app.calendar_events = [old]
        fresh = [{"uid": "far", "title": "Планинг недели", "start": at_1810,
                  "end": at_1810 + 1800, "all_day": False,
                  "location": "", "room": ""}]
        self.assertTrue(app.update_calendar_events(fresh, "vk"))
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        body = "\n".join(self._labels(toast))
        self.assertIn("встреча изменена", body)
        expected = util.remind_when(at_1810, time.time())
        self.assertIn("новое время: {0}".format(expected), body)
        # слово «завтра» не должно врать: встреча через два дня
        self.assertNotIn("новое время: завтра", body)

    def test_room_change_card_shows_new_room_with_copy(self):
        app = self.app
        now = time.time()
        start = now + 5400
        old = _event("room", "Демо продукта", start, start + 1800,
                     room="https://dion.vc/event/oldroom")
        app.calendar_events = [old]
        fresh = [{"uid": "room", "title": "Демо продукта", "start": start,
                  "end": start + 1800, "all_day": False, "location": "",
                  "room": "https://dion.vc/event/newroom"}]
        self.assertTrue(app.update_calendar_events(fresh, "vk"))
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        body = "\n".join(self._labels(toast))
        self.assertIn("встреча изменена", body)
        self.assertIn("новое время:", body)
        # строка «Новая комната: …» — под новым временем
        self.assertIn(texts.CAL_CHANGED_NEW_ROOM, body)
        self.assertIn("newroom", body)
        # прежней подписи «Комната:» в карточке изменения нет
        self.assertNotIn(texts.CAL_ROOM_LABEL, body)
        # значок копирования кладёт в буфер имя новой комнаты
        copies = self._widgets_of(toast, widgets.CopyButton)
        self.assertTrue(any(btn.copy_text() == "newroom"
                            for btn in copies))
        # «глаза» стоят в строке новой комнаты, а не в заголовке
        eyes = self._widgets_of(toast, widgets.EyeButton)
        self.assertTrue(eyes)

    def test_place_change_card_shows_new_place(self):
        app = self.app
        now = time.time()
        start = now + 5400
        old = _event("place", "Собеседование", start, start + 1800,
                     location="Переговорная 3")
        app.calendar_events = [old]
        fresh = [{"uid": "place", "title": "Собеседование", "start": start,
                  "end": start + 1800, "all_day": False,
                  "location": "Переговорная 7", "room": ""}]
        self.assertTrue(app.update_calendar_events(fresh, "vk"))
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        body = "\n".join(self._labels(toast))
        self.assertIn(texts.CAL_CHANGED_NEW_PLACE.format(
            place="Переговорная 7"), body)

    def test_unchanged_room_card_keeps_plain_room_label(self):
        # перенос только по времени: комната та же — строка обычная,
        # «Комната:», без слова «новая»
        app = self.app
        now = time.time()
        start = now + 3600
        room = "https://dion.vc/event/sameroom"
        old = _event("same", "Стендап", start, start + 1800, room=room)
        app.calendar_events = [old]
        fresh = [{"uid": "same", "title": "Стендап", "start": start + 3600,
                  "end": start + 5400, "all_day": False, "location": "",
                  "room": room}]
        self.assertTrue(app.update_calendar_events(fresh, "vk"))
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        body = "\n".join(self._labels(toast))
        self.assertIn(texts.CAL_ROOM_LABEL, body)
        self.assertNotIn(texts.CAL_CHANGED_NEW_ROOM, body)

    def test_panel_change_line_shows_date_for_two_days(self):
        # вкладка «Календарь»: перенос на послезавтра подписан
        # календарной датой, а не «завтра». Карточка отрисовывается
        # напрямую — тест не зависит от того, какой сегодня день
        # недели и попадает ли послезавтра в перспективу «Неделя»
        app = self.app
        now = time.time()
        today = ical.day_start(now)
        at_1800 = today + 2 * DAY + 18 * 3600
        old = _event("pan", "Планинг недели", today + 18 * 3600)
        app.calendar_events = [old]
        fresh = [{"uid": "pan", "title": "Планинг недели", "start": at_1800,
                  "end": at_1800 + 1800, "all_day": False,
                  "location": "", "room": ""}]
        self.assertTrue(app.update_calendar_events(fresh, "vk"))
        moved_live = next(e for e in app.calendar_events
                          if e["uid"] == "pan")
        self.assertTrue(moved_live["change"]["room_changed"] is False)
        app.panel.show()
        app.panel._switch_tab("calendar")
        app.panel._cal_event_row(moved_live)
        labels = "\n".join(self._labels(app.panel))
        expected = texts.CAL_CHANGED_LINE.format(
            when=util.remind_when(at_1800, time.time()))
        self.assertIn(expected, labels)
        self.assertNotIn("новое время: завтра", labels.lower())


if __name__ == "__main__":
    unittest.main()
