# -*- coding: utf-8 -*-
"""Тесты раунда 15: фон, неделя, «Комната», чистка настроек.

Что проверяем:
  — горизонт: месяца больше нет, программа смотрит на неделю — и CalDAV
    запрос, и раскрытие повторов (RRULE);
  — обновление календаря бережно к интерфейсу: без изменений панель
    не перестраивается, меняется только строка состояния;
  — импорт ICS-файлов и опрос почты (IMAP) удалены целиком: ни полей,
    ни настроек, ни модулей в обязательном наборе;
  — место встречи: ссылка Dion показывается коротким именем комнаты
    («Комната: voiceroom») и открывается в браузере одним щелчком;
  — настройки говорят коротко, подробности живут в окне «Где взять ссылку?».
"""
import os
import re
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
import texts  # noqa: E402
import vkmail  # noqa: E402


class TestHorizonWeek(unittest.TestCase):
    """Горизонт — календарная неделя: до воскресенья включительно."""

    def test_report_window_is_calendar_week(self):
        # окно CalDAV-запроса кончается полночью после воскресенья:
        # пятница видит выходные целиком, а не «семь дней наперёд»
        now = time.time()
        body = vkmail._report_body()
        stamps = re.findall(r"\d{8}T\d{6}Z", body)
        self.assertEqual(len(stamps), 2)
        end = ical.week_end(now)
        parsed = time.mktime(time.strptime(stamps[1], "%Y%m%dT%H%M%SZ"))
        # UTC-метка внутри запроса отличается от локальной полночи
        # не больше чем на сутки (поясные сдвиги) и не раньше неё
        self.assertGreaterEqual(parsed, end - 86400)
        self.assertLessEqual(parsed, end + 86400)

    def test_week_end_boundaries(self):
        import datetime as _dt
        # пятница — граница в полночь понедельника: пятница, суббота
        # и воскресенье видны целиком. Метки — явное московское время:
        # границы недели считаются по поясу из настроек (по умолчанию
        # Москва), а не по часам самого компьютера
        msk = _dt.timezone(_dt.timedelta(hours=3))
        friday = _dt.datetime(2027, 1, 15, 12, tzinfo=msk).timestamp()
        self.assertEqual(ical.week_end(friday),
                         ical.day_start(friday) + 3 * 86400)
        # понедельник — вся неделя вперёд
        monday = _dt.datetime(2027, 1, 18, 9, tzinfo=msk).timestamp()
        self.assertEqual(ical.week_end(monday),
                         ical.day_start(monday) + 7 * 86400)
        # воскресенье — только оно само
        sunday = _dt.datetime(2027, 1, 17, 23, tzinfo=msk).timestamp()
        self.assertEqual(ical.week_end(sunday),
                         ical.day_start(sunday) + 1 * 86400)

    def test_rrule_stops_at_week_end(self):
        # повторяющаяся встреча раскрывается до воскресенья включительно:
        # в пятницу недельный стендап даёт сегодняшнее и субботне-
        # воскресное вхождения, но не понедельник следующей недели
        import datetime as _dt
        friday = _dt.datetime(2027, 1, 15, 9).timestamp()
        text = ("BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:daily\n"
                "SUMMARY:Ежедневный созвон\n"
                "DTSTART:20270115T090000\nRRULE:FREQ=DAILY\n"
                "END:VEVENT\nEND:VCALENDAR\n")
        events = ical.parse_events(text, now=friday)
        days = sorted(_dt.date.fromtimestamp(e["start"]) for e in events)
        self.assertEqual([d.day for d in days], [15, 16, 17])

    def test_month_view_absent_everywhere(self):
        self.assertNotIn("month", ical.VIEWS)
        self.assertNotIn("month", ical.VIEW_SPAN)
        views = [key for key, _label in texts.CAL_VIEW_LABELS]
        self.assertEqual(views, ["today", "tomorrow", "week"])
        self.assertFalse(hasattr(texts, "CAL_EMPTY_MONTH"))


