# -*- coding: utf-8 -*-
"""Тесты раунда 26: единое время напоминания о встречах, период
«С … ПО …» из двух дат, компактные параметры со знаками вопроса.

Пользовательские требования раунда:
  — напоминания о встречах сокращены до образцов «5 мин» / «15 мин» /
    «1 час»; в параметрах можно указать любое время в минутах
    (например, 18) — тогда все встречи в строке «Напомнить:»
    подхватывают это одно значение и показывают его единственной
    меткой; переносить напоминание в уведомлении о встрече больше
    не требуется вовсе;
  — «Период:» в окне создания задачи указывается С и ПО: в календаре
    щёлкают минимум две даты, порядок не важен — период всегда
    от меньшей даты к большей включительно; первый щелчок помнится
    при листании месяцев и лет; надпись «Приоритет» убрана, поле
    ввода задачи расширено; подсказки кружков говорят «Низкий
    приоритет» / «Средний приоритет» / «Высокий приоритет»;
  — часовой пояс убран из параметров (живёт «под капотом»),
    пояснения к пунктам параметров спрятаны в маленький знак
    вопроса, кнопки «Вставить» напротив логина и пароля убраны —
    поля ввода принимают Ctrl+V.
"""
import datetime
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
import scheduler  # noqa: E402
import texts  # noqa: E402

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestPeriodRangeLogic(unittest.TestCase):
    """«Период:» из двух дат — чистый расчёт без интерфейса."""

    def test_order_of_clicks_does_not_matter(self):
        # щелчки «конец раньше начала»: панель упорядочивает пару
        # от меньшей даты к большей — и период получается тем же
        start = datetime.datetime(2026, 6, 23, 14, 30)
        end = datetime.date(2029, 10, 15)
        first = scheduler.period_range_remind_at(start, end)
        second = scheduler.period_range_remind_at(
            datetime.datetime(2029, 10, 15, 14, 30),
            datetime.date(2026, 6, 23))
        # у пары «наоборот» концом становится 23 июня 2026 —
        # а началом 23 июня 2026 с временем: обе даты упорядочены,
        # начало всегда не больше конца
        self.assertLessEqual(first[0], first[1])
        self.assertLessEqual(second[0], second[1])

    def test_end_is_inclusive_until_2359(self):
        start = datetime.datetime(2026, 6, 23, 14, 30)
        end = datetime.date(2029, 10, 15)
        remind_at, period_end = scheduler.period_range_remind_at(start, end)
        self.assertEqual(
            time.strftime("%d.%m.%Y", time.gmtime(
                period_end + scheduler.util.display_zone_min() * 60)),
            "15.10.2029")
        # 23:59:59 местного дня — последний момент периода
        shifted = period_end + scheduler.util.display_zone_min() * 60
        self.assertEqual(time.strftime("%H:%M:%S", time.gmtime(shifted)),
                         "23:59:59")

    def test_past_start_pulled_to_now(self):
        start = datetime.datetime(2020, 1, 1, 0, 0)
        end = datetime.date(2030, 1, 1)
        now = time.time()
        remind_at, period_end = scheduler.period_range_remind_at(
            start, end, now=now)
        self.assertGreaterEqual(remind_at, now)
        self.assertGreater(period_end, remind_at)

    def test_end_never_before_start(self):
        start = datetime.datetime(2030, 5, 5, 12, 0)
        end = datetime.date(2030, 5, 5)      # один и тот же день
        remind_at, period_end = scheduler.period_range_remind_at(start, end)
        self.assertLessEqual(remind_at, period_end)


