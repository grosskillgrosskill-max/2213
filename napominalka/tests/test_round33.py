# -*- coding: utf-8 -*-
"""Тесты раунда 33: «Периодичность» и блок «Доп. параметры».

Пользовательские требования раунда:
  — новый функционал «Периодичность»: напоминание о задаче каждую
    НЕДЕЛЮ или каждый МЕСЯЦ. Строка «Периодичность:» под «Периодом»,
    кнопки «Неделя» и «Месяц» в общей стилистике — выбранная
    заключается в синий овал. Календарь — тот же, что у «Периода»,
    только дата щёлкается ОДНА и красной строкой просят «Выберите
    первый день»; подтверждение — кнопкой «Выбрать»;
  — задача, заведённая во вторник, напоминает в следующий вторник;
    в уведомлении у такой задачи НЕТ привычных меток переноса
    «30 мин / 2 часа / Завтра». Зелёный кружок — напомним снова
    (задача НЕ попадает в Завершённые), красный — завершить
    навсегда ПОЛОЖИТЕЛЬНО: техническая логика кружков для
    «Периодичности» ломается намеренно;
  — «Месяц» повторяет «в тот же день недели той же недели месяца»
    (например, каждый второй вторник). Дни 29–31 предупреждают
    информационным окном рядом с программой: в феврале напоминание
    придёт 28-го числа (29-го в високосный год), с кнопкой
    «Подтверждаю»;
  — «В течении», «Период» и «Периодичность» спрятаны в
    раскрывающемся блоке «Доп. параметры» сразу под «Напомнить:»:
    настраивается один конкретный параметр, вместе они не
    выбираются.
"""
import datetime as _dt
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

# пояс в этих тестах — московский: стенные даты и метки совпадают
ZONE_MIN = util.MSK_OFFSET_MIN


def msk_ts(year, month, day, hour=14, minute=30):
    """Метка времени стенного момента MSK (UTC+3)."""
    moment = _dt.datetime(year, month, day, hour, minute,
                          tzinfo=_dt.timezone.utc)
    return moment.timestamp() - 3 * 3600


class TestRecurWeeklyMath(unittest.TestCase):
    """Неделя: тот же день недели, то же время, неделю за неделей."""

    def setUp(self):
        util.set_display_zone(ZONE_MIN)

    def test_next_week_same_weekday(self):
        # 13.01.2027 — среда; следующее напоминание — среда 20.01
        anchor = msk_ts(2027, 1, 13)
        self.assertEqual(scheduler.recur_weekly_next(anchor, anchor),
                         msk_ts(2027, 1, 20))

    def test_next_strictly_after_now(self):
        anchor = msk_ts(2027, 1, 13)
        # «после» больше срока — следующий срок строго позже
        nxt = scheduler.recur_weekly_next(anchor, msk_ts(2027, 1, 19, 23))
        self.assertEqual(nxt, msk_ts(2027, 1, 20))
        self.assertGreater(nxt, msk_ts(2027, 1, 19, 23))

    def test_missed_weeks_skipped_in_one_step(self):
        # компьютер стоял выключенным три недели — проскок одним шагом
        anchor = msk_ts(2027, 1, 13)
        nxt = scheduler.recur_weekly_next(anchor, msk_ts(2027, 2, 5))
        self.assertEqual(nxt, msk_ts(2027, 2, 10))

    def test_first_future_kept_asis(self):
        # день в будущем — первое напоминание ровно в него
        now = msk_ts(2027, 1, 10)
        anchor = msk_ts(2027, 1, 19)
        self.assertEqual(scheduler.recur_first_remind_at("week", anchor, now),
                         anchor)

    def test_first_past_moves_to_next(self):
        # прошедший день уводит первое напоминание на следующий срок:
        # «завели во вторник на вторник» после полудня — напомнит
        # в следующий вторник
        now = msk_ts(2027, 1, 13, 15)
        anchor = msk_ts(2027, 1, 13, 10)
        self.assertEqual(scheduler.recur_first_remind_at("week", anchor, now),
                         msk_ts(2027, 1, 20, 10))