class TestDionRoom(unittest.TestCase):
    """Разбор места встречи: комната Dion из ссылки вида dion.vc/event/…"""

    def test_plain_link(self):
        self.assertEqual(
            ical.dion_room("https://dion.vc/event/voiceroom"),
            ("voiceroom", "https://dion.vc/event/voiceroom"))

    def test_link_with_password_parameter(self):
        # имя комнаты — без параметров, ссылка — с ними: откроется как есть
        self.assertEqual(
            ical.dion_room("https://dion.vc/event/abc?pwd=1"),
            ("abc", "https://dion.vc/event/abc?pwd=1"))

    def test_link_inside_text(self):
        room = ical.dion_room(
            "Созвон в Dion: https://dion.vc/event/standup, жду всех")
        self.assertEqual(room, ("standup", "https://dion.vc/event/standup"))

    def test_trailing_slash_and_case(self):
        self.assertEqual(
            ical.dion_room("HTTPS://DION.VC/Event/Room1/"),
            ("Room1", "HTTPS://DION.VC/Event/Room1"))

    def test_not_a_room(self):
        self.assertIsNone(ical.dion_room("переговорная 3-12"))
        self.assertIsNone(ical.dion_room("https://vtb.ru/meet/abc"))
        self.assertIsNone(ical.dion_room(""))
        self.assertIsNone(ical.dion_room("https://dion.vc/event/"))
        self.assertIsNone(ical.dion_room(None))


class TestLocationPipeline(unittest.TestCase):
    """Место встречи проходит весь путь: поле LOCATION, повторы, кэш."""

    def setUp(self):
        import datetime as _dt
        self.now = _dt.datetime(2026, 1, 1).timestamp()

    def _ics(self, body):
        return ("BEGIN:VCALENDAR\nBEGIN:VEVENT\n" + body +
                "\nEND:VEVENT\nEND:VCALENDAR\n")

    def test_parse_keeps_location(self):
        events = ical.parse_events(
            self._ics("UID:m1\nSUMMARY:Планёрка в Dion\n"
                      "DTSTART:20260106T100000\n"
                      "LOCATION:https://dion.vc/event/voiceroom"),
            now=self.now)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["location"],
                         "https://dion.vc/event/voiceroom")

    def test_recurrence_inherits_location(self):
        # «сегодня» — четверг: раскрытие повторов кончается воскресеньем,
        # поэтому серия стоит в пределах этой же недели
        events = ical.parse_events(
            self._ics("UID:standup\nSUMMARY:Стендап\n"
                      "DTSTART:20260102T100000\n"
                      "RRULE:FREQ=DAILY;COUNT=3\n"
                      "LOCATION:https://dion.vc/event/standup"),
            now=self.now)
        self.assertEqual(len(events), 3)
        self.assertTrue(all(
            event["location"] == "https://dion.vc/event/standup"
            for event in events))

    def test_merge_keeps_location(self):
        import datetime as _dt
        future = _dt.datetime(2026, 1, 6, 10).timestamp()
        merged = ical.merge_events(
            [], [{"uid": "m1", "title": "Планёрка", "start": future,
                  "end": None, "all_day": False,
                  "location": "https://dion.vc/event/voiceroom"}],
            "vk", now=self.now)
        self.assertEqual(merged[0]["location"],
                         "https://dion.vc/event/voiceroom")

    def test_signature_notices_location_and_lead(self):
        import datetime as _dt
        start = _dt.datetime(2026, 1, 6, 10).timestamp()
        base = {"uid": "m1", "title": "Планёрка", "start": start,
                "end": None, "all_day": False, "source": "vk"}
        without = ical.events_signature([base])
        with_room = ical.events_signature(
            [dict(base, location="https://dion.vc/event/voiceroom")])
        with_lead = ical.events_signature([dict(base, lead_min=30)])
        self.assertNotEqual(without, with_room)
        self.assertNotEqual(without, with_lead)
        # одинаковые снимки — одинаковые сигнатуры
        self.assertEqual(without, ical.events_signature([dict(base)]))


