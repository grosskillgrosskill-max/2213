# -*- coding: utf-8 -*-
"""Тесты парсера ICS-встреч."""
import os
import sys
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

import ical

SAMPLE = """BEGIN:VCALENDAR
PRODID:-//VK Mail//Calendar//RU
VERSION:2.0
BEGIN:VEVENT
UID:meet-1@vk
SUMMARY:Планёрка с командой
DTSTART:20300915T100000
DTEND:20300915T110000
LOCATION:Переговорная 3
END:VEVENT
BEGIN:VEVENT
UID:meet-2@vk
SUMMARY:Отменённая встреча
DTSTART:20300915T120000
STATUS:CANCELLED
END:VEVENT
BEGIN:VEVENT
UID:meet-3@vk
SUMMARY:Уже прошедшая встреча
DTSTART:20200101T090000
END:VEVENT
BEGIN:VEVENT
UID:meet-4@vk
SUMMARY:Свернутая в одну строку\\nдлинная встреча
DTSTART:20300916
DTEND:20300917
END:VEVENT
END:VCALENDAR
"""


class TestIcs(unittest.TestCase):

    def setUp(self):
        import datetime as _dt
        self.now = _dt.datetime(2026, 1, 1).timestamp()

    def test_parse_basic_event(self):
        events = ical.parse_events(SAMPLE, now=self.now)
        self.assertEqual(len(events), 2)
        first = events[0]
        self.assertEqual(first["title"], "Планёрка с командой")
        self.assertEqual(first["uid"], "meet-1@vk")
        self.assertEqual(first["all_day"], False)
        self.assertGreater(first["start"], self.now)
        self.assertEqual(first["end"] - first["start"], 3600)

    def test_cancelled_and_past_skipped(self):
        events = ical.parse_events(SAMPLE, now=self.now)
        uids = [event["uid"] for event in events]
        self.assertNotIn("meet-2@vk", uids)
        self.assertNotIn("meet-3@vk", uids)

    def test_folded_lines_and_all_day(self):
        events = {event["uid"]: event for event
                  in ical.parse_events(SAMPLE, now=self.now)}
        day = events["meet-4@vk"]
        self.assertEqual(day["title"],
                         "Свернутая в одну строку длинная встреча")
        self.assertTrue(day["all_day"])

    def test_utc_and_tzid_formats(self):
        text = ("BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:UTC встреча\n"
                "DTSTART:20300915T070000Z\nEND:VEVENT\nEND:VCALENDAR\n")
        events = ical.parse_events(text, now=self.now)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["all_day"], False)

    def test_load_file_encoding(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".ics",
                                         encoding="utf-8",
                                         delete=False) as handle:
            handle.write(SAMPLE)
            path = handle.name
        try:
            events = ical.load_file(path, now=self.now)
            self.assertEqual(len(events), 2)
        finally:
            os.unlink(path)

    def test_empty_and_broken_input(self):
        self.assertEqual(ical.parse_events("", now=self.now), [])
        self.assertEqual(ical.parse_events("BEGIN:VEVENT\nSUMMARY:x\n",
                                          now=self.now), [])
        self.assertEqual(ical.parse_events("мусор без структуры",
                                          now=self.now), [])