class TestRecurMonthlyMath(unittest.TestCase):
    """Месяц: тот же день недели той же недели месяца; 29–31 — число,
    прижатое к длине месяца (обещание окна про февраль)."""

    def setUp(self):
        util.set_display_zone(ZONE_MIN)

    def test_nth_weekday_of_month(self):
        # 13.01.2027 — вторая среда января; следующая — 10.02.2027
        anchor = msk_ts(2027, 1, 13)
        self.assertEqual(scheduler.recur_monthly_next(anchor, anchor),
                         msk_ts(2027, 2, 10))
        # и далее — 10.03.2027 (среда второй недели марта)
        self.assertEqual(
            scheduler.recur_monthly_next(anchor, msk_ts(2027, 2, 10)),
            msk_ts(2027, 3, 10))

    def test_day_31_clamps_to_february(self):
        # 31.01.2027 → февраль (28 дней) — 28-го числа
        anchor = msk_ts(2027, 1, 31)
        self.assertEqual(scheduler.recur_monthly_next(anchor, anchor),
                         msk_ts(2027, 2, 28))

    def test_day_31_leap_february_29(self):
        # високосный февраль 2028 — 29-го числа
        anchor = msk_ts(2028, 1, 31)
        self.assertEqual(scheduler.recur_monthly_next(anchor, anchor),
                         msk_ts(2028, 2, 29))

    def test_day_30_clamps_to_short_month(self):
        # 30-е в феврале — 28-го; в 31-дневном марте — честное 30-е
        anchor = msk_ts(2027, 1, 30)
        self.assertEqual(scheduler.recur_monthly_next(anchor, anchor),
                         msk_ts(2027, 2, 28))
        self.assertEqual(
            scheduler.recur_monthly_next(anchor, msk_ts(2027, 2, 28)),
            msk_ts(2027, 3, 30))

    def test_day_31_clamps_to_30day_month(self):
        # 31-е в 30-дневном апреле — 30-го числа
        anchor = msk_ts(2027, 3, 31)
        self.assertEqual(scheduler.recur_monthly_next(anchor, anchor),
                         msk_ts(2027, 4, 30))

    def test_first_week_days(self):
        # день 1-й недели — «1-й <день недели>»; 1-е число месяца
        # повторяется первым этим же днём недели
        anchor = msk_ts(2027, 1, 5)      # вторник 1-й недели
        self.assertEqual(scheduler.recur_monthly_next(anchor, anchor),
                         msk_ts(2027, 2, 2))

    def test_unknown_kind_raises(self):
        with self.assertRaises(ValueError):
            scheduler.next_recur_remind_at("daily", 0)


class TestRecurLabels(unittest.TestCase):
    """Человекочитаемое расписание периодичности."""

    def setUp(self):
        util.set_display_zone(ZONE_MIN)

    def test_week_label(self):
        self.assertEqual(
            scheduler.recur_when_label("week", msk_ts(2027, 1, 19)),
            "вторник, 14:30")

    def test_month_nth_label(self):
        # «вторник 2-й недели» — без грамматических качелей
        self.assertEqual(
            scheduler.recur_when_label("month", msk_ts(2027, 1, 12)),
            "вторник 2-й недели, 14:30")

    def test_month_clamp_label(self):
        self.assertEqual(
            scheduler.recur_when_label("month", msk_ts(2027, 1, 31)),
            "31-е число, 14:30")

    def test_wall_day_of(self):
        self.assertEqual(scheduler.wall_day_of(msk_ts(2027, 1, 31, 0, 5)), 31)