class TestRemovedFeatures(unittest.TestCase):
    """Импорт ICS и опрос почты удалены целиком, а не спрятаны."""

    def test_import_gone_from_code(self):
        import main as main_mod
        self.assertFalse(hasattr(main_mod.App, "import_ics"))
        self.assertFalse(hasattr(texts, "BUTTON_IMPORT_ICS"))
        self.assertFalse(hasattr(texts, "ICS_FILE_TYPES"))

    def test_mail_gone_from_code(self):
        self.assertFalse(hasattr(texts, "MAIL_ENABLE"))
        self.assertFalse(hasattr(texts, "MAIL_HINT"))
        self.assertFalse(hasattr(texts, "DIAG_BUTTON"))

    def test_dead_modules_not_required(self):
        import util
        self.assertNotIn("mailfetch", util.APP_MODULES)
        self.assertNotIn("maildiag", util.APP_MODULES)
        self.assertNotIn("icswatch", util.APP_MODULES)

    def test_old_channel_events_dropped_at_startup(self):
        import main as main_mod
        import storage as storage_mod
        directory = tempfile.mkdtemp(prefix="napominalka_r15_")
        try:
            future = time.time() + 86400
            events = [
                {"uid": "i1", "title": "Импортированная", "start": future,
                 "source": "ics"},
                {"uid": "m1", "title": "Из почты", "start": future,
                 "source": "mail"},
                {"uid": "v1", "title": "Из календаря", "start": future,
                 "source": "vk"},
            ]
            storage_mod.Storage(directory).save_calendar_events(events)
            app = main_mod.App(data_dir=directory, with_lock=False)
            try:
                sources = [event.get("source")
                           for event in app.calendar_events]
                self.assertEqual(sources, ["vk"])
            finally:
                app.quit_app()
                try:
                    app.root.destroy()
                except Exception:
                    pass
        finally:
            shutil.rmtree(directory, ignore_errors=True)