class TestCalendarCache(unittest.TestCase):
    """Кэш встреч: полный день на виду, настройки напоминаний живучи."""

    def _day_at(self, offset_days, hour=10):
        import datetime as _dt
        base = _dt.datetime.combine(
            _dt.date.fromtimestamp(time.time()) +
            _dt.timedelta(days=offset_days), _dt.time(hour, 0))
        return base.timestamp()

    def test_today_past_event_stays_in_cache(self):
        # утренняя встреча остаётся в расписании до конца дня,
        # даже когда полдень давно прошёл
        now = self._day_at(0, 14)
        morning = self._day_at(0, 9)
        fresh = [{"uid": "e1", "title": "Утренняя планёрка",
                  "start": morning, "end": None, "all_day": False}]
        merged = ical.merge_events([], fresh, "vk", now=now)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["title"], "Утренняя планёрка")

    def test_yesterday_dropped_on_refresh(self):
        now = self._day_at(0, 14)
        yesterday = self._day_at(-1, 9)
        stored = [{"uid": "e0", "title": "Вчерашняя", "start": yesterday,
                   "end": None, "all_day": False, "source": "ics"}]
        fresh = [{"uid": "e1", "title": "Сегодняшняя",
                  "start": self._day_at(0, 18), "end": None,
                  "all_day": False}]
        merged = ical.merge_events(stored, fresh, "vk", now=now)
        self.assertEqual([event["uid"] for event in merged], ["e1"])

    def test_lead_min_survives_resync(self):
        # пользователь выбрал «30 мин» в карточке — опрос сервера
        # не должен это стирать
        now = self._day_at(0, 12)
        stored = [{"uid": "e1", "title": "Планёрка",
                   "start": self._day_at(0, 15), "end": None,
                   "all_day": False, "source": "vk",
                   "lead_min": 30, "notified": False}]
        fresh = [{"uid": "e1", "title": "Планёрка",
                  "start": self._day_at(0, 15), "end": None,
                  "all_day": False}]
        merged = ical.merge_events(stored, fresh, "vk", now=now)
        self.assertEqual(merged[0]["lead_min"], 30)

    def test_moved_event_resets_notification(self):
        # организатор перенёс встречу — напомним заново к новому времени
        now = self._day_at(0, 12)
        stored = [{"uid": "e1", "title": "Планёрка",
                   "start": self._day_at(0, 13), "end": None,
                   "all_day": False, "source": "vk",
                   "lead_min": 5, "notified": True}]
        fresh = [{"uid": "e1", "title": "Планёрка",
                  "start": self._day_at(1, 13), "end": None,
                  "all_day": False}]
        merged = ical.merge_events(stored, fresh, "vk", now=now)
        self.assertEqual(merged[0]["lead_min"], 5)
        self.assertFalse(merged[0]["notified"])

    def test_event_lead_and_remind_at(self):
        event = {"uid": "e1", "start": self._day_at(0, 15)}
        # время напоминания ЕДИНО для всех встреч и приходит только
        # из параметров: прежние покомпонентные выборы (lead_min)
        # больше не действуют — встреча с чужим lead_min берёт
        # значение параметров, как и все остальные
        self.assertEqual(ical.event_lead(event, 5), 5)
        self.assertEqual(ical.event_lead({**event, "lead_min": 30}, 5), 5)
        self.assertEqual(ical.event_lead(event, 18), 18)
        # «Не напоминать» (lead_min=0) больше не выключает напоминание
        self.assertEqual(ical.event_remind_at({**event, "lead_min": 0}, 5),
                         event["start"] - 5 * 60)
        self.assertEqual(ical.event_remind_at(event, 5),
                         event["start"] - 5 * 60)
        self.assertEqual(ical.event_remind_at(event, 18),
                         event["start"] - 18 * 60)

    def test_due_events_fire_within_window(self):
        now = self._day_at(0, 14)
        soon = {"uid": "e1", "title": "Скоро", "start": now + 10 * 60,
                "notified": False}
        later = {"uid": "e2", "title": "Позже", "start": now + 3600,
                 "notified": False}
        lead = 15
        due, expired = ical.due_events([soon, later], lead, now=now)
        self.assertEqual([event["uid"] for event in due], ["e1"])
        self.assertFalse(expired)

    def test_due_events_skip_expired_silently(self):
        # встреча давно началась и кончилась — тихо погасить,
        # не будить пользователя прошлым
        now = self._day_at(0, 18)
        stale = {"uid": "e1", "title": "Утром", "start": self._day_at(0, 9),
                 "end": self._day_at(0, 10), "notified": False}
        due, expired = ical.due_events([stale], 5, now=now)
        self.assertEqual(due, [])
        self.assertTrue(expired)
        self.assertTrue(stale["notified"])

    def test_due_events_ignore_legacy_no_reminder(self):
        now = self._day_at(0, 14)
        off = {"uid": "e1", "title": "Прежнее «Не напоминать»",
               "start": now + 60, "lead_min": 0, "notified": False}
        due, expired = ical.due_events([off], 5, now=now)
        # «Не напоминать» больше не существует: время напоминания едино
        # и приходит из параметров — такая встреча напоминает, как все
        self.assertEqual([e["uid"] for e in due], ["e1"])
        self.assertFalse(expired)
        self.assertFalse(off["notified"])

    def test_new_event_count(self):
        stored = [{"uid": "u1", "title": "Была", "start": 1}]
        fresh = [{"uid": "u1", "title": "Была", "start": 1},
                 {"uid": "u2", "title": "Новая", "start": 2}]
        self.assertEqual(ical.new_event_count(stored, fresh), 1)


