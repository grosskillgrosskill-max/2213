# -*- coding: utf-8 -*-
"""Тесты перспектив вкладки «Календарь»: сегодня, завтра, календарная неделя."""
import os
import sys
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

import ical  # noqa: E402
import util  # noqa: E402

DAY = 86400


class TestViews(unittest.TestCase):

    def setUp(self):
        # фиксированный «сегодня»: 15:00 пятницы — якорь привязан
        # к конкретному дню недели, от него считается календарная
        # неделя (дальше первой субботы ничего не видно)
        util.set_display_zone(util.MSK_OFFSET_MIN)
        self.now = ical.day_start(1799999999) + 15 * 3600
        self.today = ical.day_start(self.now)
        self.events = [
            {"uid": "past", "title": "утренняя", "start": self.today + 3600},
            {"uid": "today", "title": "вечерняя",
             "start": self.today + 20 * 3600},
            {"uid": "tomorrow", "title": "завтрашняя",
             "start": self.today + DAY + 11 * 3600},
            {"uid": "day6", "title": "край недели",
             "start": self.today + 6 * DAY + 9 * 3600},
            {"uid": "day8", "title": "за неделю",
             "start": self.today + 8 * DAY + 9 * 3600},
            {"uid": "day30", "title": "край месяца",
             "start": self.today + 30 * DAY + 9 * 3600},
            {"uid": "day31", "title": "за месяц",
             "start": self.today + 31 * DAY + 9 * 3600},
        ]

    def uids(self, view):
        return [event["uid"] for event
                in ical.events_in_view(self.events, view, now=self.now)]

    def test_today_shows_whole_day(self):
        self.assertEqual(self.uids("today"), ["past", "today"])

    def test_tomorrow(self):
        self.assertEqual(self.uids("tomorrow"), ["tomorrow"])

    def test_week(self):
        # «неделя» — КАЛЕНДАРНАЯ: от пятницы видно только до
        # воскресенья; встречи следующей недели не попадают
        self.assertEqual(self.uids("week"), ["past", "today", "tomorrow"])

    def test_month_view_removed_shows_today(self):
        # месячной перспективы больше нет: неизвестное имя тихо
        # показывает «сегодня» — приложение не падает
        self.assertEqual(self.uids("month"), ["past", "today"])

    def test_sorted_by_start(self):
        shuffled = list(reversed(self.events))
        out = ical.events_in_view(shuffled, "month", now=self.now)
        starts = [event["start"] for event in out]
        self.assertEqual(starts, sorted(starts))

    def test_view_range(self):
        lo, hi = ical.view_range("week", now=self.now)
        self.assertEqual(lo, self.today)
        # календарная неделя от пятницы — три дня: до полуночи
        # после воскресенья
        self.assertEqual(hi, self.today + 3 * DAY)
        self.assertEqual(hi, ical.week_end(self.now))
        lo, hi = ical.view_range("tomorrow", now=self.now)
        self.assertEqual(lo, self.today + DAY)
        self.assertEqual(hi, self.today + 2 * DAY)
        # неизвестная перспектива не роняет приложение — показывается «сегодня»
        lo, hi = ical.view_range("year", now=self.now)
        self.assertEqual(hi, self.today + DAY)

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)


if __name__ == "__main__":
    unittest.main()
