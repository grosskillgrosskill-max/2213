# -*- coding: utf-8 -*-
"""Тесты раунда 16: повторное уведомление, комната в уведомлении,
календарная неделя, один сетевой заход за проверку.

Что проверяем:
  — «Понятно» переживает фоновую синхронизацию: уведомление о встрече
    больше не всплывает второй раз после подтверждения;
  — подтверждение помечает живую встречу кэша, даже если карточка
    держит устаревшую копию;
  — место встречи (комната Dion) видно и в уведомлении — рабочая
    ссылка, открывающаяся в браузере;
  — место встречи переживает перезапуск (calendar.json);
  — CalDAV-запрос спрашивает у сервера только текущую календарную
    неделю и получает расписание одним заходом (calendar-data), не
    скачивая каждую встречу отдельно.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))

import ical  # noqa: E402
import vkmail  # noqa: E402


DAY = 86400


class TestMergeKeepsObjects(unittest.TestCase):
    """Слияние кэша: неизменная встреча остаётся прежним объектом."""

    def setUp(self):
        import datetime as _dt
        self.now = _dt.datetime(2026, 1, 5, 9).timestamp()

    def _stored(self, **extra):
        event = {"uid": "m1", "title": "Планёрка",
                 "start": self.now + 7200, "end": None, "all_day": False,
                 "location": "https://dion.vc/event/voiceroom",
                 "source": "vk", "lead_min": None, "notified": True}
        event.update(extra)
        return event

    def test_same_event_keeps_object_and_flags(self):
        # подтверждённая встреча приезжает с сервера без изменений —
        # объект, «Понятно» и выбранное время напоминания живут дальше
        stored = [self._stored(lead_min=15)]
        fresh = [{"uid": "m1", "title": "Планёрка",
                  "start": self.now + 7200, "end": None, "all_day": False,
                  "location": "https://dion.vc/event/voiceroom"}]
        merged = ical.merge_events(stored, fresh, "vk", now=self.now)
        self.assertIs(merged[0], stored[0])
        self.assertTrue(merged[0]["notified"])
        self.assertEqual(merged[0]["lead_min"], 15)

    def test_changed_event_gets_new_object_but_keeps_lead(self):
        stored = [self._stored(lead_min=15)]
        fresh = [{"uid": "m1", "title": "Планёрка (перенесена)",
                  "start": self.now + 7200, "end": None, "all_day": False,
                  "location": "https://dion.vc/event/voiceroom"}]
        merged = ical.merge_events(stored, fresh, "vk", now=self.now)
        self.assertIsNot(merged[0], stored[0])
        self.assertEqual(merged[0]["lead_min"], 15)
        # название обновилось с сервера
        self.assertEqual(merged[0]["title"], "Планёрка (перенесена)")

    def test_moved_meeting_wakes_notification(self):
        # организатор перенёс встречу — напоминание сработает заново
        stored = [self._stored()]
        fresh = [{"uid": "m1", "title": "Планёрка",
                  "start": self.now + 5 * 3600, "end": None,
                  "all_day": False,
                  "location": "https://dion.vc/event/voiceroom"}]
        merged = ical.merge_events(stored, fresh, "vk", now=self.now)
        self.assertFalse(merged[0]["notified"])

    def test_vanished_event_dropped(self):
        stored = [self._stored()]
        merged = ical.merge_events(stored, [], "vk", now=self.now)
        self.assertEqual(merged, [])

    def test_signature_unchanged_for_same_objects(self):
        # слияние не должно «дёргать» панель, когда ничего не поменялось
        stored = [self._stored()]
        before = ical.events_signature(stored)
        fresh = [{"uid": "m1", "title": "Планёрка",
                  "start": self.now + 7200, "end": None, "all_day": False,
                  "location": "https://dion.vc/event/voiceroom"}]
        merged = ical.merge_events(stored, fresh, "vk", now=self.now)
        self.assertEqual(ical.events_signature(merged), before)


class TestLocationSurvivesRestart(unittest.TestCase):
    """Место встречи (комната Dion) переживает запись и чтение кэша."""

    def test_roundtrip(self):
        import storage as storage_mod
        directory = tempfile.mkdtemp(prefix="napominalka_r16_loc_")
        try:
            storage = storage_mod.Storage(directory)
            start = ical.day_start() + 3600
            events = [{"uid": "m1", "title": "Планёрка", "start": start,
                       "end": None, "all_day": False,
                       "location": "https://dion.vc/event/voiceroom",
                       "lead_min": None, "notified": False,
                       "source": "vk"}]
            storage.save_calendar_events(events)
            loaded = storage.load_calendar_events()
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["location"],
                             "https://dion.vc/event/voiceroom")
        finally:
            shutil.rmtree(directory, ignore_errors=True)


_MULTISTATUS_INLINE = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<D:multistatus xmlns:D="DAV:" '
    'xmlns:C="urn:ietf:params:xml:ns:caldav">'
    '<D:response><D:href>/cal/1.ics</D:href>'
    '<D:propstat><D:prop><D:getetag>"a"</D:getetag>'
    '<C:calendar-data>BEGIN:VCALENDAR&#10;BEGIN:VEVENT&#10;'
    'UID:one&#10;SUMMARY:Первая&#10;DTSTART:20300915T100000&#10;'
    'END:VEVENT&#10;END:VCALENDAR&#10;</C:calendar-data></D:prop>'
    '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>'
    '<D:response><D:href>/cal/2.ics</D:href>'
    '<D:propstat><D:prop><D:getetag>"b"</D:getetag>'
    '<C:calendar-data><![CDATA[BEGIN:VCALENDAR\n'
    'BEGIN:VEVENT\nUID:two\nSUMMARY:Вторая\n'
    'DTSTART:20300916T100000\nEND:VEVENT\nEND:VCALENDAR\n'
    ']]></C:calendar-data></D:prop>'
    '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>'
    '</D:multistatus>'
)

_MULTISTATUS_HREFS = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<D:multistatus xmlns:D="DAV:" '
    'xmlns:C="urn:ietf:params:xml:ns:caldav">'
    '<D:response><D:href>/cal/1.ics</D:href>'
    '<D:propstat><D:prop><D:getetag>"a"</D:getetag></D:prop>'
    '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>'
    '</D:multistatus>'
)


class TestSingleRequestSync(unittest.TestCase):
    """Расписание приезжает одним запросом; запасной путь цел."""

    def test_calendar_data_extracted_from_multistatus(self):
        pairs = vkmail._calendar_data_from_multistatus(_MULTISTATUS_INLINE)
        self.assertEqual(len(pairs), 2)
        titles = sorted(ical.parse_events(body, now=0)[0]["title"]
                        for _href, body, _etag in pairs)
        self.assertEqual(titles, ["Вторая", "Первая"])
        # каждая встреча знает свой адрес на сервере — по нему ответ
        # «Иду / Не иду / Может быть» вернётся в календарь (PUT)
        hrefs = sorted(href for href, _body, _etag in pairs)
        self.assertEqual(hrefs, ["/cal/1.ics", "/cal/2.ics"])
        # и свою версию (getetag) — она уходит с PUT в заголовке
        # If-Match: без него серверы честной конкуренции отвечают 412
        self.assertEqual(sorted(etag for _h, _b, etag in pairs),
                         ['"a"', '"b"'])

    def test_no_calendar_data_means_fallback(self):
        self.assertEqual(
            vkmail._calendar_data_from_multistatus(_MULTISTATUS_HREFS), [])
        self.assertEqual(vkmail._calendar_data_from_multistatus("мусор"), [])

    def test_fetch_endpoint_prefers_inline_data(self):
        # сервер приложил события к ответу REPORT — больше ни одного
        # сетевого захода: каждая встреча не скачивается отдельно
        calls = []

        def fake_request(url, login, password, **kwargs):
            calls.append(url)
            method = kwargs.get("method", "GET")
            if method == "REPORT":
                return _MULTISTATUS_INLINE, False
            raise AssertionError("лишний запрос: {0} {1}".format(
                method, url))

        with mock.patch.object(vkmail, "_try_request", fake_request):
            pieces, warn = vkmail._fetch_endpoint(
                "https://server/cal/", "u", "p")
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(pieces), 2)
        self.assertFalse(warn)

    def test_fetch_endpoint_falls_back_to_hrefs(self):
        # старый сервер прислал только ссылки — каждая встреча качается
        # отдельно, как раньше
        calls = []

        def fake_request(url, login, password, **kwargs):
            method = kwargs.get("method", "GET")
            calls.append((method, url))
            if method == "REPORT":
                return _MULTISTATUS_HREFS, False
            # каждая встреча качается с версий (ETag) — для If-Match
            self.assertTrue(kwargs.get("want_headers"))
            return (("BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:one\n"
                     "SUMMARY:Первая\nDTSTART:20300915T100000\n"
                     "END:VEVENT\nEND:VCALENDAR\n",
                     {"ETag": '"v1"'}), False)

        with mock.patch.object(vkmail, "_try_request", fake_request):
            pieces, warn = vkmail._fetch_endpoint(
                "https://server/cal/", "u", "p")
        self.assertEqual(calls[0][0], "REPORT")
        self.assertEqual(calls[1], ("GET", "https://server/cal/1.ics"))
        self.assertEqual(len(pieces), 1)
        # версия из заголовка ответа едет вместе со встречей —
        # по ней PUT ответа пройдёт с If-Match
        self.assertEqual(pieces[0][2], '"v1"')

    def test_report_asks_for_calendar_data(self):
        body = vkmail._report_body()
        self.assertIn("calendar-data", body)
        self.assertIn("time-range", body)


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestToastAckSurvivesSync(unittest.TestCase):
    """Главный сценарий раунда: подтверждение при открытой карточке."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r16_ack_")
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

    def _pump(self, seconds, condition=None, timeout=None):
        deadline = time.time() + (timeout or seconds)
        while time.time() < deadline:
            self.app.root.update()
            if condition is not None and condition():
                return True
            time.sleep(0.05)
        self.app.root.update()
        return False if condition is not None else True

    def _due_event(self, uid="meet-1", minutes_ahead=30, location=""):
        start = time.time() + minutes_ahead * 60
        event = {"uid": uid, "title": "Планёрка {0}".format(uid),
                 "start": start, "end": None, "all_day": False,
                 "location": location}
        self.app.update_calendar_events([event], "vk")
        return self.app.calendar_events[0]

    def test_ack_survives_background_merge(self):
        app = self.app
        live = self._due_event()
        app.settings["event_lead_min"] = 60     # напоминание уже пора
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        self.assertEqual(len(toast.cards), 1)

        # фоновая проверка принесла ту же встречу — объекты кэша
        # не меняются, ссылка карточки жива
        same = [{"uid": live["uid"], "title": live["title"],
                 "start": live["start"], "end": None, "all_day": False,
                 "location": str(live.get("location") or "")}]
        app.update_calendar_events(same, "vk")
        self.assertIs(app.calendar_events[0], live)

        # пользователь подтвердил уведомление
        toast._ack_event(live)
        self._pump(1.5, condition=lambda: not toast.winfo_exists())
        self.assertTrue(live["notified"])

        # уведомление НЕ всплывает вторично
        for _ in range(3):
            app.notifier.check()
            self._pump(0.15)
        self.assertIsNone(app.notifier.toast)

    def test_ack_of_stale_copy_marks_live_event(self):
        # карточка могла держать копию, собранную до проверки:
        # подтверждение обязано пометить живую встречу кэша
        app = self.app
        live = self._due_event(uid="meet-2")
        stale = dict(live)                     # «мёртвая» копия карточки
        app.ack_event(stale)
        self.assertTrue(live["notified"])
        # и это записано на диск
        import json
        with open(os.path.join(self.data_dir, "calendar.json"),
                  encoding="utf-8") as handle:
            stored = json.load(handle)
        flags = [e.get("notified") for e in stored["events"]
                 if e["uid"] == "meet-2"]
        self.assertEqual(flags, [True])

    def test_set_event_lead_marks_live_event(self):
        # время напоминания у встреч ЕДИНО и задаётся только в параметрах:
        # старый вызов больше не пишет покомпонентный выбор (lead_min),
        # но и ронять программу не должен — состояние встречи не меняется
        app = self.app
        live = self._due_event(uid="meet-3")
        stale = dict(live)
        was_notified = bool(live.get("notified"))
        app.set_event_lead(stale, 30)
        self.assertIsNone(live.get("lead_min"))
        self.assertEqual(bool(live["notified"]), was_notified)


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestToastRoomLink(unittest.TestCase):
    """Комната встречи — рабочая ссылка прямо в уведомлении."""

    @staticmethod
    def _descendants(widget):
        out = []
        for child in widget.winfo_children():
            out.append(child)
            out.extend(TestToastRoomLink._descendants(child))
        return out

    def _toast_links(self, toast, text=None):
        # ищем внутри списка карточек: в подвале окна живёт своя
        # ссылка «Открыть панель», она тут ни при чём
        import widgets
        return [item for item in TestToastRoomLink._descendants(toast.inner)
                if isinstance(item, widgets.LinkLabel)
                and (text is None or item.cget("text") == text)]

    def _toast_labels(self, toast):
        return [item for item in TestToastRoomLink._descendants(toast.inner)
                if isinstance(item, tk.Label)]

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r16_room_")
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

    def _toast_with(self, location):
        app = self.app
        start = time.time() + 25 * 60
        event = {"uid": "room-1", "title": "Планёрка в Dion",
                 "start": start, "end": None, "all_day": False,
                 "location": location}
        app.update_calendar_events([event], "vk")
        app.settings["event_lead_min"] = 30
        app.notifier.check()
        app.root.update()
        self.assertIsNotNone(app.notifier.toast)
        return app.notifier.toast

    def _close_toast(self):
        toast = self.app.notifier.toast
        if toast is not None and toast.winfo_exists():
            for key in list(toast.cards):
                toast._remove_card(key)

    def test_dion_room_link_in_notification(self):
        toast = self._toast_with("https://dion.vc/event/voiceroom")
        links = self._toast_links(toast, "voiceroom")
        self.assertEqual(len(links), 1)
        labels = self._toast_labels(toast)
        self.assertTrue(any(l.cget("text") == "Комната:"
                            for l in labels))
        with mock.patch("util.open_url") as opener:
            links[0].command()
        opener.assert_called_once_with("https://dion.vc/event/voiceroom")

    def test_password_parameter_preserved_in_notification(self):
        toast = self._toast_with("https://dion.vc/event/abc?pwd=1")
        links = self._toast_links(toast, "abc")
        self.assertEqual(len(links), 1)
        with mock.patch("util.open_url") as opener:
            links[0].command()
        opener.assert_called_once_with("https://dion.vc/event/abc?pwd=1")

    def test_other_url_is_clickable_in_notification(self):
        toast = self._toast_with("https://vtb.ru/meeting/abc")
        links = self._toast_links(toast, "https://vtb.ru/meeting/abc")
        self.assertEqual(len(links), 1)
        with mock.patch("util.open_url") as opener:
            links[0].command()
        opener.assert_called_once_with("https://vtb.ru/meeting/abc")

    def test_plain_place_is_text_in_notification(self):
        toast = self._toast_with("переговорная 3-12")
        self.assertEqual(self._toast_links(toast), [])
        labels = [str(l.cget("text")) for l in self._toast_labels(toast)]
        self.assertTrue(any("переговорная 3-12" in text for text in labels))

    def test_no_location_still_shows_room_line(self):
        # строки «Комната:» — всегда: значок-«глаза» живёт на её уровне
        # и не должен переезжать, даже если комнаты нет
        toast = self._toast_with("")
        self.assertEqual(self._toast_links(toast), [])
        labels = [str(l.cget("text")) for l in self._toast_labels(toast)]
        self.assertTrue(any("Комната:" in text for text in labels))
        self.assertTrue(any("не указана" in text for text in labels))
        self.assertFalse(any("Место:" in text for text in labels))

    def _pump(self, seconds, condition=None, timeout=None):
        deadline = time.time() + (timeout or seconds)
        while time.time() < deadline:
            self.app.root.update()
            if condition is not None and condition():
                return True
            time.sleep(0.05)
        self.app.root.update()
        return False if condition is not None else True


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestToastCloseRace(unittest.TestCase):
    """Пока окно догорает, новое не вспыхивает поверх него."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r16_fade_")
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

    def _pump(self, seconds, condition=None, timeout=None):
        deadline = time.time() + (timeout or seconds)
        while time.time() < deadline:
            self.app.root.update()
            if condition is not None and condition():
                return True
            time.sleep(0.05)
        self.app.root.update()
        return False if condition is not None else True

    def test_no_second_window_while_fading_out(self):
        app = self.app
        app.settings["event_lead_min"] = 60
        first = {"uid": "f1", "title": "Первая",
                 "start": time.time() + 30 * 60, "end": None,
                 "all_day": False, "location": ""}
        app.update_calendar_events([first], "vk")
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)

        # окно закрывается и начинает растворяться…
        toast._ack_event(app.calendar_events[0])
        self._pump(0.05)
        closing = app.notifier.toast
        # …и тут приходит напоминание о другой встрече
        second = {"uid": "f2", "title": "Вторая",
                  "start": time.time() + 30 * 60, "end": None,
                  "all_day": False, "location": ""}
        app.update_calendar_events([second], "vk")
        app.notifier.check()
        # карточки не подкидываются в догорающее окно и не теряются:
        # новое окно соберётся следующим тактом, когда прежнее исчезло
        if closing is not None and closing.winfo_exists():
            self.assertIs(app.notifier.toast, closing)
        self._pump(1.5, condition=lambda: app.notifier.toast is None
                   or (app.notifier.toast is not None
                       and not app.notifier.toast._closing
                       and app.notifier.toast is not closing))
        self._pump(0.3)
        app.notifier.check()
        self._pump(0.5)
        fresh_toast = app.notifier.toast
        self.assertIsNotNone(fresh_toast)
        self.assertIsNot(fresh_toast, closing)
        self.assertIn("cal:uid:f2", fresh_toast.cards)


if __name__ == "__main__":
    unittest.main()
