# -*- coding: utf-8 -*-
"""Тесты настроек и вспомогательных функций."""
import os
import sys
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

import settings
import util


class TestSettings(unittest.TestCase):

    def test_defaults_complete(self):
        sanitized = settings.sanitize(None)
        self.assertEqual(sanitized, settings.DEFAULTS)
        for key in settings.DEFAULTS:
            self.assertIn(key, sanitized)

    def test_invalid_side_repaired(self):
        sanitized = settings.sanitize({"panel_side": "top"})
        self.assertEqual(sanitized["panel_side"], "right")

    def test_width_clamped(self):
        self.assertEqual(settings.sanitize({"panel_width": 10})["panel_width"],
                         settings.PANEL_WIDTH_MIN)
        self.assertEqual(settings.sanitize({"panel_width": 9999})["panel_width"],
                         settings.PANEL_WIDTH_MAX)

    def test_brow_height_clamped(self):
        self.assertEqual(settings.sanitize({"brow_height": 5})["brow_height"],
                         settings.BROW_HEIGHT_MIN)
        self.assertEqual(settings.sanitize({"brow_height": 9999})["brow_height"],
                         settings.BROW_HEIGHT_MAX)

    def test_last_n_whitelisted(self):
        self.assertEqual(settings.sanitize({"last_n": 7})["last_n"], 0)
        self.assertEqual(settings.sanitize({"last_n": "20"})["last_n"], 20)
        self.assertEqual(settings.sanitize({"last_n": None})["last_n"], 0)

    def test_types_cast(self):
        sanitized = settings.sanitize({"filter_low": 0, "show_overdue": 1,
                                       "notify_sound": None})
        self.assertIs(sanitized["filter_low"], False)
        self.assertIs(sanitized["show_overdue"], True)
        self.assertEqual(sanitized["notify_sound"], "")

    def test_unknown_keys_dropped(self):
        sanitized = settings.sanitize({"hack": True})
        self.assertNotIn("hack", sanitized)

    def test_vk_defaults(self):
        sanitized = settings.sanitize(None)
        self.assertFalse(sanitized["vk_enabled"])
        self.assertEqual(sanitized["vk_url"], "")
        self.assertEqual(sanitized["vk_login"], "")
        self.assertEqual(sanitized["vk_password"], "")
        self.assertEqual(sanitized["vk_poll_min"], 5)

    def test_vk_values_sanitized(self):
        sanitized = settings.sanitize({"vk_enabled": "yes", "vk_url": None,
                                       "vk_login": " ivanov ",
                                       "vk_poll_min": 999})
        self.assertIs(sanitized["vk_enabled"], True)
        self.assertEqual(sanitized["vk_url"], "")
        self.assertEqual(sanitized["vk_login"], "ivanov")
        self.assertEqual(sanitized["vk_poll_min"], settings.VK_POLL_MAX)
        self.assertEqual(
            settings.sanitize({"vk_poll_min": 0})["vk_poll_min"],
            settings.VK_POLL_MIN)

    def test_shortcut_flag_default_and_kept(self):
        # внутренний флаг «ярлык уже создан» живёт в настройках,
        # но в окне настроек его нет
        self.assertFalse(settings.DEFAULTS["shortcut_done"])
        self.assertIs(settings.sanitize(
            {"shortcut_done": True})["shortcut_done"], True)
        self.assertIs(settings.sanitize(
            {"shortcut_done": 0})["shortcut_done"], False)


class TestUtil(unittest.TestCase):

    def setUp(self):
        # «наивные» метки времени в этих тестах читаются по часам машины —
        # и программа при запуске берёт пояс с тех же часов, поэтому
        # подводим пояс показа под локальный: тест верен в любой среде
        util.set_display_zone(util.pc_zone_offset_min())

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_plural(self):
        self.assertEqual(util.plural(1, "задача", "задачи", "задач"), "задача")
        self.assertEqual(util.plural(2, "задача", "задачи", "задач"), "задачи")
        self.assertEqual(util.plural(5, "задача", "задачи", "задач"), "задач")
        self.assertEqual(util.plural(11, "раз", "раза", "раз"), "раз")
        self.assertEqual(util.plural(21, "раз", "раза", "раз"), "раз")
        self.assertEqual(util.plural(24, "раз", "раза", "раз"), "раза")

    def test_human_day_time(self):
        base = __import__("datetime").datetime(2026, 12, 15, 14, 32)
        now = base.timestamp()
        self.assertEqual(util.human_day_time(now, now), "сегодня в 14:32")
        yesterday = now - 86400
        self.assertEqual(util.human_day_time(yesterday, now), "вчера в 14:32")
        long_ago = __import__("datetime").datetime(2026, 11, 5, 9, 0).timestamp()
        self.assertEqual(util.human_day_time(long_ago, now),
                         "5 ноября, 09:00")
        other_year = __import__("datetime").datetime(2025, 11, 5, 9, 0).timestamp()
        self.assertEqual(util.human_day_time(other_year, now),
                         "5 ноября 2025 г., 09:00")

    def test_remind_when(self):
        import datetime as dt
        now = dt.datetime(2026, 12, 15, 18, 0).timestamp()
        self.assertEqual(util.remind_when(dt.datetime(2026, 12, 15, 20, 0).timestamp(), now),
                         "в 20:00")
        self.assertEqual(util.remind_when(dt.datetime(2026, 12, 16, 9, 0).timestamp(), now),
                         "завтра в 09:00")
        self.assertEqual(util.remind_when(dt.datetime(2026, 12, 20, 9, 5).timestamp(), now),
                         "20 декабря, 09:05")

    def test_single_instance_lock(self):
        first = util.SingleInstance(port=50791)
        self.assertTrue(first.ok)
        second = util.SingleInstance(port=50791)
        self.assertFalse(second.ok)
        first.release()
        third = util.SingleInstance(port=50791)
        self.assertTrue(third.ok)
        third.release()

    def test_secret_roundtrip_off_windows(self):
        if os.name == "nt":
            self.skipTest("на Windows используется DPAPI — проверяется вручную")
        import shutil
        import tempfile
        tmp = tempfile.mkdtemp(prefix="napominalka_settings_secret_")
        util.set_secret_key_dir(tmp)      # ключ шифрования — в отдельной папке
        try:
            marked = util.protect_secret("пароль-123")
            # открытый текст больше не хранится: запись помечена и зашифрована
            self.assertTrue(marked.startswith("key:"), marked[:10])
            self.assertTrue(util.secret_is_protected(marked))
            self.assertEqual(util.unprotect_secret(marked), "пароль-123")
            self.assertEqual(util.protect_secret(""), "")
            self.assertEqual(util.unprotect_secret(""), "")
            # записи старых версий читаются как есть — переезд на
            # шифрование без повторного ввода пароля
            self.assertEqual(util.unprotect_secret("plain:пароль-123"),
                             "пароль-123")
            self.assertEqual(util.unprotect_secret("без-метки"), "без-метки")
        finally:
            util.set_secret_key_dir(None)
            shutil.rmtree(tmp, ignore_errors=True)

    def test_click_watcher_quiet_off_windows(self):
        watcher = util.ClickWatcher()
        self.assertFalse(watcher.click_since_last_check())
        self.assertFalse(watcher.click_since_last_check())


if __name__ == "__main__":
    unittest.main()