class TestRecurModel(unittest.TestCase):
    """Модель: поля периодичности, продвижение расписания, возврат."""

    def setUp(self):
        util.set_display_zone(ZONE_MIN)
        import model
        self.model = model
        self.store = model.TaskStore()

    def test_add_with_recur(self):
        task = self.store.add("Отчёт", "high", msk_ts(2027, 1, 12),
                              recur_kind="month", recur_at=msk_ts(2027, 1, 12))
        self.assertEqual(task.recur_kind, "month")
        self.assertEqual(task.recur_at, msk_ts(2027, 1, 12))
        self.assertEqual(task.log[0]["recur_kind"], "month")

    def test_dict_roundtrip_keeps_recur(self):
        self.store.add("Отчёт", "high", msk_ts(2027, 1, 12),
                       recur_kind="week", recur_at=msk_ts(2027, 1, 12))
        data = self.store.tasks[list(self.store.tasks)[0]].to_dict()
        fresh = self.model.Task.from_dict(data)
        self.assertEqual(fresh.recur_kind, "week")
        self.assertEqual(fresh.recur_at, msk_ts(2027, 1, 12))

    def test_bad_kind_dropped(self):
        task = self.model.Task.from_dict(
            {"id": "x", "text": "t", "recur_kind": "daily",
             "recur_at": msk_ts(2027, 1, 12)})
        self.assertEqual(task.recur_kind, "")
        self.assertIsNone(task.recur_at)

    def test_recur_without_anchor_dropped(self):
        task = self.model.Task.from_dict(
            {"id": "x", "text": "t", "recur_kind": "week", "recur_at": None})
        self.assertEqual(task.recur_kind, "")
        self.assertIsNone(task.recur_at)

    def test_recur_next_keeps_active_and_advances(self):
        # 12.01.2027 — ВТОРОЙ ВТОРНИК января; следующий — 09.02.2027
        task = self.store.add("Отчёт", "high", msk_ts(2027, 1, 12),
                              recur_kind="month", recur_at=msk_ts(2027, 1, 12))
        self.store.recur_next(task.id, msk_ts(2027, 1, 13))
        self.assertEqual(task.status, self.model.STATUS_ACTIVE)
        self.assertEqual(task.remind_at, msk_ts(2027, 2, 9))
        self.assertFalse(task.notified)

    def test_restore_returns_schedule(self):
        task = self.store.add("Отчёт", "high", msk_ts(2027, 1, 12),
                              recur_kind="week", recur_at=msk_ts(2027, 1, 12))
        self.store.complete(task.id, True, "готово")
        self.store.restore(task.id, msk_ts(2027, 1, 14))
        self.assertEqual(task.status, self.model.STATUS_ACTIVE)
        self.assertEqual(task.remind_at, msk_ts(2027, 1, 19))
        self.assertFalse(task.notified)