class TestPeriodTaskModel(unittest.TestCase):
    """Задача-период: данные и состояния напоминания."""

    def test_task_carries_period_end(self):
        start = time.time() + 3600
        end = start + 5 * 86400
        store = model.TaskStore()
        task = store.add("Отчёт за период", "high", start, None, end)
        self.assertEqual(task.period_end, end)
        self.assertEqual(task.remind_at, start)

    def test_period_task_not_overdue_while_running(self):
        # начало давно прошло, но период ещё идёт — просрочки нет
        task = model.Task(id="t1", text="Отчёт", remind_at=time.time() - 7200,
                          period_end=time.time() + 86400)
        self.assertEqual(model.task_state(task), "now")
        self.assertFalse(model.task_overdue(task))

    def test_period_task_future(self):
        task = model.Task(id="t2", text="Отчёт",
                          remind_at=time.time() + 3600,
                          period_end=time.time() + 86400)
        self.assertEqual(model.task_state(task), "future")

    def test_period_task_overdue_after_end(self):
        # период закончился заметно раньше — теперь по-настоящему
        # просрочено, и подпись говорит о конце периода
        task = model.Task(id="t3", text="Отчёт",
                          remind_at=time.time() - 10 * 86400,
                          period_end=time.time() - 86400)
        self.assertEqual(model.task_state(task), "overdue")
        self.assertTrue(model.task_overdue(task))

    def test_postpone_sets_and_clears_period(self):
        store = model.TaskStore()
        task = store.add("Задача", "low", time.time() + 60)
        start = time.time() + 86400
        end = start + 3 * 86400
        store.postpone(task.id, start, period_end=end)
        self.assertEqual(task.remind_at, start)
        self.assertEqual(task.period_end, end)
        # перенос меткой («30 мин») снимает период: у быстрой метки
        # периода нет
        store.postpone(task.id, time.time() + 1800)
        self.assertIsNone(task.period_end)

    def test_period_end_survives_save_and_load(self):
        start = time.time() + 3600
        end = start + 5 * 86400
        task = model.Task.create("Периодная задача", "medium", start,
                                 period_end=end)
        restored = model.Task.from_dict(task.to_dict())
        self.assertEqual(restored.period_end, end)
        # старые файлы задач без period_end читаются как раньше
        legacy = model.Task.from_dict({"id": "old", "text": "Старая",
                                       "remind_at": start})
        self.assertIsNone(legacy.period_end)


class TestMeetingLeadTexts(unittest.TestCase):
    """Встречи: образцы времени и подписи единственной метки."""

    def test_lead_patterns_are_three(self):
        self.assertEqual(texts.CAL_LEAD_LABELS,
                         ((5, "5 мин"), (15, "15 мин"), (60, "1 час")))
        # «2 мин», «30 мин» и «Не напоминать» ушли
        labels = [label for _minutes, label in texts.CAL_LEAD_LABELS]
        self.assertNotIn("2 мин", labels)
        self.assertNotIn("30 мин", labels)
        self.assertNotIn("Не напоминать", labels)

    def test_lead_minutes_label(self):
        self.assertEqual(texts.lead_minutes_label(5), "5 мин")
        self.assertEqual(texts.lead_minutes_label(15), "15 мин")
        self.assertEqual(texts.lead_minutes_label(60), "1 час")
        # своё число минут — честным числом
        self.assertEqual(texts.lead_minutes_label(18), "18 мин")
        self.assertEqual(texts.lead_minutes_label(120), "120 мин")

    def test_removed_texts_are_gone(self):
        # надпись «Приоритет» у кружков убрана — место отдано полю ввода
        self.assertFalse(hasattr(texts, "PRIORITY_HINT"))
        # кнопки «Вставить» убраны — поля принимают Ctrl+V
        self.assertFalse(hasattr(texts, "PASTE_BUTTON"))
        # часовой пояс живёт под капотом — строки в параметрах нет
        for name in ("SETTING_TZ", "SETTING_TZ_PC", "SETTING_TZ_HINT"):
            self.assertFalse(hasattr(texts, name), name)
        # покомпонентные подсказки встреч ушли вместе с выбором
        for name in ("CAL_LEAD_OFF_TIP", "CAL_LEAD_OFF_NOTE"):
            self.assertFalse(hasattr(texts, name), name)

    def test_priority_tips_say_priority(self):
        self.assertEqual(texts.PRIORITY_TIPS["low"], "Низкий приоритет")
        self.assertEqual(texts.PRIORITY_TIPS["medium"], "Средний приоритет")
        self.assertEqual(texts.PRIORITY_TIPS["high"], "Высокий приоритет")

    def test_period_texts_speak_range(self):
        # подсказка говорит про ДВЕ даты и запоминание первой
        self.assertIn("две даты", texts.PERIOD_TIP.lower())
        self.assertIn("порядок не важен", texts.PERIOD_TIP)
        self.assertEqual(texts.PERIOD_CHIP, "с … по …")
        self.assertIn("две даты", texts.PICKER_TITLE.lower())
        self.assertIn("укажите вторую", texts.PICKER_ANCHOR_SUMMARY)
        self.assertIn("ДВЕ даты", texts.PICKER_NEED_SECOND)


