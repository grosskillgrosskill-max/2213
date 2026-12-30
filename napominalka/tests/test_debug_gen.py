# -*- coding: utf-8 -*-
"""Тесты генератора отладочных данных (периоды, задачи, встречи)."""
import os
import sys
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

import debug_gen  # noqa: E402


class TestParsePeriod(unittest.TestCase):

    def test_basic_formats(self):
        # единицы — только с (секунда), м (минута), д (день)
        self.assertEqual(debug_gen.parse_period("1с"), 1)
        self.assertEqual(debug_gen.parse_period("30с"), 30)
        self.assertEqual(debug_gen.parse_period("90с"), 90)
        self.assertEqual(debug_gen.parse_period("2м"), 120)
        self.assertEqual(debug_gen.parse_period("10м"), 600)
        self.assertEqual(debug_gen.parse_period("5д"), 432000)
        self.assertEqual(debug_gen.parse_period("7д"), 7 * 86400)

    def test_any_value_and_case(self):
        # число перед единицей — любое, регистр не важен
        self.assertEqual(debug_gen.parse_period("45с"), 45)
        self.assertEqual(debug_gen.parse_period("120м"), 7200)
        self.assertEqual(debug_gen.parse_period("3д"), 3 * 86400)
        self.assertEqual(debug_gen.parse_period("2М"), 120)
        self.assertEqual(debug_gen.parse_period("  2м "), 120)

    def test_other_spellings_rejected(self):
        # единица — ровно одна буква: «2мин», «5ч», «30 сек» не принимаются
        self.assertIsNone(debug_gen.parse_period("2мин"))
        self.assertIsNone(debug_gen.parse_period("5ч"))
        self.assertIsNone(debug_gen.parse_period("30 сек"))
        self.assertIsNone(debug_gen.parse_period("2минут"))
        self.assertIsNone(debug_gen.parse_period("5часов"))

    def test_bounds_and_garbage(self):
        self.assertIsNone(debug_gen.parse_period("0с"))
        self.assertIsNone(debug_gen.parse_period("0м"))
        self.assertIsNone(debug_gen.parse_period("8д"))
        self.assertIsNone(debug_gen.parse_period(""))
        self.assertIsNone(debug_gen.parse_period("abc"))
        self.assertIsNone(debug_gen.parse_period("мин"))
        self.assertIsNone(debug_gen.parse_period(None))
        # пробел внутри мусора не пропускается: «5 световых лет» — не период
        self.assertIsNone(debug_gen.parse_period("5 световых лет"))


class TestParseCount(unittest.TestCase):

    def test_valid(self):
        self.assertEqual(debug_gen.parse_count("6"), 6)
        self.assertEqual(debug_gen.parse_count("1"), 1)
        self.assertEqual(debug_gen.parse_count("99"), 99)

    def test_invalid(self):
        self.assertIsNone(debug_gen.parse_count("0"))
        self.assertIsNone(debug_gen.parse_count("100"))
        self.assertIsNone(debug_gen.parse_count("много"))
        self.assertIsNone(debug_gen.parse_count(""))

    def test_human_period(self):
        # итог говорит тем же форматом, что и ввод
        self.assertEqual(debug_gen.human_period(1), "1с")
        self.assertEqual(debug_gen.human_period(120), "2м")
        self.assertEqual(debug_gen.human_period(45), "45с")
        self.assertEqual(debug_gen.human_period(18000), "300м")
        self.assertEqual(debug_gen.human_period(432000), "5д")


class TestGeneratedData(unittest.TestCase):

    def test_make_tasks(self):
        now = time.time()
        tasks = debug_gen.make_tasks(6, 60, now=now)
        self.assertEqual(len(tasks), 6)
        for spec in tasks:
            self.assertTrue(spec["text"].endswith("."))
            # описание собрано из трёх фраз: «Первая, вторая и третья.»
            self.assertIn(", ", spec["text"])
            self.assertIn(" и ", spec["text"])
            self.assertIn(spec["priority"], ("low", "medium", "high"))
            self.assertEqual(spec["remind_at"], now + 60)
            self.assertIsInstance(spec["tags"], list)

    def test_make_meetings_equal_intervals(self):
        now = time.time()
        events = debug_gen.make_meetings(3, 120, now=now)
        self.assertEqual(len(events), 3)
        # встречи возникают через равные промежутки: +1 период, +2, +3
        self.assertAlmostEqual(events[0]["start"], now + 120, delta=1)
        self.assertAlmostEqual(events[1]["start"], now + 240, delta=1)
        self.assertAlmostEqual(events[2]["start"], now + 360, delta=1)
        uids = set()
        for event in events:
            self.assertGreater(event["end"], event["start"])
            self.assertEqual(event["source"], "debug")
            self.assertFalse(event["notified"])
            uids.add(event["uid"])
        self.assertEqual(len(uids), 3)


if __name__ == "__main__":
    unittest.main()