class TestSettingsRestraint(unittest.TestCase):
    """Настройки говорят коротко; подробности — в справке «Где взять ссылку?»."""

    def test_settings_hints_are_brief(self):
        self.assertLessEqual(len(texts.VK_URL_HINT), 250)
        self.assertLessEqual(len(texts.VK_CRED_HINT), 400)
        self.assertIn("Где взять ссылку", texts.VK_URL_HINT)

    def test_help_is_thorough(self):
        # справка — расширенная: шаги, про пароль, про свежесть данных
        self.assertGreater(len(texts.VK_HELP_TEXT), 2000)
        for word in ("CalDAV", "Публикация календаря", "SSO",
                     "Пароли для внешних приложений", "инкогнито"):
            self.assertIn(word, texts.VK_HELP_TEXT)
        # почтового способа в справке больше нет
        self.assertNotIn("IMAP", texts.VK_HELP_TEXT)


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestRoomLinkUi(unittest.TestCase):
    """Карточка встречи: «Комната: voiceroom» — рабочая ссылка."""

    @staticmethod
    def _descendants(widget):
        out = []
        for child in widget.winfo_children():
            out.append(child)
            out.extend(TestRoomLinkUi._descendants(child))
        return out

    @staticmethod
    def _labels(widget, text):
        return [item for item in TestRoomLinkUi._descendants(widget)
                if isinstance(item, tk.Label)
                and item.cget("text") == text]

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_room_")
        import main as main_mod
        import widgets
        self.main = main_mod
        self.widgets = widgets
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

    def _show_event(self, location=None):
        app = self.app
        event = {"uid": "r1", "title": "Планёрка в Dion",
                 "start": time.time() + 2 * 3600, "end": None,
                 "all_day": False, "location": location}
        app.update_calendar_events([event], "vk")
        panel = app.panel
        panel.show()
        panel.refresh()
        app.root.update()
        return panel

    def test_room_label_and_clickable_link(self):
        panel = self._show_event("https://dion.vc/event/voiceroom")
        # подпись «Комната:» и короткое имя — в карточке
        self.assertTrue(self._labels(panel.inner, texts.CAL_ROOM_LABEL))
        links = [item for item in self._descendants(panel.inner)
                 if isinstance(item, self.widgets.LinkLabel)
                 and item.cget("text") == "voiceroom"]
        self.assertEqual(len(links), 1)
        # щелчок открывает именно комнату — в браузере по умолчанию
        with mock.patch("util.open_url") as opener:
            links[0].command()
        opener.assert_called_once_with("https://dion.vc/event/voiceroom")

    def test_event_without_room_still_shows_room_line(self):
        # строка «Комната:» есть всегда — «глаза» держатся её уровня
        panel = self._show_event("")
        self.assertTrue(self._labels(panel.inner, texts.CAL_ROOM_LABEL))
        self.assertTrue(self._labels(panel.inner, texts.CAL_ROOM_NONE))
        self.assertFalse(self._labels(
            panel.inner, texts.CAL_PLACE_LABEL.format(place="")))

    def test_plain_place_shown_as_text(self):
        panel = self._show_event("переговорная 3-12")
        # место — текстом, а строка «Комната:» рядом, как всегда
        self.assertTrue(self._labels(panel.inner, texts.CAL_ROOM_LABEL))
        self.assertTrue(self._labels(panel.inner, texts.CAL_ROOM_NONE))
        self.assertTrue(self._labels(
            panel.inner,
            texts.CAL_PLACE_LABEL.format(place="переговорная 3-12")))

    def test_other_url_is_clickable_too(self):
        panel = self._show_event("https://vtb.ru/meeting/abc")
        links = [item for item in self._descendants(panel.inner)
                 if isinstance(item, self.widgets.LinkLabel)
                 and item.cget("text") == "https://vtb.ru/meeting/abc"]
        self.assertEqual(len(links), 1)
        with mock.patch("util.open_url") as opener:
            links[0].command()
        opener.assert_called_once_with("https://vtb.ru/meeting/abc")


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestLightUpdate(unittest.TestCase):
    """Фоновая проверка без изменений не трогает список — только статус."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_light_")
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

    def test_call_on_main_bridge(self):
        # фоновый поток не зовёт Tk напрямую: результат доезжает
        # через очередь, которую главный цикл выгружает по таймеру —
        # это работает на любой сборке Tcl
        app = self.app
        box = []
        app.call_on_main(lambda: box.append(1))
        deadline = time.time() + 3
        while time.time() < deadline and not box:
            app.root.update()
        self.assertEqual(box, [1])

    def test_update_calendar_events_reports_change(self):
        app = self.app
        event = {"uid": "l1", "title": "Встреча",
                 "start": time.time() + 3600, "end": None,
                 "all_day": False}
        self.assertTrue(app.update_calendar_events([event], "vk"))
        # тот же снимок — изменений нет, calendar.json не пишется зря
        self.assertFalse(app.update_calendar_events([event], "vk"))
        # встреча ушла с сервера — это изменение
        self.assertTrue(app.update_calendar_events([], "vk"))

    def test_light_status_refresh_without_rebuild(self):
        app = self.app
        app.settings["vk_url"] = "https://caldav.corp.ru/cal/"
        app.settings["vk_enabled"] = True
        app.sync.last_sync_at = time.time()
        app.sync.last_error = ""
        panel = app.panel
        panel.show()
        app.root.update()
        before = panel.inner
        panel.refresh_cal_status()
        app.root.update()
        # лёгкое обновление не заменяет список: рамка та же
        self.assertIs(panel.inner, before)
        self.assertIn("Обновлено",
                      panel.cal_status.cget("text"))


if __name__ == "__main__":
    unittest.main()