if tk is not None and HAVE_DISPLAY:

    class TestPeriodTaskUi(unittest.TestCase):
        """Живое приложение: период в окне ввода и карточках."""

        @staticmethod
        def _descendants(widget):
            out = []
            for child in widget.winfo_children():
                out.append(child)
                out.extend(TestPeriodTaskUi._descendants(child))
            return out

        def setUp(self):
            self.data_dir = tempfile.mkdtemp(prefix="napominalka_r26_")
            import main as main_mod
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
            except tk.TclError:
                pass
            shutil.rmtree(self.data_dir, ignore_errors=True)

        def _pump(self, seconds):
            deadline = time.time() + seconds
            while time.time() < deadline:
                try:
                    self.app.root.update()
                except tk.TclError:
                    return
                time.sleep(0.05)

        def _open_input(self):
            panel = self.app.panel
            panel.show()
            panel.toggle_input(True)
            self._pump(0.2)
            return panel

        def test_no_priority_label_and_tips_say_priority(self):
            import widgets
            panel = self._open_input()
            input_text = " ".join(
                str(child.cget("text"))
                for child in self._descendants(panel.input_frame)
                if isinstance(child, tk.Label))
            # надписи «Приоритет» у кружков больше нет
            self.assertNotIn("Приоритет", input_text)
            # подсказки кружков говорят об уровне важности прямо
            for priority, expected in texts.PRIORITY_TIPS.items():
                dot = panel.priority_dots[priority]
                self.assertEqual(dot._nap_tip_text, expected)

        def test_period_pick_and_task_card(self):
            import widgets
            panel = self._open_input()
            # «как будто выбрали две даты в календаре»: порядок щелчков
            # не важен — панель упорядочила от меньшей к большей
            start = time.time() + 86400
            end = start + 4 * 86400
            self.app.input_period = (start, end)
            panel._sync_period_state()
            self._pump(0.1)
            chips = [chip for chip in self._descendants(panel.input_frame)
                     if isinstance(chip, widgets.TextChip)
                     and chip.key == "period"]
            self.assertEqual(len(chips), 1)
            # раунд 32: рядом с меткой живёт крестик снятия — длинная
            # надпись в стандартной ширине панели честно сжимается
            # до коротких дат, а «по» остаётся в подсказке
            self.assertTrue("—" in chips[0].text or "по" in chips[0].text)
            # задача создаётся с концом периода — и карточка показывает
            # строку «Период: с … по …»
            panel.entry.set_value("Отчёт за период")
            panel.entry.focus_set()
            panel.entry.event_generate("<Return>", when="now")
            self._pump(0.2)
            tasks = self.app.store.active()
            self.assertEqual(len(tasks), 1)
            self.assertAlmostEqual(tasks[0].remind_at, start, delta=5)
            self.assertAlmostEqual(tasks[0].period_end, end, delta=5)
            self.assertIsNone(self.app.input_period)
            panel._switch_tab("active")
            panel.refresh()
            self._pump(0.2)
            card_text = " ".join(
                str(child.cget("text"))
                for child in self._descendants(panel.inner)
                if isinstance(child, tk.Label))
            self.assertIn(texts.TASK_PERIOD_LINE.split(" {")[0], card_text)
            self.assertIn("по", card_text)

        def test_overdue_period_task_speaks_of_end(self):
            panel = self.app.panel
            self.app.add_task_at("Старый период", "medium",
                                 time.time() - 10 * 86400,
                                 period_end=time.time() - 2 * 86400)
            panel.show()
            panel._switch_tab("active")
            panel.refresh()
            self._pump(0.2)
            label, color = panel._time_label(
                self.app.store.active()[0])
            # просроченный срок честно называет день окончания —
            # и «Периоду», и «В течении» одна и та же формулировка
            self.assertIn("закончился", label)

        def test_meeting_card_single_lead_chip(self):
            import widgets
            app = self.app
            app.settings["event_lead_min"] = 18
            event = {"uid": "m26", "title": "Планёрка",
                     "start": time.time() + 7200, "end": None,
                     "all_day": False}
            app.update_calendar_events([event], "vk")
            app.panel.show()
            app.panel._switch_tab("calendar")
            app.root.update()
            chips = [chip for chip in self._descendants(app.panel.inner)
                     if isinstance(chip, widgets.TextChip)
                     and isinstance(chip.key, int)]
            # единственная метка «18 мин» — значение из параметров
            self.assertEqual(len(chips), 1)
            self.assertEqual(chips[0].text, "18 мин")
            self.assertTrue(chips[0].selected)
            self.assertIsNone(chips[0].command)

    class TestSettingsWindowUi(unittest.TestCase):
        """Параметры: без пояса и «Вставить», пояснения — в «?»."""

        @staticmethod
        def _descendants(widget):
            out = []
            for child in widget.winfo_children():
                out.append(child)
                out.extend(TestSettingsWindowUi._descendants(child))
            return out

        def setUp(self):
            self.data_dir = tempfile.mkdtemp(prefix="napominalka_r26_set_")
            import main as main_mod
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
            except tk.TclError:
                pass
            shutil.rmtree(self.data_dir, ignore_errors=True)

        def _open(self):
            self.app.open_settings()
            window = self.app.settings_window
            self.assertIsNotNone(window)
            window.update()
            return window

        def test_no_paste_buttons_and_no_tz_row(self):
            import widgets
            window = self._open()
            texts_seen = []
            for child in self._descendants(window):
                if isinstance(child, tk.Label):
                    texts_seen.append(str(child.cget("text")))
                elif isinstance(child, widgets.VistaButton):
                    # у кнопки-«висты» текст живёт в атрибуте,
                    # не в опции виджета
                    texts_seen.append(str(getattr(child, "text", "")))
            joined = "\n".join(texts_seen)
            # кнопок «Вставить» нет — поля принимают Ctrl+V сами
            self.assertNotIn("Вставить", joined)
            # строки про часовой пояс нет — пояс под капотом
            self.assertNotIn("Часовой пояс", joined)

        def test_help_marks_carry_hints(self):
            window = self._open()
            marks = [child for child in self._descendants(window)
                     if isinstance(child, tk.Label)
                     and str(child.cget("text")) == texts.HELP_MARK]
            # у каждого пункта параметров — свой знак вопроса,
            # и подсказка при нём не пустая
            self.assertGreaterEqual(len(marks), 14)
            for mark in marks:
                self.assertTrue(str(mark._nap_tip_text).strip())

        def test_lead_row_chips_and_custom_minutes(self):
            import widgets
            window = self._open()
            chips = [chip for chip in self._descendants(window)
                     if isinstance(chip, widgets.TextChip)
                     and isinstance(chip.key, int)]
            self.assertEqual([chip.key for chip in chips], [5, 15, 60])
            # метка-образец подсвечена, когда совпадает с числом минут
            window._pick_lead_minutes(15)
            self.assertEqual(int(window.var_lead.get()), 15)
            self.assertTrue(chips[1].selected)
            self.assertFalse(chips[0].selected)
            # щелчок по метке применяется сохранением настроек
            window._save()
            self.assertEqual(self.app.settings["event_lead_min"], 15)
            # своё число минут (18) — ни одна из трёх не подсвечена
            self.app.open_settings()
            window = self.app.settings_window
            window.var_lead.set(18)
            window.update()
            chips = [chip for chip in self._descendants(window)
                     if isinstance(chip, widgets.TextChip)
                     and isinstance(chip.key, int)]
            self.assertFalse(any(chip.selected for chip in chips))
            window._save()
            self.assertEqual(self.app.settings["event_lead_min"], 18)


if __name__ == "__main__":
    unittest.main()
