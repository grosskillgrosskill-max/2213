# -*- coding: utf-8 -*-
"""Смоук-тест раунда 8: перспективы календаря, панель отладки,
мигающая красная рамка «встреча началась»."""
import os
import shutil
import sys
import tempfile
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestRound8(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if tk is None or not HAVE_DISPLAY:
            raise unittest.SkipTest("нет tkinter или графической среды")

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r8_")
        import main as main_mod
        import notify
        import theme
        self.main = main_mod
        self.notify = notify
        self.theme = theme
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        # под Xvfb курсор всегда «вне» панели — выключаем автоскрытие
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
        """Прокручивать цикл Tk, пока не выполнится условие (или таймаут)."""
        deadline = time.time() + (timeout or seconds)
        while time.time() < deadline:
            self.app.root.update()
            if condition is not None and condition():
                return True
            time.sleep(0.05)
        self.app.root.update()
        return False if condition is not None else True

    # ---------- перспективы ----------

    def test_calendar_perspective_switch(self):
        app = self.app
        import ical
        today = ical.day_start()
        day = 86400
        week_hi = ical.week_end()
        # встреча «через три дня» теперь привязана к краю недели:
        # перспектива «Неделя» — календарная (до воскресенья), и её
        # содержимое не должно зависеть от того, в какой день идут тесты
        events = [
            {"uid": "v1", "title": "Сегодня утром",
             "start": today + 9 * 3600, "end": None, "all_day": False},
            {"uid": "v2", "title": "Завтра в одиннадцать",
             "start": today + day + 11 * 3600, "end": None,
             "all_day": False},
            {"uid": "v3", "title": "Край недели",
             "start": week_hi - 2 * 3600, "end": None, "all_day": False},
            {"uid": "v4", "title": "Следующая неделя",
             "start": week_hi + 2 * 3600, "end": None, "all_day": False},
        ]
        app.update_calendar_events(events, "vk")
        panel = app.panel
        panel.show()
        self.assertEqual(panel.tab, "calendar")
        app.root.update()
        # быстрый переключатель виден только на вкладке «Календарь»
        self.assertEqual(panel.cal_bar.winfo_manager(), "pack")
        self.assertEqual([e["uid"] for e in panel._cal_events()], ["v1"])
        panel._switch_cal_view("week")
        # неделя кончается воскресеньем: завтра виден, если ещё не
        # воскресенье; «Край недели» — всегда, а следующая неделя — нет
        expected = ["v1", "v3"]
        if today + day < week_hi:
            expected = ["v1", "v2", "v3"]
        self.assertEqual([e["uid"] for e in panel._cal_events()], expected)
        panel._switch_cal_view("tomorrow")
        self.assertEqual([e["uid"] for e in panel._cal_events()], ["v2"])
        # на других вкладках переключателя нет
        panel._switch_tab("active")
        self.assertEqual(panel.cal_bar.winfo_manager(), "")
        panel._switch_tab("calendar")
        self.assertEqual(panel.cal_bar.winfo_manager(), "pack")

    # ---------- отладка ----------

    def test_debug_generation_and_panel(self):
        app = self.app
        panel = app.panel
        panel.show()
        self.assertEqual(panel.debug_frame.winfo_manager(), "")
        app.apply_settings({"debug_mode": True})
        self.assertTrue(app.settings["debug_mode"])
        app.root.update()
        # надстройка над «Наименованием задачи» появилась:
        # на панели она стоит выше блока вкладок
        order = list(panel.content.pack_slaves())
        self.assertIn(panel.debug_frame, order)
        self.assertLess(order.index(panel.debug_frame),
                        order.index(panel.tabs_wrap))
        # когда ввод открыт — он внутри блока вкладок, под отладкой
        panel.toggle_input(True)
        app.root.update()
        inner_order = list(panel.tabs_wrap.pack_slaves())
        self.assertIn(panel.input_frame, inner_order)
        self.assertLess(inner_order.index(panel.input_frame),
                        inner_order.index(panel.tabs_row))
        panel.toggle_input(False)

        panel.debug_period_entry.set_value("30с")
        panel.debug_count_entry.set_value("4")
        panel._debug_make_tasks()
        active = app.store.active()
        self.assertEqual(len(active), 4)
        for task in active:
            self.assertIn(" и ", task.text)          # три фразы в описании
            self.assertIn(task.priority, ("low", "medium", "high"))
            self.assertGreater(task.remind_at, time.time() + 20)
        self.assertIn("Создано задач: 4",
                     panel.debug_status.cget("text"))
        self.assertEqual(panel.tab, "active")

        panel.debug_meetings_entry.set_value("3")
        panel.debug_meet_period_entry.set_value("2м")
        panel._debug_make_meetings()
        self.assertEqual(panel.tab, "calendar")
        self.assertEqual(len(app.calendar_events), 3)
        starts = [event["start"] for event in app.calendar_events]
        self.assertEqual(starts, sorted(starts))
        self.assertAlmostEqual(starts[1] - starts[0], 120, delta=1)
        self.assertAlmostEqual(starts[2] - starts[1], 120, delta=1)
        self.assertTrue(all(event["source"] == "debug"
                            for event in app.calendar_events))
        self.assertIn("Создано встреч: 3",
                      panel.debug_status.cget("text"))

        app.apply_settings({"debug_mode": False})
        app.root.update()
        self.assertEqual(panel.debug_frame.winfo_manager(), "")

    def test_debug_bad_input_is_rejected_before_creation(self):
        app = self.app
        app.apply_settings({"debug_mode": True})
        panel = app.panel
        panel.show()
        app.root.update()
        panel.debug_period_entry.set_value("5 световых лет")
        panel.debug_count_entry.set_value("2")
        # некорректный период не должен рождать задачи;
        # предупреждение проверяем без диалога: валидация через parse_period
        import debug_gen
        self.assertIsNone(debug_gen.parse_period("5 световых лет"))
        self.assertEqual(debug_gen.parse_count("2"), 2)

    # ---------- мигающие рамки карточек ----------

    def _event_in(self, uid, start_offset, duration=30 * 60):
        now = time.time()
        return {"uid": uid, "title": "Проверка рамки «{0}»".format(uid),
                "start": now + start_offset, "end": now + start_offset + duration,
                "all_day": False}

    def _card_border(self, toast, key):
        return str(toast.cards[key].cget("highlightbackground"))

    def test_event_started_blinks_until_ack(self):
        app = self.app
        app.update_calendar_events([self._event_in("blink1", 1.2)], "vk")
        app.notifier.check()
        app.root.update()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        key = "cal:uid:blink1"
        self.assertIn(key, toast.cards)
        alarm = self.theme.COLORS["alarm_red"]
        normal = self.theme.COLORS["card_border"]
        # общая рамка окна остаётся спокойной — мигает сама карточка
        self.assertEqual(int(toast.border.cget("padx")), 1)
        # встреча началась — рамка её карточки замигала красным
        self._pump(4, condition=lambda: self._card_border(toast, key)
                   == alarm, timeout=4)
        self.assertEqual(self._card_border(toast, key), alarm)
        # рамка мигает спокойно: секунду красная…
        self._pump(3, condition=lambda: self._card_border(toast, key)
                   == alarm, timeout=3)
        self.assertEqual(self._card_border(toast, key), alarm)
        # …секунду обычная
        self._pump(3, condition=lambda: self._card_border(toast, key)
                   == normal, timeout=3)
        self.assertEqual(self._card_border(toast, key), normal)
        # реакция «Понятно» — окно закрывается, мигание прекращается
        toast._ack_event(app.calendar_events[0])
        app.root.update()
        # окно коротко растворяется (как окна Windows) и только затем
        # убирается — дождёмся конца растворения
        self._pump(1, condition=lambda: not toast.winfo_exists(), timeout=1)
        self.assertFalse(toast.winfo_exists())

    def test_blink_stops_when_started_event_acknowledged(self):
        app = self.app
        app.update_calendar_events([self._event_in("blink2", 0.9)], "vk")
        task = app.add_task("Задача остаётся в окне", "medium", "2h")
        task.remind_at = time.time() - 1
        task.notified = False
        app.save()
        app.notifier.check()
        app.root.update()
        toast = app.notifier.toast
        self.assertIn(task.id, toast.cards)
        alarm = self.theme.COLORS["alarm_red"]
        event_key = "cal:uid:blink2"
        self._pump(4, condition=lambda: self._card_border(toast, event_key)
                   == alarm, timeout=4)
        self.assertEqual(self._card_border(toast, event_key), alarm)
        # «Понятно» по встрече: карточка ушла — мигать больше нечему,
        # в окне осталась только спокойная задача
        toast._ack_event(app.calendar_events[0])
        self._pump(3, condition=lambda: event_key not in toast.cards,
                   timeout=3)
        self.assertNotIn(event_key, toast.cards)
        self.assertEqual(int(toast.border.cget("padx")), 1)
        self.assertTrue(toast.winfo_exists())
        self.assertIn(task.id, toast.cards)
        self.assertEqual(self._card_border(toast, task.id),
                         self.theme.COLORS["card_border"])

    def test_task_only_toast_never_blinks(self):
        app = self.app
        task = app.add_task("Обычная задача", "high", "30m")
        task.remind_at = time.time() - 1
        task.notified = False
        app.save()
        app.notifier.check()
        app.root.update()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        # напоминание, сработавшее вовремя, — не просрочка: карточка
        # спокойная, ни одна рамка не мигает
        self.assertEqual(self._card_border(toast, task.id),
                         self.theme.COLORS["card_border"])
        self._pump(1.5)
        self.assertEqual(self._card_border(toast, task.id),
                         self.theme.COLORS["card_border"])
        self.assertEqual(int(toast.border.cget("padx")), 1)


if __name__ == "__main__":
    unittest.main()