class TestRecurringAndZones(unittest.TestCase):
    """Повторяющиеся встречи (RRULE) и честное время (UTC, TZID).

    «Сегодня» в фиксстуре — понедельник 2026-01-05: календарная
    неделя (горизонт раскрытия повторов) тянется до полуночи
    12 января, так что ожидания не зависят от даты запуска тестов.
    """

    def setUp(self):
        import datetime as _dt
        self.now = _dt.datetime(2026, 1, 5).timestamp()

    def _at(self, day, hour=10, minute=0):
        import datetime as _dt
        return _dt.datetime(2026, 1, day, hour, minute).timestamp()

    def _ics(self, body):
        return ("BEGIN:VCALENDAR\nBEGIN:VEVENT\n" + body +
                "\nEND:VEVENT\nEND:VCALENDAR\n")

    def test_weekly_byday_with_count(self):
        text = self._ics("UID:standup@vk\nSUMMARY:Стендап\n"
                         "DTSTART:20260105T100000\nDTEND:20260105T103000\n"
                         "RRULE:FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4")
        events = ical.parse_events(text, now=self.now)
        # горизонт — неделя: из четырёх вхождений правила видны
        # только понедельник и среда этой недели
        self.assertEqual([event["start"] for event in events],
                         [self._at(5), self._at(7)])
        # длительность пережила раскрытие повтора
        self.assertTrue(all(event["end"] - event["start"] == 1800
                            for event in events))
        # у каждого вхождения свой ключ повтора — напоминания независимы
        self.assertEqual(len({event["uid"] for event in events}), 2)
        self.assertTrue(all(event["uid"].startswith("standup@vk#")
                            for event in events))

    def test_daily_interval_until(self):
        text = self._ics("UID:gym@vk\nSUMMARY:Зарядка\n"
                         "DTSTART:20260105T090000\n"
                         "RRULE:FREQ=DAILY;INTERVAL=2;UNTIL=20260111")
        events = ical.parse_events(text, now=self.now)
        self.assertEqual([event["start"] for event in events],
                         [self._at(5, 9), self._at(7, 9), self._at(9, 9),
                          self._at(11, 9)])

    def test_rule_stops_at_week_boundary(self):
        # горизонт — календарная неделя: в понедельник недельный
        # повтор даёт одно вхождение; понедельник следующей недели
        # (ровно на границе) не приезжает — его час придёт с новой
        # неделей
        text = self._ics("UID:weekly@vk\nSUMMARY:Недельный созвон\n"
                         "DTSTART:20260105T100000\n"
                         "RRULE:FREQ=WEEKLY;COUNT=2")
        events = ical.parse_events(text, now=self.now)
        self.assertEqual([event["start"] for event in events],
                         [self._at(5)])

    def test_monthly_rule_within_horizon(self):
        text = self._ics("UID:report@vk\nSUMMARY:Отчёт\n"
                         "DTSTART:20260105T120000\n"
                         "RRULE:FREQ=MONTHLY;COUNT=3")
        events = ical.parse_events(text, now=self.now)
        # горизонт — неделя: из трёх месячных вхождений видно первое
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["start"], self._at(5, 12))

    def test_yearly_rule_one_within_horizon(self):
        text = self._ics("UID:year@vk\nSUMMARY:Годовая\n"
                         "DTSTART:20260106T120000\nRRULE:FREQ=YEARLY")
        events = ical.parse_events(text, now=self.now)
        self.assertEqual(len(events), 1)

    def test_all_day_weekly_rule(self):
        text = self._ics("UID:vac@vk\nSUMMARY:Дежурство\n"
                         "DTSTART;VALUE=DATE:20260105\n"
                         "DTEND;VALUE=DATE:20260106\n"
                         "RRULE:FREQ=DAILY;COUNT=3")
        events = ical.parse_events(text, now=self.now)
        self.assertEqual(len(events), 3)
        self.assertTrue(all(event["all_day"] for event in events))
        # дневной шаг раскрытия — ровно сутки между вхождениями
        self.assertEqual(events[1]["start"], events[0]["start"] + 86400)
        self.assertEqual(events[2]["start"], events[1]["start"] + 86400)

    def test_recurrence_id_moves_occurrence(self):
        series = ("UID:call@vk\nSUMMARY:Созвон\n"
                  "DTSTART:20260105T110000\n"
                  "RRULE:FREQ=DAILY;COUNT=4")
        moved = ("UID:call@vk\nSUMMARY:Созвон (перенесён)\n"
                 "RECURRENCE-ID:20260107T110000\n"
                 "DTSTART:20260107T180000")
        events = ical.parse_events(
            self._ics(series) + self._ics(moved), now=self.now)
        # серия из четырёх вхождений: 7-е перенесено — вместо 11:00 теперь 18:00
        self.assertEqual(len(events), 4)
        self.assertNotIn(self._at(7, 11), [e["start"] for e in events])
        by_start = {event["start"]: event for event in events}
        self.assertIn(self._at(7, 18), by_start)
        self.assertEqual(by_start[self._at(7, 18)]["title"],
                         "Созвон (перенесён)")

    def test_recurrence_id_cancels_occurrence(self):
        series = ("UID:daily@vk\nSUMMARY:Пятиминутка\n"
                  "DTSTART:20260105T110000\n"
                  "RRULE:FREQ=DAILY;COUNT=4")
        cancelled = ("UID:daily@vk\nSUMMARY:Пятиминутка\n"
                     "RECURRENCE-ID:20260106T110000\n"
                     "DTSTART:20260106T110000\nSTATUS:CANCELLED")
        events = ical.parse_events(
            self._ics(series) + self._ics(cancelled), now=self.now)
        # отменённое вхождение исчезает целиком, остальные на месте
        starts = [event["start"] for event in events]
        self.assertEqual(len(events), 3)
        self.assertNotIn(self._at(6, 11), starts)

    def test_utc_time_is_really_utc(self):
        import datetime as _dt
        text = self._ics("UID:utc@vk\nSUMMARY:UTC-встреча\n"
                         "DTSTART:20260107T070000Z")
        events = ical.parse_events(text, now=self.now)
        expected = _dt.datetime(2026, 1, 7, 7,
                                tzinfo=_dt.timezone.utc).timestamp()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["start"], expected)

    def test_tzid_zone_applied(self):
        try:
            import zoneinfo
            zone = zoneinfo.ZoneInfo("Europe/Moscow")
        except Exception:
            self.skipTest("нет базы часовых поясов — время считается местным")
        import datetime as _dt
        text = self._ics("UID:msk@vk\nSUMMARY:Московская встреча\n"
                         "DTSTART;TZID=Europe/Moscow:20260107T100000")
        events = ical.parse_events(text, now=self.now)
        expected = _dt.datetime(2026, 1, 7, 10,
                                tzinfo=zone).timestamp()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["start"], expected)

    def test_rule_with_unsupported_freq_falls_back(self):
        # нераспознанное правило не ломает встречу: остаётся первая дата
        text = self._ics("UID:weird@vk\nSUMMARY:Сложный повтор\n"
                         "DTSTART:20260105T100000\n"
                         "RRULE:FREQ=MONTHLY;BYDAY=-1SU")
        events = ical.parse_events(text, now=self.now)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["start"], self._at(5))


if __name__ == "__main__":
    unittest.main()
