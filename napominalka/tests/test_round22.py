# -*- coding: utf-8 -*-
"""Тесты показа времени по часовому поясу.

Раунд 22 просил выбор города в настройках; раунд 24 сменил правило:
программа ВСЕГДА ориентируется на установленное время компьютера —
пояс перечитывается при каждом обновлении календаря, сотрудник
в Самаре с местными часами видит московскую встречу в 10:00,
а при московских часах ПК программа живёт по Москве, где бы
сотрудник ни находился. Тесты показа по поясу остаются: пояс
в приложение подставляет теперь сам компьютер.
"""
import datetime as dt
import os
import shutil
import sys
import tempfile
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

import ical  # noqa: E402
import settings as settings_mod  # noqa: E402
import util  # noqa: E402

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))

MSK = dt.timezone(dt.timedelta(hours=3))
KHABAROVSK = dt.timezone(dt.timedelta(hours=10))


def _event(uid, title, start, end=None, **extra):
    record = {"uid": uid, "title": title, "start": start,
              "end": end, "all_day": False, "location": "",
              "room": "", "source": "vk", "lead_min": None,
              "notified": False, "start_notified": False}
    record.update(extra)
    return record


class TestPcZone(unittest.TestCase):
    """Пояс показа берётся по часам компьютера, а не из настроек."""

    def setUp(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_pc_offset_read_from_system_clock(self):
        value = util.pc_zone_offset_min()
        self.assertIsInstance(value, int)
        self.assertTrue(-12 * 60 <= value <= 14 * 60)

    def test_zone_setting_is_gone_from_settings(self):
        # ручной выбор города убран: параметра в настройках больше нет
        self.assertNotIn("tz_utc_offset", settings_mod.DEFAULTS)
        self.assertFalse(hasattr(settings_mod, "TZ_ZONES"))

    def test_pc_zone_label_is_signed_relative_to_msk(self):
        util.set_display_zone(3 * 60)
        self.assertEqual(util.pc_zone_label(), "UTC+3, МСК")
        util.set_display_zone(2 * 60)
        self.assertEqual(util.pc_zone_label(), "UTC+2, МСК-1")
        util.set_display_zone(10 * 60)
        self.assertEqual(util.pc_zone_label(), "UTC+10, МСК+7")
        util.set_display_zone(12 * 60)
        self.assertEqual(util.pc_zone_label(), "UTC+12, МСК+9")


class TestZoneDisplay(unittest.TestCase):
    """Показ времени по выбранному поясу, на любых часах компьютера."""

    def setUp(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    @staticmethod
    def _msk(*args):
        return dt.datetime(*args, tzinfo=MSK).timestamp()

    def test_moscow_default_shows_moscow_wall_clock(self):
        # параметр не активирован — всегда Москва
        self.assertEqual(util.display_zone_min(), util.MSK_OFFSET_MIN)
        meeting = self._msk(2026, 12, 15, 10, 0)
        self.assertEqual(util.time_range(meeting), "10:00")

    def test_khabarovsk_meeting_shows_local_time(self):
        # встреча назначена по Москве (UTC+3); в Хабаровске (UTC+10)
        # она видна на 7 часов позже
        util.set_display_zone(10 * 60)
        meeting = self._msk(2026, 12, 15, 10, 0)
        self.assertEqual(util.time_range(meeting), "17:00")
        self.assertEqual(util.human_day(meeting, meeting - 60),
                         "Сегодня")
        self.assertEqual(util.remind_when(meeting, meeting - 60), "в 17:00")

    def test_day_key_follows_zone(self):
        util.set_display_zone(10 * 60)
        late = self._msk(2026, 12, 15, 23, 30)     # 06:30 16-го по месту
        early = self._msk(2026, 12, 16, 3, 0)      # 10:00 16-го по месту
        self.assertEqual(util.day_key(late), util.day_key(early))

    def test_day_start_is_zone_midnight(self):
        # полночь выбранного пояса: момент, когда там 00:00
        util.set_display_zone(10 * 60)
        now = self._msk(2026, 12, 15, 12, 0)       # 19:00 по Хабаровску
        midnight = ical.day_start(now)
        local = dt.datetime.fromtimestamp(midnight, KHABAROVSK)
        self.assertEqual((local.hour, local.minute, local.second),
                         (0, 0, 0))
        self.assertLessEqual(midnight, now)
        self.assertLess(now, midnight + 86400)

    def test_zone_stamp_matches_local_time(self):
        # метки статусов и журнала — по выбранному поясу
        util.set_display_zone(10 * 60)
        moment = self._msk(2026, 12, 15, 9, 41)
        self.assertEqual(util.zone_stamp("%d.%m.%Y %H:%M", moment),
                         "15.12.2026 16:41")

    def test_kaliningrad_sees_moscow_meeting_a_day_earlier(self):
        # 00:30 16-го по Москве — это 23:30 15-го в Калининграде (UTC+2):
        # та же встреча уезжает на предыдущий день стенных часов
        util.set_display_zone(2 * 60)
        meeting = self._msk(2026, 12, 16, 0, 30)
        now = self._msk(2026, 12, 16, 10, 0)
        self.assertEqual(util.time_range(meeting), "23:30")
        self.assertEqual(util.human_day(meeting, now), "15 декабря")
        self.assertEqual(util.day_key(meeting),
                         util.day_key(now) - 1)


class TestZoneFiring(unittest.TestCase):
    """Напоминания срабатывают в настоящий момент встречи — пояс
    меняет только показ, но не сами события."""

    def setUp(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_lead_moments_do_not_shift_with_zone(self):
        meeting = dt.datetime(2026, 12, 15, 10, 0, tzinfo=MSK).timestamp()
        event = _event("a", "Планинг", meeting, meeting + 1800)
        lead_default = ical.event_remind_at(event, 5)
        util.set_display_zone(10 * 60)
        lead_khabarovsk = ical.event_remind_at(event, 5)
        self.assertEqual(lead_default, lead_khabarovsk)
        self.assertEqual(lead_khabarovsk, meeting - 5 * 60)


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestRound22Ui(unittest.TestCase):
    """Живой прогон: выбор города в настройках и адаптация программы."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r22_")
        import main as main_mod
        import texts
        self.texts = texts
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        self.app.settings["hide_delay_sec"] = 9999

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

    def _pump(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            try:
                self.app.root.update()
            except tk.TclError:
                return
            time.sleep(0.02)

    @staticmethod
    def _labels(window):
        out = []
        for child in window.winfo_children():
            if isinstance(child, tk.Label):
                out.append(child.cget("text"))
            out.extend(TestRound22Ui._labels(child))
        return out

    def test_settings_show_pc_zone_without_selector(self):
        app = self.app
        app.open_settings()
        window = app.settings_window
        # часовой пояс живёт «под капотом»: программа всегда ориентируется
        # на часы компьютера и перечитывает пояс при каждом обновлении
        # календаря — строки про пояс в параметрах больше нет вовсе
        self.assertFalse(hasattr(window, "var_tz"))
        body_text = "\n".join(str(text) for text in self._labels(window))
        self.assertNotIn("Часовой пояс", body_text)
        self.assertNotIn("по часам этого компьютера", body_text)
        # но пояс по-прежнему определяется по часам ПК — под капотом
        self.assertTrue(util.pc_zone_offset_min() is not None)
        window._save()
        self.assertNotIn("tz_utc_offset", app.settings)
        with open(app.storage.settings_path, encoding="utf-8") as handle:
            import json
            self.assertNotIn("tz_utc_offset", json.load(handle))

    def test_whole_app_adapts_to_khabarovsk(self):
        # часы компьютера поставлены по Хабаровску — программа
        # подхватывает пояс сама: при запуске, открытии панели
        # и каждом обновлении календаря
        app = self.app
        real_pc_zone = util.pc_zone_offset_min
        util.pc_zone_offset_min = lambda: 600       # Хабаровск, UTC+10
        util.set_display_zone(600)
        # встреча в 17:00 завтрашнего дня ПО ХАБАРОВСКУ — границы
        # берём из перспективы самого приложения: тест не зависит
        # от времени суток запуска
        lo, _hi = ical.view_range("tomorrow", time.time())
        meeting = _event("r22-tz", "Планинг с Москвой",
                         lo + 17 * 3600, lo + 18 * 3600)
        app.calendar_events = [meeting]
        app.panel.show()
        app.panel._switch_tab("calendar")
        app.panel._switch_cal_view("tomorrow")
        self._pump(0.25)
        # встреча в списке, а время показано местное: 17:00 по Хабаровску
        uids = [e["uid"] for e in app.panel._cal_events()]
        self.assertIn("r22-tz", uids)
        labels = [text for text in self._labels(app.panel.inner)
                  if "17:00" in str(text)]
        self.assertTrue(labels, "местное время 17:00 не показано")
        util.pc_zone_offset_min = real_pc_zone
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_zone_refresh_follows_computer_clock(self):
        # пояс перечитывается при каждом обновлении календаря:
        # «сменили время на ПК» — программа перестроилась без рестарта
        app = self.app
        real = util.pc_zone_offset_min
        try:
            util.pc_zone_offset_min = lambda: 480    # Иркутск, UTC+8
            self.assertTrue(app.refresh_pc_zone())
            self.assertEqual(util.display_zone_min(), 480)
            # повторная проверка при тех же часах — уже без изменений
            self.assertFalse(app.refresh_pc_zone())
            util.pc_zone_offset_min = lambda: 240    # Самара, UTC+4
            self.assertTrue(app.refresh_pc_zone())
            self.assertEqual(util.display_zone_min(), 240)
        finally:
            util.pc_zone_offset_min = real
            util.set_display_zone(util.MSK_OFFSET_MIN)


if __name__ == "__main__":
    unittest.main()
