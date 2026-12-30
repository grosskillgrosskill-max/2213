# -*- coding: utf-8 -*-
"""Тесты раунда 30: бровка — панель только по щелчку; «В течении» —
срок с ежедневными напоминаниями; прошедшее начало периода — завтра.

Пользовательские требования раунда:
  — наведение курсора на «бровку» открывало панель — не должно:
    панель открывается ТОЛЬКО явным щелчком по полоске;
  — задача с параметром «В течении» напоминала тут же, в день
    создания — не должна: первое упоминание — с завтрашнего дня
    и далее каждый день до окончания срока включительно («в течении
    6 дней» — шесть напоминаний, с завтрашнего дня);
  — период, начавшийся «сегодня» с уже прошедшим временем, тоже
    выскакивал уведомлением в ту же секунду — теперь первое
    упоминание переносится на завтра в то же время.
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

import scheduler  # noqa: E402
import texts  # noqa: E402
import util  # noqa: E402

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestBrowTexts(unittest.TestCase):
    """Подсказки «бровки» говорят про щелчок, а не про наведение."""

    def test_brow_hint_mentions_click_only(self):
        self.assertIn("Щёлкните", texts.BROW_HINT)
        self.assertNotIn("Наведите", texts.BROW_HINT)
        hint = texts.SETTING_BROW_HINT
        self.assertTrue("щёлкните" in hint.lower())
        self.assertIn("подсве", hint)


class TestSpanTexts(unittest.TestCase):
    """Строки срока: «В течении: с … по …» — в карточке СПИСКА.

    Раунд 32 убрал строки срока из окна уведомлений: «Период»
    и «В течении» задаются при создании задачи, и в напоминании
    задача-срок выглядит как обычная. Подсказка «Срок идёт:
    завтра напомним снова…» больше не нужна вовсе."""

    def test_within_line_text(self):
        self.assertEqual(texts.TASK_WITHIN_LINE,
                         "В течении: с {start} по {end}")
        self.assertEqual(texts.TASK_PERIOD_LINE,
                         "Период: с {start} по {end}")
        # строки повтора в уведомлении больше нет — ни в текстах,
        # ни на карточке
        self.assertFalse(hasattr(texts, "SPAN_REPEAT_NOTE"))
        # подсказка строки ввода честно предупреждает о повторах
        self.assertIn("каждый день", texts.WITHIN_TIP)
        self.assertIn("включительно", texts.WITHIN_TIP)


class TestPeriodStartMovesToTomorrow(unittest.TestCase):
    """Прошедшее начало периода — не «сейчас», а завтра в то же время."""

    def setUp(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_today_passed_start_goes_tomorrow(self):
        # выбрали «сегодня 14:30», а на часах уже 18:10 — первое
        # упоминание завтра в 14:30, не «сейчас»
        msk = datetime.timezone(datetime.timedelta(
            minutes=util.MSK_OFFSET_MIN))
        now = datetime.datetime(2026, 12, 30, 18, 10,
                                tzinfo=msk).timestamp()
        ts, end = scheduler.period_range_remind_at(
            datetime.datetime(2026, 12, 30, 14, 30),
            datetime.date(2027, 1, 5), now)
        expected = datetime.datetime(2026, 12, 31, 14, 30,
                                     tzinfo=msk).timestamp()
        self.assertEqual(ts, expected)
        # «завтра в то же время» — без всяких «в ту же секунду»
        self.assertGreater(ts, now + 20 * 3600)
        self.assertLess(ts, now + 25 * 3600)

    def test_long_past_start_jumps_to_nearest_day(self):
        # период начался три дня назад — напоминание всё равно завтра
        msk = datetime.timezone(datetime.timedelta(
            minutes=util.MSK_OFFSET_MIN))
        now = datetime.datetime(2026, 12, 30, 18, 10,
                                tzinfo=msk).timestamp()
        ts, _end = scheduler.period_range_remind_at(
            datetime.datetime(2026, 12, 27, 9, 0),
            datetime.date(2027, 1, 5), now)
        expected = datetime.datetime(2026, 12, 31, 9, 0,
                                     tzinfo=msk).timestamp()
        self.assertEqual(ts, expected)

    def test_future_start_stays_today(self):
        # время сегодня ещё не наступило — упоминание сегодня,
        # пользователь выбрал его сам
        msk = datetime.timezone(datetime.timedelta(
            minutes=util.MSK_OFFSET_MIN))
        now = datetime.datetime(2026, 12, 30, 18, 10,
                                tzinfo=msk).timestamp()
        ts, _end = scheduler.period_range_remind_at(
            datetime.datetime(2026, 12, 30, 20, 0),
            datetime.date(2027, 1, 5), now)
        self.assertEqual(
            ts, datetime.datetime(2026, 12, 30, 20, 0,
                                  tzinfo=msk).timestamp())


if tk is not None and HAVE_DISPLAY:

    class _UiBase(unittest.TestCase):
        """Живое приложение во временной папке."""

        def setUp(self):
            self.data_dir = tempfile.mkdtemp(prefix="napominalka_r30_")
            import main as main_mod
            self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
            self.app.settings["hide_delay_sec"] = 9999
            self.pickers = []
            self._holders = []

        def tearDown(self):
            for holder in list(self._holders):
                try:
                    holder.destroy()
                except Exception:
                    pass
            self._holders = []
            for picker in list(self.pickers):
                try:
                    if picker.winfo_exists():
                        picker.close()
                except Exception:
                    pass
            try:
                self.app.quit_app()
            except Exception:
                pass
            try:
                self.app.root.destroy()
            except tk.TclError:
                pass
            shutil.rmtree(self.data_dir, ignore_errors=True)

        def _pump(self, seconds, condition=None, timeout=None):
            deadline = time.time() + (timeout or seconds)
            while time.time() < deadline:
                try:
                    self.app.root.update()
                except tk.TclError:
                    return False
                if condition is not None and condition():
                    return True
                time.sleep(0.03)
            try:
                self.app.root.update()
            except tk.TclError:
                pass
            return False if condition is not None else True

        @staticmethod
        def _labels_text(widget):
            out = []
            for child in widget.winfo_children():
                if isinstance(child, tk.Label):
                    out.append(str(child.cget("text")))
                out.extend(_UiBase._labels_text(child))
            return out

        def _anchor_at(self, x, y):
            holder = tk.Toplevel(self.app.root)
            holder.overrideredirect(True)
            holder.geometry("22x22+{0}+{1}".format(x, y))
            holder.update()
            btn = tk.Canvas(holder, width=22, height=22, bg="#00ff00")
            btn.pack()
            holder.update()
            btn.event_generate("<Motion>", warp=True, x=11, y=11)
            for _ in range(6):
                self.app.root.update()
                time.sleep(0.02)
            self._holders.append(holder)
            return btn

    class TestBrowClickOnly(_UiBase):
        """«Бровка»: наведение не открывает панель — только щелчок."""

        def test_hover_does_not_open_panel(self):
            panel = self.app.panel
            self.assertFalse(panel.visible)
            self.app.brow.event_generate("<Enter>")
            self._pump(0.4)
            self.assertFalse(panel.visible)

        def test_click_opens_panel(self):
            panel = self.app.panel
            self.assertFalse(panel.visible)
            self.app.brow.event_generate("<Button-1>")
            self._pump(0.4)
            if not panel.visible:
                # синтезированный щелчок мог не дойти до окна —
                # проверяем сам обработчик: он обязан открывать панель
                self.app.brow.event_generate("<Button-1>")
                self.app.root.update()
            self.assertTrue(panel.visible)

        def test_leave_keeps_panel_hidden(self):
            self.app.brow.event_generate("<Enter>")
            self._pump(0.1)
            self.app.brow.event_generate("<Leave>")
            self._pump(0.3)
            self.assertFalse(self.app.panel.visible)

    class TestWithinNoImmediateToast(_UiBase):
        """«В течении»: в день создания — никакого уведомления."""

        def _make_within_task(self, days="6"):
            panel = self.app.panel
            panel.show()
            panel.toggle_input(True)
            # раунд 33: строка «В течении» — в «Доп. параметрах»
            panel._toggle_extras()
            self._pump(0.2)
            panel.entry.set_value("Полить цветы")
            entry = panel._within_entry
            entry.set_value(days)
            entry.focus_set()
            entry.event_generate("<Return>")
            self._pump(0.1)
            panel.add_task()
            self._pump(0.2)

        def test_task_created_without_toast(self):
            self._make_within_task("6")
            tasks = self.app.store.active()
            self.assertEqual(len(tasks), 1)
            task = tasks[0]
            # первое упоминание — завтра, задача-срок живёт до конца
            self.assertGreater(task.remind_at, time.time() + 23 * 3600)
            self.assertLess(task.remind_at, time.time() + 25 * 3600)
            self.assertIsNotNone(task.period_end)
            self.assertEqual(task.span_kind, "within")
            # три секунды цикла уведомлений — и никакого окна
            self._pump(3.0)
            self.assertIsNone(self.app.notifier.toast)

        def test_no_toast_even_in_one_day(self):
            # даже однодневный срок не всплывает в день создания
            self._make_within_task("1")
            self._pump(2.0)
            self.assertIsNone(self.app.notifier.toast)

    class TestPeriodNoImmediateToast(_UiBase):
        """Период, начавшийся с прошедшим временем, — без уведомления
        «в ту же секунду»: первое упоминание завтра."""

        def test_picker_passed_time_gives_tomorrow(self):
            import calendar_picker
            picked = []
            anchor = self._anchor_at(700, 300)
            picker = calendar_picker.DatePicker(
                self.app, anchor, lambda ts, end: picked.append((ts, end)))
            self.pickers.append(picker)
            self._pump(0.25)
            wall = calendar_picker.wall_now()
            first = wall.date()
            last = wall.date() + datetime.timedelta(days=6)
            picker._pick_day(first)
            picker._pick_day(last)
            # время — на ТРИ ЧАСА в прошлом от «сейчас»
            picker._hour = max(0, wall.hour - 3)
            picker._minute = 0
            picker._apply()
            self._pump(0.15)
            self.assertEqual(len(picked), 1)
            ts, end = picked[0]
            now = time.time()
            # первое упоминание — завтра в то же время: ни «сейчас»,
            # ни через три часа — заведомо больше половины суток
            self.assertGreater(ts, now + 20 * 3600)
            self.assertLess(ts, now + 25 * 3600)
            self.assertGreaterEqual(end, ts)

        def test_period_task_created_without_toast(self):
            # период с прошедшим началом заведён — уведомления нет
            ts, end = scheduler.within_days_span(3)
            self.app.input_period = (ts, end)
            self.app.add_task_at("Сдать отчёт", "medium", ts, None,
                                 period_end=end, span_kind="period")
            self._pump(2.5)
            self.assertIsNone(self.app.notifier.toast)
            task = self.app.store.active()[0]
            self.assertEqual(task.span_kind, "period")

    class TestSpanRepeatsDaily(_UiBase):
        """Сработавшее упоминание переставляется на завтра — и так
        каждый день до конца срока включительно."""

        def _span_task(self, remind_at, period_end):
            return self.app.add_task_at(
                "Ежедневная зарядка", "medium", remind_at, None,
                period_end=period_end, span_kind="within")

        def test_fired_mention_rearms_to_tomorrow(self):
            now = time.time()
            task = self._span_task(now - 10, now + 3 * 86400)
            self.app.notifier.check()
            self._pump(0.2)
            # карточка показана, напоминание уже переставлено на завтра
            self.assertIsNotNone(self.app.notifier.toast)
            self.assertIn(task.id, self.app.notifier.toast.cards)
            self.assertAlmostEqual(task.remind_at - now, 86400, delta=15)
            self.assertFalse(task.notified)
            # с раунда 32 уведомление о задаче-сроке выглядит как
            # обычное: «Период» и «В течении» — только при создании
            # задачи, строк срока в карточке НЕТ
            card = self.app.notifier.toast.cards[task.id]
            labels = " ".join(_UiBase._labels_text(card))
            self.assertNotIn("В течении:", labels)
            self.assertNotIn("Период:", labels)
            self.assertIn("напомнить завтра", labels)

        def test_last_day_has_no_next_rearm(self):
            # последнее упоминание — в день конца срока: после него
            # повторов нет, задача остаётся активной
            now = time.time()
            task = self._span_task(now - 10, now + 3600)
            self.app.notifier.check()
            self._pump(0.2)
            self.assertTrue(task.notified)
            self.assertEqual(task.status, "active")
            # срок ещё идёт — карточка не краснеет «просрочено»
            self.assertIsNone(model_state(task))

        def test_missed_days_skip_to_next_future(self):
            # компьютер стоял выключенным трое суток — карточка одна,
            # а следующее упоминание — ближайшее будущее
            now = time.time()
            task = self._span_task(now - 3 * 86400, now + 2 * 86400)
            self.app.notifier.check()
            self._pump(0.2)
            self.assertGreater(task.remind_at, now)
            self.assertLessEqual(task.remind_at, now + 86400 + 15)
            self.assertFalse(task.notified)

        def test_stale_span_hidden_still_rearms(self):
            # «показывать просроченные» выключен: карточки нет,
            # но завтра напоминание всё равно придёт
            self.app.settings["show_overdue"] = False
            now = time.time()
            task = self._span_task(now - 2 * 86400, now + 4 * 86400)
            self.app.notifier.check()
            self._pump(0.2)
            self.assertIsNone(self.app.notifier.toast)
            self.assertFalse(task.notified)
            self.assertGreater(task.remind_at, now)

        def test_postpone_chip_removes_span(self):
            # перенос быстрой меткой — пользователь выбрал другое
            # время: срок снят, задача обычная
            now = time.time()
            task = self._span_task(now + 86400, now + 3 * 86400)
            self.app.notifier.check()
            self._pump(0.1)
            self.app.postpone(task, "30m")
            self.assertIsNone(task.period_end)
            self.assertEqual(task.span_kind, "")

        def test_restore_keeps_next_mention(self):
            now = time.time()
            task = self._span_task(now + 86400, now + 3 * 86400)
            self.app.complete(task, True, "готово")
            self.app.restore(task)
            self.assertFalse(task.notified)
            self.assertEqual(task.status, "active")

    class TestSpanCardAutoRemove(_UiBase):
        """Карточка задачи-срока уходит сама через 15 минут — без
        реакции: завтра напоминание придёт снова."""

        def test_card_leaves_after_deadline(self):
            now = time.time()
            task = self.app.add_task_at(
                "Позвонить маме", "medium", now - 5, None,
                period_end=now + 2 * 86400, span_kind="within")
            self.app.notifier.check()
            self._pump(0.2)
            toast = self.app.notifier.toast
            self.assertIsNotNone(toast)
            self.assertIn(task.id, toast.cards)
            self.assertIn(task.id, toast._span_deadlines)
            # время карточки вышло — она уходит сама, задача жива
            toast._span_deadlines[task.id] = time.time() - 1
            toast._watch_events_step()
            self._pump(0.3)
            self.assertNotIn(task.id, toast.cards)
            self.assertEqual(task.status, "active")
            self.assertFalse(task.notified)

        def test_ordinary_task_card_has_no_deadline(self):
            # обычная задача по-прежнему требует реакции — карточка
            # без срока никуда сама не уходит
            now = time.time()
            task = self.app.add_task_at("Разово", "medium", now - 5)
            self.app.notifier.check()
            self._pump(0.2)
            toast = self.app.notifier.toast
            self.assertIn(task.id, toast.cards)
            self.assertNotIn(task.id, toast._span_deadlines)
            toast._watch_events_step()
            self.assertIn(task.id, toast.cards)

    class TestSpanCardInList(_UiBase):
        """Карточка списка подписывает срок тем, чем он заведён."""

        def test_within_line_in_panel_card(self):
            panel = self.app.panel
            panel.show()
            panel._switch_tab("active")
            ts, end = scheduler.within_days_span(4)
            self.app.add_task_at("Купить подарки", "high", ts, None,
                                 period_end=end, span_kind="within")
            panel.refresh()
            self._pump(0.3)
            labels = _UiBase._labels_text(panel.inner)
            # у карточки задачи — строка «В течении: с … по …» с датами,
            # а не пустая метка строки ввода
            span_lines = [text for text in labels
                          if text.startswith("В течении: с ")]
            self.assertEqual(len(span_lines), 1)
            self.assertIn("по ", span_lines[0])

        def test_period_line_in_panel_card(self):
            panel = self.app.panel
            panel.show()
            panel._switch_tab("active")
            ts, end = scheduler.within_days_span(4)
            self.app.add_task_at("Командировка", "medium", ts, None,
                                 period_end=end, span_kind="period")
            panel.refresh()
            self._pump(0.3)
            labels = _UiBase._labels_text(panel.inner)
            span_lines = [text for text in labels
                          if text.startswith("Период: с ")]
            self.assertEqual(len(span_lines), 1)


def model_state(task):
    """None, если задача не «now»: маленькая помощь тесту последнего дня."""
    import model
    state = model.task_state(task)
    return state if state == "overdue" else None


if __name__ == "__main__":
    unittest.main()