if tk is not None and HAVE_DISPLAY:

    class _UiBase(unittest.TestCase):
        """Живое приложение во временной папке."""

        def setUp(self):
            util.set_display_zone(util.pc_zone_offset_min())
            self.data_dir = tempfile.mkdtemp(prefix="napominalka_r33_")
            import main as main_mod
            import widgets
            self.widgets = widgets
            self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
            self.app.settings["hide_delay_sec"] = 9999
            self.pickers = []

        def tearDown(self):
            for picker in list(self.pickers):
                try:
                    if picker.winfo_exists():
                        picker.close()
                except Exception:
                    pass
            ask = getattr(self.app.panel, "_recur_ask", None)
            if ask is not None:
                try:
                    ask.destroy()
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
            util.set_display_zone(util.MSK_OFFSET_MIN)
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
        def _descendants(widget):
            out = []
            for child in widget.winfo_children():
                out.append(child)
                out.extend(_UiBase._descendants(child))
            return out

        def _texts(self, widget):
            return " | ".join(str(w.cget("text")) for w
                              in self._descendants(widget)
                              if w.winfo_class() == "Label")

        def _open_input(self, extras=True):
            panel = self.app.panel
            panel.show()
            panel.toggle_input(True)
            if extras and not panel._extras_open:
                panel._toggle_extras()
            self._pump(0.25)
            return panel

    class TestExtrasBlock(_UiBase):
        """«Доп. параметры»: свёрнуты по умолчанию, раскрываются
        одной кнопкой, настроенный параметр подсвечивает кнопку."""

        def test_collapsed_by_default(self):
            panel = self._open_input(extras=False)
            self.assertNotEqual(panel._extras_frame.winfo_manager(), "pack")
            self.assertFalse(panel._within_row.winfo_ismapped())
            self.assertFalse(panel._period_state.winfo_ismapped())
            self.assertFalse(panel._recur_week_chip.winfo_ismapped())
            # на виду — быстрые метки и сама кнопка «Доп. параметры»
            labels = self._texts(panel.chip_rows_frame)
            self.assertIn(texts.CHIP_ROW_TITLE, labels)
            chips = " | ".join(
                chip.text for chip
                in self._descendants(panel.chip_rows_frame)
                if isinstance(chip, self.widgets.TextChip))
            self.assertIn(texts.EXTRAS_LABEL, chips)
            # строки блока существуют, но НЕ показаны — весь блок
            # спрятан одной рамкой (проверки winfo_ismapped выше)

        def test_toggle_shows_and_hides_rows(self):
            panel = self._open_input(extras=False)
            panel._toggle_extras()
            self._pump(0.2)
            self.assertEqual(panel._extras_frame.winfo_manager(), "pack")
            self.assertTrue(panel._within_row.winfo_ismapped())
            self.assertTrue(panel._period_state.winfo_ismapped())
            self.assertTrue(panel._recur_week_chip.winfo_ismapped())
            self.assertTrue(panel._extras_chip.selected)
            panel._toggle_extras()
            self._pump(0.2)
            self.assertFalse(panel._within_row.winfo_ismapped())

        def test_button_highlights_when_configured_collapsed(self):
            panel = self._open_input(extras=False)
            self.app.input_recur = ("week", time.time() + 7 * 86400)
            panel._sync_extras_state()
            self._pump(0.2)
            # блок свёрнут, но внутри что-то настроено — кнопка в синем
            self.assertTrue(panel._extras_chip.selected)
            self.assertNotEqual(panel._extras_frame.winfo_manager(), "pack")

        def test_chips_look_and_place(self):
            # «Неделя» и «Месяц» — метки-кнопки в строке «Периодичность:»
            panel = self._open_input()
            self.assertTrue(panel._recur_week_chip.winfo_ismapped())
            self.assertTrue(panel._recur_month_chip.winfo_ismapped())
            self.assertEqual(panel._recur_week_chip.text, texts.RECUR_WEEK_CHIP)
            self.assertEqual(panel._recur_month_chip.text,
                             texts.RECUR_MONTH_CHIP)
            row_texts = self._texts(panel._recur_week_chip.master)
            self.assertIn(texts.RECUR_LABEL, row_texts)

    class TestRecurWeekFlow(_UiBase):
        """«Неделя»: тот же календарь на одну дату, красная просьба,
        «Выбрать», метка расписания, изменение и снятие."""

        def _press_week(self, panel):
            panel._recur_chip_pressed("recur_week")
            self._pump(0.3)
            self.assertEqual(len(self.app.pickers), 1)
            picker = self.app.pickers[0]
            self.pickers.append(picker)
            return picker

        def test_picker_single_mode_with_red_first_day(self):
            panel = self._open_input()
            picker = self._press_week(panel)
            self.assertTrue(picker.single)
            # красная просьба «Выберите первый день» — до выбора даты
            self.assertIn(texts.PICKER_RECUR_FIRST_DAY,
                          str(picker._summary.cget("text")))
            self.assertEqual(
                str(picker._summary.cget("fg")),
                __import__("theme").COLORS["danger"])

        def test_apply_without_day_bells_and_keeps_window(self):
            panel = self._open_input()
            picker = self._press_week(panel)
            picker._apply()
            self._pump(0.15)
            self.assertTrue(picker.winfo_exists())
            self.assertIsNone(self.app.input_recur)

        def test_pick_then_apply_sets_recur(self):
            panel = self._open_input()
            picker = self._press_week(panel)
            day = _dt.date.today() + _dt.timedelta(days=5)
            picker._pick_day(day)
            self._pump(0.1)
            self.assertEqual(picker._single_day, day)
            summary = str(picker._summary.cget("text"))
            self.assertTrue(summary.startswith("Выбрано:"), summary)
            picker._hour = 14
            picker._minute = 30
            picker._sync_time_fields()
            picker._apply()
            self._pump(0.2)
            self.assertFalse(picker.winfo_exists())
            self.assertIsNotNone(self.app.input_recur)
            kind, anchor = self.app.input_recur
            self.assertEqual(kind, "week")
            # якорь — выбранный день с выбранным временем (стенное 14:30)
            wall = _dt.datetime.fromtimestamp(
                anchor + util.display_zone_min() * 60, _dt.timezone.utc)
            self.assertEqual((wall.hour, wall.minute), (14, 30))
            self.assertEqual(wall.date(), day)

        def test_state_chip_and_cross(self):
            panel = self._open_input()
            picker = self._press_week(panel)
            day = _dt.date.today() + _dt.timedelta(days=5)
            picker._pick_day(day)
            picker._apply()
            self._pump(0.2)
            # метка расписания — в общей стилистике, выбранная
            chips = [w for w in self._descendants(panel._recur_state)
                     if isinstance(w, self.widgets.TextChip)]
            self.assertEqual(len(chips), 1)
            self.assertIn("каждую неделю", chips[0].text)
            self.assertTrue(panel._recur_week_chip.selected)
            self.assertFalse(panel._recur_month_chip.selected)
            # крестик снимает выбор
            cross = [w for w in self._descendants(panel._recur_state)
                     if isinstance(w, self.widgets.FlatButton)]
            self.assertEqual(len(cross), 1)
            cross[0].command()
            self._pump(0.15)
            self.assertIsNone(self.app.input_recur)
            self.assertFalse(panel._recur_week_chip.selected)

        def test_reopen_with_previous_day(self):
            panel = self._open_input()
            picker = self._press_week(panel)
            day = _dt.date.today() + _dt.timedelta(days=5)
            picker._pick_day(day)
            picker._apply()
            self._pump(0.2)
            # повторное нажатие «Неделя» — календарь с прежним днём
            picker2 = self._press_week(panel)
            self.assertEqual(picker2._single_day, day)
            self.assertEqual(picker2._view_month, day.month)
            picker2.close()
            self._pump(0.15)
            # отмена не стирает выбор
            self.assertIsNotNone(self.app.input_recur)

        def test_task_created_with_weekly_schedule(self):
            panel = self._open_input()
            picker = self._press_week(panel)
            day = _dt.date.today() + _dt.timedelta(days=5)
            picker._pick_day(day)
            picker._hour = 12
            picker._minute = 0
            picker._sync_time_fields()
            picker._apply()
            self._pump(0.2)
            before = time.time()
            anchor = self.app.input_recur[1]
            panel.entry.set_value("Планёрка каждую неделю")
            panel.add_task()
            self._pump(0.2)
            task = self.app.store.active()[0]
            self.assertEqual(task.recur_kind, "week")
            self.assertEqual(task.recur_at, anchor)
            self.assertGreater(task.remind_at, before)
            self.assertIsNone(task.period_end)
            self.assertEqual(task.span_kind, "")
            # строка создания сброшена; блок остаётся открытым —
            # кнопка держит синий овал, пока он раскрыт
            self.assertIsNone(self.app.input_recur)
            self.assertTrue(panel._extras_open)
            self.assertTrue(panel._extras_chip.selected)

    class TestOneParameterOnly(_UiBase):
        """«Доп. параметры» настраивают ОДИН параметр: новый выбор
        снимает прежний."""

        def test_period_clears_recur(self):
            panel = self._open_input()
            self.app.input_recur = ("week", time.time() + 7 * 86400)
            panel._sync_recur_state()
            self._pump(0.1)
            start, end = scheduler.within_days_span(4)
            panel._period_picked(start, end)
            self._pump(0.15)
            self.assertIsNone(self.app.input_recur)
            self.assertIsNotNone(self.app.input_period)

        def test_within_clears_recur(self):
            panel = self._open_input()
            self.app.input_recur = ("month", time.time() + 30 * 86400)
            panel._sync_recur_state()
            entry = panel._within_entry
            entry.set_value("3")
            entry.focus_set()
            entry.event_generate("<Return>")
            self._pump(0.15)
            self.assertEqual(self.app.input_within, 3)
            self.assertIsNone(self.app.input_recur)

        def test_recur_clears_period_and_within(self):
            panel = self._open_input()
            start, end = scheduler.within_days_span(4)
            panel._period_picked(start, end)
            self._pump(0.1)
            panel._recur_chip_pressed("recur_week")
            self._pump(0.3)
            picker = self.app.pickers[0]
            self.pickers.append(picker)
            picker._pick_day(_dt.date.today() + _dt.timedelta(days=7))
            picker._apply()
            self._pump(0.2)
            self.assertIsNotNone(self.app.input_recur)
            self.assertIsNone(self.app.input_period)
            self.assertIsNone(self.app.input_within)

    class TestFebruaryWarning(_UiBase):
        """«Месяц» с 29–31-м числом: окно про февраль и «Подтверждаю»."""

        def _month_day(self, day):
            panel = self._open_input()
            panel._recur_chip_pressed("recur_month")
            self._pump(0.3)
            picker = self.app.pickers[0]
            self.pickers.append(picker)
            target = _dt.date(_dt.date.today().year + 1, 1, day)
            picker._view_year, picker._view_month = target.year, target.month
            picker._show_month()
            picker._pick_day(target)
            self._pump(0.1)
            picker._apply()
            self._pump(0.25)
            return panel

        def test_day_31_shows_warning_window(self):
            panel = self._month_day(31)
            ask = getattr(panel, "_recur_ask", None)
            self.assertIsNotNone(ask)
            self.assertTrue(ask.winfo_exists())
            body = " ".join(str(w.cget("text")) for w
                            in self._descendants(ask)
                            if w.winfo_class() == "Label")
            self.assertIn("феврале", body)
            self.assertIn("28-го", body)
            self.assertIn("високосный", body)
            buttons = [w for w in self._descendants(ask)
                       if isinstance(w, self.widgets.VistaButton)]
            self.assertEqual(len(buttons), 1)
            self.assertEqual(buttons[0].text, texts.RECUR_WARN_OK)

        def test_confirm_applies_month(self):
            panel = self._month_day(30)
            ask = getattr(panel, "_recur_ask", None)
            self.assertIsNotNone(ask)
            buttons = [w for w in self._descendants(ask)
                       if isinstance(w, self.widgets.VistaButton)]
            buttons[0].command()
            self._pump(0.2)
            self.assertIsNotNone(self.app.input_recur)
            self.assertEqual(self.app.input_recur[0], "month")
            self.assertFalse(ask.winfo_exists())

        def test_escape_declines_and_nothing_set(self):
            panel = self._month_day(31)
            ask = getattr(panel, "_recur_ask", None)
            self.assertTrue(ask.winfo_exists())
            panel._recur_ask_close()
            self._pump(0.15)
            self.assertFalse(ask.winfo_exists())
            self.assertIsNone(self.app.input_recur)

        def test_week_day_31_never_warns(self):
            # предупреждение — только у «Месяца»: у недели любой день
            # существует в любой неделе
            panel = self._open_input()
            panel._recur_chip_pressed("recur_week")
            self._pump(0.3)
            picker = self.app.pickers[0]
            self.pickers.append(picker)
            target = _dt.date(_dt.date.today().year + 1, 1, 31)
            picker._view_year, picker._view_month = target.year, target.month
            picker._show_month()
            picker._pick_day(target)
            picker._apply()
            self._pump(0.25)
            self.assertIsNone(getattr(panel, "_recur_ask", None))
            self.assertIsNotNone(self.app.input_recur)

    class TestNotifyRecurCard(_UiBase):
        """Карточка периодичности в окне напоминаний: без меток
        переноса, зелёный продолжает, красный завершает навсегда."""

        def _make_recur_task(self, kind="week"):
            anchor = time.time() + 7 * 86400
            self.app.input_recur = (kind, anchor)
            task = self.app.add_task_at(
                "Сводка", "medium", time.time() - 5, None,
                recur_kind=kind, recur_at=anchor)
            return task

        def _show_card(self, task):
            task.notified = False
            task.remind_at = time.time() - 5
            self.app.notifier.check()
            self._pump(0.4)
            toast = self.app.notifier.toast
            self.assertIsNotNone(toast)
            self.assertIn(task.id, toast.cards)
            return toast.cards[task.id]

        def test_card_has_no_postpone_chips(self):
            task = self._make_recur_task()
            card = self._show_card(task)
            chips = [w for w in self._descendants(card)
                     if isinstance(w, self.widgets.TextChip)]
            self.assertEqual(chips, [])
            body = self._texts(card)
            self.assertNotIn("30 мин", body)
            self.assertNotIn("2 часа", body)
            self.assertNotIn(texts.NOTIFY_POSTPONE_ROW, body)

        def test_card_shows_schedule_without_orb_hint(self):
            task = self._make_recur_task()
            card = self._show_card(task)
            body = self._texts(card)
            self.assertIn("Периодичность:", body)
            self.assertIn("каждую неделю", body)
            # статичной подсказки про кружки в карточке НЕТ — у каждого
            # кружка своя всплывающая подсказка при наведении
            self.assertNotIn("Зелёный кружок", body)
            self.assertNotIn("красный", body)

        def test_show_rearms_next_occurrence(self):
            # карточка показана — расписание уже переставлено:
            # реакция или молчание ничего не теряют
            task = self._make_recur_task()
            self._show_card(task)
            self.assertGreater(task.remind_at, time.time())
            self.assertFalse(task.notified)
            self.assertIn(task.id, self.app.notifier.toast._span_deadlines)

        def test_green_orb_keeps_active_and_removes_card(self):
            task = self._make_recur_task()
            card = self._show_card(task)
            green = [w for w in self._descendants(card)
                     if isinstance(w, self.widgets.OrbButton)
                     and w.kind == "green"][0]
            green.command()
            self._pump(0.4)
            toast = self.app.notifier.toast
            self.assertTrue(toast is None or task.id not in toast.cards)
            self.assertEqual(task.status, "active")
            self.assertGreater(task.remind_at, time.time())
            # зелёный НЕ кладёт задачу в Завершённые
            self.assertEqual(len(self.app.store.completed()), 0)

        def test_red_orb_completes_positively(self):
            task = self._make_recur_task(kind="month")
            card = self._show_card(task)
            red = [w for w in self._descendants(card)
                   if isinstance(w, self.widgets.OrbButton)
                   and w.kind == "red"][0]
            red.command()
            self._pump(0.4)
            self.assertEqual(task.status, "done")
            done = self.app.store.completed("done")
            self.assertEqual(len(done), 1)
            self.assertEqual(done[0].id, task.id)

        def test_orb_tooltips_explain_broken_logic(self):
            self.assertIn("снова", texts.RECUR_KEEP_TIP)
            self.assertIn("активной", texts.RECUR_KEEP_TIP)
            self.assertIn("навсегда", texts.RECUR_STOP_TIP)
            self.assertIn("выполненной", texts.RECUR_STOP_TIP)

    class TestPanelRecurCard(_UiBase):
        """Карточка периодичности в списке: янтарного переноса нет,
        зелёный/красный — одним щелчком, строка расписания на виду."""

        def _make_task(self, kind="week"):
            anchor = time.time() + 7 * 86400
            task = self.app.add_task_at(
                "Отчёт по неделе", "medium", time.time() - 5, None,
                recur_kind=kind, recur_at=anchor)
            self.app.notifier.check()
            self._pump(0.4)
            # карточка уведомления уходит, задача остаётся активной
            return task

        def test_no_amber_and_orbs_single_click(self):
            task = self._make_task()
            panel = self._open_input(extras=False)
            panel._switch_tab("active")
            self._pump(0.3)
            ambers = [w for w in self._descendants(panel.inner)
                      if isinstance(w, self.widgets.OrbButton)
                      and w.kind == "amber"]
            self.assertEqual(ambers, [])
            orbs = [w for w in self._descendants(panel.inner)
                    if isinstance(w, self.widgets.OrbButton)]
            self.assertEqual(len(orbs), 2)

        def test_list_card_shows_schedule_line(self):
            self._make_task(kind="month")
            panel = self._open_input(extras=False)
            panel._switch_tab("active")
            self._pump(0.3)
            body = self._texts(panel.inner)
            self.assertIn("Периодичность:", body)

        def test_green_single_click_advances(self):
            task = self._make_task()
            panel = self._open_input(extras=False)
            panel._switch_tab("active")
            self._pump(0.3)
            green = [w for w in self._descendants(panel.inner)
                     if isinstance(w, self.widgets.OrbButton)
                     and w.kind == "green"][0]
            green.command()
            self._pump(0.3)
            self.assertEqual(task.status, "active")
            self.assertEqual(len(self.app.store.completed()), 0)
            # расписание — следующий срок от текущего момента,
            # не «сейчас» и не назад
            self.assertGreater(task.remind_at, time.time())
            self.assertEqual(
                task.remind_at,
                scheduler.next_recur_remind_at(
                    task.recur_kind, task.recur_at, time.time()))

        def test_red_single_click_completes(self):
            task = self._make_task()
            panel = self._open_input(extras=False)
            panel._switch_tab("active")
            self._pump(0.3)
            red = [w for w in self._descendants(panel.inner)
                   if isinstance(w, self.widgets.OrbButton)
                   and w.kind == "red"][0]
            red.command()
            self._pump(0.3)
            self.assertEqual(task.status, "done")

        def test_tabs_switch_freely_with_recur_task(self):
            # регресс раунда 32: вкладки не прячут панель и с задачей
            # периодичности в списке
            self._make_task()
            panel = self._open_input(extras=False)
            panel._switch_tab("active")
            self._pump(0.2)
            for key in ("completed", "tags", "calendar", "active"):
                panel._switch_tab(key)
                self._pump(0.15)
                self.assertTrue(panel.visible)


if __name__ == "__main__":
    unittest.main()
