# -*- coding: utf-8 -*-
"""Тесты расчёта времени напоминаний: «30 мин», «2 часа», «Завтра» (+24 часа),
«Период:» (календарь), «В течении:» (дни — срок с ежедневными повторами)."""
import datetime as dt
import os
import sys
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

import scheduler  # noqa: E402
import util  # noqa: E402

MSK = dt.timezone(dt.timedelta(hours=3))


class TestScheduler(unittest.TestCase):
    """Метки времени: «Завтра» — ровно 24 часа с момента нажатия."""

    def setUp(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_chip_deltas(self):
        now = 1000.0
        self.assertEqual(scheduler.chip_remind_at("30m", now), now + 1800)
        self.assertEqual(scheduler.chip_remind_at("2h", now), now + 7200)

    def test_tomorrow_is_exactly_24_hours(self):
        # «Завтра» — НЕ «следующий день в девять утра», а ровно сутки
        # с момента переноса: перенесли в 23:30 — напомнит завтра
        # в 23:30, перенесли в 08:00 — завтра в 08:00
        for hour, minute in ((23, 30), (8, 0), (14, 7)):
            base = dt.datetime(2026, 12, 15, hour, minute, tzinfo=MSK)
            moment = scheduler.chip_remind_at("tomorrow", base.timestamp())
            expected = dt.datetime(2026, 12, 16, hour, minute, tzinfo=MSK)
            self.assertEqual(dt.datetime.fromtimestamp(moment, MSK), expected)

    def test_tomorrow_does_not_depend_on_zone(self):
        # отсчёт честный — от момента, а не от календарной границы дня,
        # поэтому пояс компьютера на «Завтра» не влияет
        util.set_display_zone(10 * 60)
        now = 1000.0
        self.assertEqual(scheduler.chip_remind_at("tomorrow", now),
                         now + scheduler.TOMORROW_SEC)

    def test_numeric_key_is_used_as_is(self):
        # метка, выбранная в календаре «Периода» или рассчитанная
        # счётчиком «В течении», проходит в задачу без пересчёта
        now = time.time()
        stamp = now + 12345
        self.assertEqual(scheduler.chip_remind_at(stamp, now), stamp)
        self.assertEqual(scheduler.chip_remind_at(stamp + 1, now),
                         stamp + 1)

    def test_unknown_key_raises(self):
        with self.assertRaises(ValueError):
            scheduler.chip_remind_at("5m", 1000.0)


class TestPeriodAndWithin(unittest.TestCase):
    """«Период:» — точная дата и время; «В течении:» — число дней."""

    def setUp(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_period_wall_time_by_zone(self):
        now = dt.datetime(2026, 12, 29, 10, 0, tzinfo=MSK).timestamp()
        moment = scheduler.period_remind_at(
            dt.datetime(2026, 12, 30, 14, 30), now)
        self.assertEqual(dt.datetime.fromtimestamp(moment, MSK),
                         dt.datetime(2026, 12, 30, 14, 30, tzinfo=MSK))
        # Самара (UTC+4): сотрудник выбирает 14:30 СВОЕГО времени
        util.set_display_zone(4 * 60)
        moment = scheduler.period_remind_at(
            dt.datetime(2026, 12, 30, 14, 30), now)
        samara = dt.timezone(dt.timedelta(hours=4))
        self.assertEqual(dt.datetime.fromtimestamp(moment, samara),
                         dt.datetime(2026, 12, 30, 14, 30, tzinfo=samara))

    def test_period_in_past_is_clamped_to_now(self):
        now = dt.datetime(2026, 12, 29, 10, 0, tzinfo=MSK).timestamp()
        moment = scheduler.period_remind_at(
            dt.datetime(2026, 12, 28, 9, 0), now)
        self.assertEqual(moment, now)

    def test_within_days_span_starts_tomorrow(self):
        # первое упоминание «В течении» — ЗАВТРА, час в час: в день
        # создания напоминание не всплывает
        now = 1000.0
        first, end = scheduler.within_days_span(3, now)
        self.assertEqual(first, now + 86400)

    def test_within_days_span_end_is_last_day_inclusive(self):
        # конец срока — стенной день (сегодня + N дней) до 23:59:59:
        # «в течении 6 дней» — шесть дней упоминаний, последнее —
        # в день окончания срока включительно
        base = dt.datetime(2026, 12, 30, 18, 10, tzinfo=MSK)
        now = base.timestamp()
        for days in (1, 6, 30, 99):
            first, end = scheduler.within_days_span(days, now)
            last_day = dt.datetime(2026, 12, 30, 0, 0, tzinfo=MSK) \
                + dt.timedelta(days=days)
            expected_end = last_day.replace(hour=23, minute=59, second=59)
            self.assertEqual(dt.datetime.fromtimestamp(end, MSK),
                             expected_end)
            self.assertGreaterEqual(end, first)
            # последнее ежедневное упоминание влезает в срок
            self.assertGreaterEqual(end, first + (days - 1) * 86400)

    def test_within_days_span_at_midnight_edge(self):
        # срок, заведённый за минуту до полуночи: первое упоминание —
        # завтра (уже другой стенной день), конец — день+N 23:59:59
        base = dt.datetime(2026, 12, 30, 23, 59, tzinfo=MSK)
        now = base.timestamp()
        first, end = scheduler.within_days_span(1, now)
        self.assertEqual(first, now + 86400)
        expected_end = dt.datetime(2026, 12, 31, 23, 59, 59,
                                   tzinfo=MSK)
        self.assertEqual(dt.datetime.fromtimestamp(end, MSK), expected_end)
        self.assertGreaterEqual(end, first)

    def test_within_days_span_is_clamped(self):
        now = 1000.0
        # одно понятное число: 0 и перебор уводятся в разумные границы,
        # мусор трактуется как один день
        first0, end0 = scheduler.within_days_span(0, now)
        first1, end1 = scheduler.within_days_span(1, now)
        self.assertEqual((first0, end0), (first1, end1))
        first500, end500 = scheduler.within_days_span(500, now)
        first99, end99 = scheduler.within_days_span(99, now)
        self.assertEqual((first500, end500), (first99, end99))
        first_junk, _end = scheduler.within_days_span("мусор", now)
        self.assertEqual(first_junk, now + 86400)

    def test_next_span_remind_at_daily_chain(self):
        # сработавшее упоминание переставляется на сутки вперёд, пока
        # внутри срока; пропущенные дни проскакиваются разом
        now = 1000.0
        end = now + 6 * 86400
        self.assertEqual(
            scheduler.next_span_remind_at(now - 10, end, now),
            now - 10 + 86400)
        # компьютер «выключали» трое суток — следующее упоминание
        # не в прошлом, а ближайшее будущее
        self.assertEqual(
            scheduler.next_span_remind_at(now - 3 * 86400, end, now),
            now - 3 * 86400 + 4 * 86400)
        # срок закончился — повторов больше нет
        self.assertIsNone(
            scheduler.next_span_remind_at(now - 86400, now - 3600, now))
        # без срока перестановка не нужна вовсе
        self.assertIsNone(scheduler.next_span_remind_at(now - 10, None, now))


class TestPcZone(unittest.TestCase):
    """Пояс показа берётся по часам компьютера — всегда."""

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_pc_offset_is_minutes_from_utc(self):
        value = util.pc_zone_offset_min()
        self.assertIsInstance(value, int)
        self.assertTrue(-12 * 60 <= value <= 14 * 60)

    def test_zone_label_shows_utc_and_msk_shift(self):
        util.set_display_zone(3 * 60)
        self.assertEqual(util.pc_zone_label(), "UTC+3, МСК")
        util.set_display_zone(4 * 60)
        self.assertEqual(util.pc_zone_label(), "UTC+4, МСК+1")
        util.set_display_zone(2 * 60)
        self.assertEqual(util.pc_zone_label(), "UTC+2, МСК-1")
        util.set_display_zone(10 * 60)
        self.assertEqual(util.pc_zone_label(), "UTC+10, МСК+7")


if __name__ == "__main__":
    unittest.main()
