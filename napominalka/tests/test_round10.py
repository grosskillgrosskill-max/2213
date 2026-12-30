# -*- coding: utf-8 -*-
"""Тесты раунда 10.

1. Строка поиска и ссылка на настройки не показываются на вкладке
   «Календарь»: расписание живёт своими фильтрами (перспектива,
   напоминания в карточках), а настройки открываются шестерёнкой
   в шапке панели.
2. «Встреча» на вкладке «Завершённые» — равноправная метка в ряду
   «Все / Выполненные / Отменённые»: ряд не пропадает, между
   фильтрами можно свободно переключаться (см. test_round9.py).
3. Уведомления задач: сработавшее вовремя напоминание — обычное
   («напомнить сейчас»), а не «просрочено»; красная пометка
   появляется только по истечении льготного окна — например, для
   напоминаний, накопившихся, пока компьютер был выключен.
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

import model  # noqa: E402
import texts  # noqa: E402
import theme  # noqa: E402

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestTaskState(unittest.TestCase):
    """Льготное окно просрочки — без графики."""

    def setUp(self):
        self.now = 1_800_000_000.0

    def _task(self, remind_at):
        task = model.Task(id="x", text="t", remind_at=remind_at)
        return task

    def test_without_reminder(self):
        self.assertIsNone(model.task_state(self._task(None), self.now))
        self.assertFalse(model.task_overdue(self._task(None), self.now))

    def test_future(self):
        task = self._task(self.now + 1)
        self.assertEqual(model.task_state(task, self.now), "future")
        self.assertFalse(model.task_overdue(task, self.now))

    def test_just_fired_is_not_overdue(self):
        # сработало только что — даже секунду-другую назад: цикл
        # проверки живёт с шагом в секунду, вовремя есть вовремя
        for lag in (0, 1, 30, 119, model.OVERDUE_GRACE_SEC):
            task = self._task(self.now - lag)
            self.assertEqual(model.task_state(task, self.now), "now", lag)
            self.assertFalse(model.task_overdue(task, self.now), lag)

    def test_genuinely_late_is_overdue(self):
        for lag in (model.OVERDUE_GRACE_SEC + 1, 600, 86400):
            task = self._task(self.now - lag)
            self.assertEqual(model.task_state(task, self.now), "overdue", lag)
            self.assertTrue(model.task_overdue(task, self.now), lag)


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestPanelRound10(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if tk is None or not HAVE_DISPLAY:
            raise unittest.SkipTest("нет tkinter или графической среды")

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r10_")
        import main as main_mod
        self.main = main_mod
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        self.app.settings["hide_delay_sec"] = 9999
        # приложение «работает уже час»: задачи, созданные в тестах,
        # — точно не «накопившиеся за выключение»
        self.app.notifier.start_time = time.time() - 3600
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

    def _pump(self, seconds):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self.app.root.update()
            time.sleep(0.05)
        self.app.root.update()

    def _label_texts(self, widget):
        found = []

        def walk(node):
            for child in node.winfo_children():
                if child.winfo_class() == "Label":
                    found.append(str(child.cget("text")))
                walk(child)
        walk(widget)
        return found

    # ---------- «Календарь»: без поиска и без ссылки на настройки ----------

    def test_search_row_hidden_on_calendar(self):
        panel = self.app.panel
        panel.show()
        self.assertEqual(panel.tab, "calendar")
        self.app.root.update()
        self.assertNotEqual(panel.search_row.winfo_manager(), "pack",
                            "строка поиска видна на вкладке «Календарь»")
        self.assertEqual(panel.cal_bar.winfo_manager(), "pack",
                         "переключатель перспективы пропал с «Календаря»")

        panel._switch_tab("active")
        self.app.root.update()
        self.assertEqual(panel.search_row.winfo_manager(), "pack",
                        "на «Активных» строка поиска не вернулась")

        panel._switch_tab("completed")
        self.app.root.update()
        self.assertEqual(panel.search_row.winfo_manager(), "pack",
                        "на «Завершённых» строка поиска не вернулась")

        panel._switch_tab("calendar")
        self.app.root.update()
        self.assertNotEqual(panel.search_row.winfo_manager(), "pack",
                            "строка поиска снова видна на «Календаре»")

    def test_calendar_has_no_settings_link(self):
        app = self.app
        panel = app.panel
        panel.show()
        panel._switch_tab("calendar")
        self.app.root.update()
        labels = self._label_texts(panel.inner)
        self.assertTrue(any("Календарь не подключён" in t for t in labels))
        self.assertFalse(any("Открыть настройки" in t for t in labels),
                         "ссылка на настройки осталась на «Календаре»")
        self.assertFalse(any(t == "Обновить" for t in labels))

        # календарь подключён: остаются только рабочие ссылки —
        # «Обновить» и «Открыть календарь», без пути в настройки
        app.settings["vk_url"] = ("https://calendarx.vk-mail.vtb.ru/"
                                  "week/today")
        app.settings["vk_enabled"] = True
        app.sync.stop()
        app.sync.last_sync_at = time.time()
        app.update_calendar_events([
            {"uid": "u1", "title": "Планёрка",
             "start": time.time() + 3600, "end": None, "all_day": False},
        ], "vk")
        panel.refresh()
        self.app.root.update()
        labels = self._label_texts(panel.inner)
        self.assertTrue(any("Обновить" in t for t in labels))
        self.assertTrue(any("Открыть календарь" in t for t in labels))
        self.assertFalse(any("Открыть настройки" in t for t in labels),
                         "ссылка на настройки осталась на «Календаре»")

    # ---------- уведомления: вовремя против просрочки ----------

    def _make_due_task(self, name, lag_sec):
        task = self.app.add_task(name, "high", "30m")
        task.remind_at = time.time() - lag_sec
        task.notified = False
        self.app.save()
        return task

    def _toast_labels(self):
        toast = self.app.notifier.toast
        self.assertIsNotNone(toast)
        self.assertTrue(toast.winfo_exists())
        return toast, self._label_texts(toast.inner)

    def _close_toast(self):
        toast = self.app.notifier.toast
        if toast is not None and toast.winfo_exists():
            toast.close()
        self.assertIsNone(self.app.notifier.toast)

    def test_ontime_reminder_is_not_overdue(self):
        app = self.app
        self._make_due_task("Свежая задача", 2)
        app.notifier.check()
        app.root.update()
        toast, labels = self._toast_labels()
        # напоминание сработало вовремя: шапка спокойная, подпись —
        # «напомнить сейчас», никакого «просрочено»
        self.assertEqual(toast._title_text, texts.NOTIFY_TITLE_ONE)
        self.assertTrue(any(t == texts.REMIND_NOW for t in labels),
                        labels)
        self.assertFalse(any("просрочено" in t for t in labels), labels)
        self.assertFalse(toast._overdue)
        self._close_toast()

    def test_late_reminder_is_overdue(self):
        app = self.app
        self._make_due_task("Старая задача", 600)   # 10 минут как пора
        app.notifier.check()
        app.root.update()
        toast, labels = self._toast_labels()
        # льготное окно истекло: красная шапка и честное «просрочено»
        self.assertEqual(toast._title_text,
                         texts.NOTIFY_TITLE_OVERDUE.format(count=1))
        self.assertTrue(any("просрочено — было" in t for t in labels),
                        labels)
        self.assertTrue(toast._overdue)
        self._close_toast()

    def test_stale_silenced_when_show_overdue_off(self):
        app = self.app
        app.settings["show_overdue"] = False
        app.notifier.start_time = time.time()        # «только что включились»
        task = self._make_due_task("Накопившаяся задача", 3600)
        self.assertLess(task.remind_at, app.notifier.start_time)
        app.notifier.check()
        app.root.update()
        self.assertIsNone(app.notifier.toast,
                          "накопившееся напоминание показано вопреки настройке")
        self.assertTrue(task.notified)

    # ---------- подпись времени в списке активных ----------

    def test_time_label_states(self):
        panel = self.app.panel
        task = self.app.add_task("Задача со временем", "medium", "30m")
        self.app.root.update()

        label, _color = panel._time_label(task)
        self.assertTrue(label.startswith("напомнить в "), label)

        task.remind_at = time.time() - 5
        label, color = panel._time_label(task)
        self.assertEqual(label, texts.REMIND_NOW)
        self.assertEqual(color, theme.COLORS["text_soft"])

        task.remind_at = time.time() - 600
        label, color = panel._time_label(task)
        self.assertTrue(label.startswith("просрочено — было "), label)
        self.assertEqual(color, theme.COLORS["danger"])

        task.remind_at = None
        label, _color = panel._time_label(task)
        self.assertEqual(label, texts.NO_REMINDER)


if __name__ == "__main__":
    unittest.main()
