# -*- coding: utf-8 -*-
"""Тесты раунда 29: календарь «Периода» у курсора; щелчки по датам
всегда определяют новый период; «В течении» — все сценарии.

Пользовательские требования раунда:
  — календарь «Периода» улетал в дальний угол экрана; теперь он
    открывается ПРЯМО У КУРСОРА — там, где щёлкнули значок: чуть
    ниже курсора, а если снизу места не влезает (значок в нижней
    части экрана) — прямо НАД курсором, к нему нижним краем;
  — повторный щелчок по той же отмеченной дате ничего не сбрасывает:
    случайное нажатие не теряет выбор; любой щелчок по ДРУГОЙ дате
    (даже внутри готового периода) тут же начинает выбор нового
    периода — править даты не нужно, закрывая календарь
    (уточнение раунда 32: раньше щелчок по готовому периоду его
    «стерегал», и даты из него приходилось буквально выкалывать);
  — открытый календарь — часть приложения: щелчки по его датам
    и меню времени не прячут панель под ним;
  — «В течении:» прогоняется по всем сценариям: ввод и Enter,
    неверное число, конфликт с «Периодом», снятие крестиком,
    пустое поле, сброс после создания задачи (с раунда 32 «В течении»
    и «Период» живут только при создании задачи — в переносе их нет).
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

import calendar_picker  # noqa: E402
import scheduler  # noqa: E402
import texts  # noqa: E402
import util  # noqa: E402

try:
    import tkinter as tk
    from tkinter import messagebox
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestWithinDaysMath(unittest.TestCase):
    """«В течении: N дней» — срок: первое упоминание завтра, конец —
    последний день включительно; повтор каждый день."""

    def setUp(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_first_mention_is_tomorrow(self):
        # в день создания задача не напоминает: первое упоминание —
        # ровно через сутки, час в час
        now = time.time()
        for days in (1, 3, 30, 99):
            first, end = scheduler.within_days_span(days, now)
            self.assertAlmostEqual(first - now, 24 * 60 * 60, delta=0.01)
            self.assertGreaterEqual(end, first)

    def test_end_is_last_day_inclusive(self):
        import datetime as dt
        base = dt.datetime(2026, 12, 30, 14, 5)
        now = (base.replace(tzinfo=dt.timezone(
            dt.timedelta(minutes=util.MSK_OFFSET_MIN))).timestamp())
        first, end = scheduler.within_days_span(6, now)
        last = dt.datetime(2027, 1, 5, 23, 59, 59,
                           tzinfo=dt.timezone(
                               dt.timedelta(minutes=util.MSK_OFFSET_MIN)))
        self.assertEqual(end, last.timestamp())
        # шесть упоминаний: завтра и ещё пять дней — последнее в день
        # окончания срока
        self.assertGreaterEqual(first + 5 * 24 * 60 * 60, first)
        self.assertLessEqual(first + 5 * 24 * 60 * 60, end)

    def test_next_mention_advances_daily(self):
        now = time.time()
        # сработавшее упоминание уезжает на сутки вперёд, пока срок жив
        nxt = scheduler.next_span_remind_at(now - 5, now + 2 * 86400, now)
        self.assertAlmostEqual(nxt - now, 24 * 60 * 60 - 5, delta=0.01)
        # конец срока прошёл — повторов больше нет
        self.assertIsNone(
            scheduler.next_span_remind_at(now - 5, now - 60, now))

    def test_within_days_bounds(self):
        self.assertEqual(scheduler.WITHIN_DAYS_MIN, 1)
        self.assertEqual(scheduler.WITHIN_DAYS_MAX, 99)
        # «0 дней» не существует; мусор трактуется как один день
        now = time.time()
        self.assertEqual(scheduler.within_days_span(0, now),
                         scheduler.within_days_span(1, now))
        self.assertEqual(scheduler.within_days_span("мусор", now),
                         scheduler.within_days_span(1, now))

    def test_within_texts(self):
        self.assertEqual(texts.WITHIN_LABEL, "В течении:")
        self.assertEqual(texts.WITHIN_DAYS_SUFFIX, "дн.")
        # подсказка поля говорит про Enter, завтра и снятие выбора
        self.assertIn("Enter", texts.WITHIN_TIP)
        self.assertIn("завтра", texts.WITHIN_TIP.lower())
        self.assertIn("снять", texts.WITHIN_TIP)
        # красная строка объясняет диапазон 1…99
        self.assertIn("от 1 до 99", texts.WITHIN_BAD_DAYS)


if tk is not None and HAVE_DISPLAY:

    class _UiBase(unittest.TestCase):
        """Живое приложение во временной папке."""

        def setUp(self):
            self.data_dir = tempfile.mkdtemp(prefix="napominalka_r29_")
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
        def _descendants(widget):
            out = []
            for child in widget.winfo_children():
                out.append(child)
                out.extend(_UiBase._descendants(child))
            return out

        def _anchor_at(self, x, y):
            """Значок-календарь на позиции (x, y) — и курсор на нём."""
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

        def _make_picker(self, anchor):
            import calendar_picker as cp
            picked = []
            picker = cp.DatePicker(self.app, anchor,
                                   lambda ts, end: picked.append((ts, end)))
            self.pickers.append(picker)
            self._pump(0.25)
            return picker, picked

    class TestPickerNearCursor(_UiBase):
        """Окно «Периода» открывается прямо у курсора — и никуда
        не улетает, каким бы тесным ни был экран снизу."""

        def _check_on_screen(self, picker):
            sw = picker.winfo_screenwidth()
            sh = picker.winfo_screenheight()
            x, y = picker.winfo_rootx(), picker.winfo_rooty()
            w, h = picker.winfo_width(), picker.winfo_height()
            self.assertGreaterEqual(x, 4)
            self.assertGreaterEqual(y, 4)
            self.assertLessEqual(x + w, sw - 4 + 1)
            self.assertLessEqual(y + h, sh - 4 + 1)

        def test_opens_just_below_cursor(self):
            # значок в середине экрана: календарь раскрывается чуть
            # ниже курсора — прямо у него
            anchor = self._anchor_at(700, 300)
            picker, _picked = self._make_picker(anchor)
            px, py = picker.winfo_pointerx(), picker.winfo_pointery()
            y = picker.winfo_rooty()
            self.assertGreaterEqual(y, py)
            self.assertLessEqual(y, py + 12)

        def test_opens_right_above_cursor_when_bottom_is_tight(self):
            # значок в нижней части экрана: раньше окно уезжало
            # к нижнему краю (в «другой угол»); теперь оно стоит
            # прямо НАД курсором, нижним краем к нему
            anchor = self._anchor_at(1400, 900)
            picker, _picked = self._make_picker(anchor)
            px, py = picker.winfo_pointerx(), picker.winfo_pointery()
            y = picker.winfo_rooty()
            h = picker.winfo_height()
            self.assertLessEqual(y + h, py + 12)     # нижний край у курсора
            self.assertGreaterEqual(y + h, py - 12)
            self._check_on_screen(picker)

        def test_never_off_screen_even_at_very_bottom(self):
            # значок у самой кромки экрана: окно всё равно целиком
            # на экране и рядом с курсором, а не в дальнем углу
            sh = self.app.root.winfo_screenheight()
            anchor = self._anchor_at(100, sh - 40)
            picker, _picked = self._make_picker(anchor)
            px, py = picker.winfo_pointerx(), picker.winfo_pointery()
            y = picker.winfo_rooty()
            h = picker.winfo_height()
            self.assertLessEqual(y + h, py + 12)
            self.assertGreaterEqual(y + h, py - 12)
            self._check_on_screen(picker)

        def test_pin_sticks_after_show(self):
            # контрольный повтор позиции держит окно у курсора
            anchor = self._anchor_at(500, 800)
            picker, _picked = self._make_picker(anchor)
            pinned = picker._pin_xy
            self.assertIsNotNone(pinned)
            self.assertEqual(picker.winfo_rootx(), pinned[0])
            self.assertEqual(picker.winfo_rooty(), pinned[1])

        def test_falls_back_to_anchor_without_pointer(self):
            # указатель недоступен (например, -1): берём сам значок
            anchor = self._anchor_at(300, 200)
            real_x = self.app.root.winfo_pointerx
            real_y = self.app.root.winfo_pointery
            self.app.root.winfo_pointerx = lambda: -1
            self.app.root.winfo_pointery = lambda: -1
            try:
                picker, _picked = self._make_picker(anchor)
            finally:
                self.app.root.winfo_pointerx = real_x
                self.app.root.winfo_pointery = real_y
            # рядом со значком, а не у нуля экрана
            self.assertAlmostEqual(picker.winfo_rootx(), 300, delta=14)
            self.assertAlmostEqual(picker.winfo_rooty(),
                                   200 + 11 + 6, delta=14)

    class TestSelectedPeriodStays(_UiBase):
        """Период всегда единый: щелчок по любой ДРУГОЙ дате тут же
        начинает выбор нового периода; повторный щелчок по той же
        дате — без изменений."""

        @staticmethod
        def _summary(picker):
            return str(picker._summary.cget("text"))

        def test_click_on_ready_period_edge_starts_new(self):
            # ошибся в дате конца — щёлкнул её заново: прежний период
            # уходит целиком, дата становится началом нового выбора;
            # второй щелчок — и новый период готов, БЕЗ переоткрытия
            # календаря
            anchor = self._anchor_at(700, 300)
            picker, picked = self._make_picker(anchor)
            wall = calendar_picker.wall_now()
            first = wall.date() + datetime.timedelta(days=1)
            last = wall.date() + datetime.timedelta(days=4)
            picker._pick_day(first)
            picker._pick_day(last)
            self.assertEqual(picker._range, (first, last))
            # щелчок по границе готового периода — не «стеречь» её,
            # а начать новый выбор
            picker._pick_day(last)
            self.assertIsNone(picker._range)
            self.assertEqual(picker._anchor, last)
            # две новые даты — новый период, без закрытия календаря
            new_last = wall.date() + datetime.timedelta(days=7)
            picker._pick_day(new_last)
            self.assertEqual(picker._range, (last, new_last))
            self.assertIn("Выбрано:", self._summary(picker))
            picker._apply()
            self._pump(0.15)
            self.assertEqual(len(picked), 1)
            # применён именно НОВЫЙ период
            self.assertEqual(picked[0][1], scheduler.period_range_remind_at(
                picker._start_moment(), new_last)[1])

        def test_click_inside_ready_period_starts_new(self):
            # щелчок по середине промежутка — тоже начало нового
            # периода: «выкалывание» дат из готового периода
            # невозможно
            anchor = self._anchor_at(700, 300)
            picker, _picked = self._make_picker(anchor)
            wall = calendar_picker.wall_now()
            first = wall.date() + datetime.timedelta(days=1)
            last = wall.date() + datetime.timedelta(days=6)
            picker._pick_day(first)
            picker._pick_day(last)
            middle = wall.date() + datetime.timedelta(days=3)
            picker._pick_day(middle)
            self.assertIsNone(picker._range)
            self.assertEqual(picker._anchor, middle)
            self.assertIn("укажите вторую", self._summary(picker))

        def test_click_outside_ready_period_starts_new(self):
            # вне периода — выбор начинается заново: пользователь
            # явно захотел другой промежуток
            anchor = self._anchor_at(700, 300)
            picker, _picked = self._make_picker(anchor)
            wall = calendar_picker.wall_now()
            first = wall.date() + datetime.timedelta(days=1)
            last = wall.date() + datetime.timedelta(days=6)
            picker._pick_day(first)
            picker._pick_day(last)
            other = wall.date() + datetime.timedelta(days=10)
            picker._pick_day(other)
            self.assertIsNone(picker._range)
            self.assertEqual(picker._anchor, other)

        def test_double_click_same_day_keeps_anchor(self):
            # повторный щелчок по отмеченной дате не снимает отметку
            anchor = self._anchor_at(700, 300)
            picker, _picked = self._make_picker(anchor)
            wall = calendar_picker.wall_now()
            day = wall.date() + datetime.timedelta(days=2)
            picker._pick_day(day)
            self.assertEqual(picker._anchor, day)
            picker._pick_day(day)
            self.assertEqual(picker._anchor, day)
            self.assertIn("укажите вторую", self._summary(picker))

    class TestPickerIsInsideApp(_UiBase):
        """Открытый календарь — «внутри» приложения: панель под ним
        не прячется от щелчков по датам и меню времени."""

        def test_picker_registered_and_released(self):
            anchor = self._anchor_at(700, 300)
            picker, _picked = self._make_picker(anchor)
            self.assertIn(picker, self.app.pickers)
            self.assertTrue(self.app._picker_hit(
                picker.winfo_rootx() + 10, picker.winfo_rooty() + 10))
            self.assertFalse(self.app._picker_hit(10, 10))
            picker.close()
            self._pump(0.1)
            self.assertEqual(self.app.pickers, [])

        def test_click_inside_picker_keeps_panel_visible(self):
            # раньше щелчок по дате календаря считался «щелчком мимо»:
            # панель пряталась прямо во время выбора периода
            panel = self.app.panel
            panel.show()
            self._pump(0.2)
            anchor = self._anchor_at(700, 300)
            picker, _picked = self._make_picker(anchor)
            px = picker.winfo_rootx() + 20
            py = picker.winfo_rooty() + 40
            real_click = self.app.click_watcher.click_since_last_check
            real_px = self.app.root.winfo_pointerx
            real_py = self.app.root.winfo_pointery
            self.app.click_watcher.click_since_last_check = lambda: True
            self.app.root.winfo_pointerx = lambda: px
            self.app.root.winfo_pointery = lambda: py
            try:
                for _ in range(3):
                    self.app._poll()
                    self._pump(0.05)
                self.assertTrue(panel.visible)
            finally:
                self.app.click_watcher.click_since_last_check = real_click
                self.app.root.winfo_pointerx = real_px
                self.app.root.winfo_pointery = real_py

        def test_time_menu_counts_as_inside(self):
            # меню часов/минут может выйти за край календаря —
            # оно тоже «внутри» приложения
            anchor = self._anchor_at(700, 300)
            picker, _picked = self._make_picker(anchor)
            picker._open_time_menu("hour")
            self._pump(0.1)
            menu = picker._time_menu
            self.assertIsNotNone(menu)
            hit = self.app._picker_hit(menu.winfo_rootx() + 5,
                                       menu.winfo_rooty() + 3)
            self.assertTrue(hit)

    class TestWithinRowScenarios(_UiBase):
        """«В течении:» — все сценарии строки ввода новой задачи."""

        def setUp(self):
            super().setUp()
            self.panel = self.app.panel
            self.panel.show()
            self.panel.toggle_input(True)
            # раунд 33: строка «В течении» — в «Доп. параметрах»;
            # сценарии строки работают с раскрытым блоком
            self.panel._toggle_extras()
            self._pump(0.2)

        # --- helpers -------------------------------------------------
        def _warn_text(self):
            return str(self.panel._input_warn.cget("text"))

        def _warn_visible(self):
            return bool(self._warn_text().strip())

        def _type_within(self, text, press_enter=True):
            entry = self.panel._within_entry
            entry.set_value(text)
            self._pump(0.05)
            if press_enter:
                # синтезированные нажатия доходят до поля с фокусом
                entry.focus_set()
                self._pump(0.05)
                entry.event_generate("<Return>")
                self._pump(0.1)

        # --- ввод и применение ---------------------------------------
        def test_valid_days_applied(self):
            self._type_within("3")
            self.assertEqual(self.app.input_within, 3)
            self.assertFalse(self.panel._within_bad)
            self.assertFalse(self._warn_visible())
            # поле показывает выбранное число, крестик появился
            self.assertEqual(self.panel._within_entry.value(), "3")
            self.assertNotEqual(self.panel._within_clear.winfo_manager(), "")

        def test_boundary_days_one_and_ninety_nine(self):
            self._type_within("1")
            self.assertEqual(self.app.input_within, 1)
            self._type_within("99")
            self.assertEqual(self.app.input_within, 99)

        def test_bad_days_show_red_line(self):
            for bad in ("abc", "0", "100", "-5"):
                self._type_within(bad)
                self.assertIsNone(self.app.input_within)
                self.assertTrue(self.panel._within_bad)
                self.assertEqual(self._warn_text(), texts.WITHIN_BAD_DAYS)

        def test_conflict_with_period_blocks_task(self):
            self._type_within("3")
            self.app.input_period = (time.time() + 86400,
                                     time.time() + 2 * 86400)
            self.panel._sync_period_state()
            self.panel._sync_input_warn()
            self.assertEqual(self._warn_text(), texts.INPUT_WARN_CONFLICT)
            # задача не создаётся, пока конфликт не исправлен
            before = len(self.app.store.tasks)
            self.panel.entry.set_value("Задача с конфликтом")
            self.panel.add_task()
            self._pump(0.1)
            self.assertEqual(len(self.app.store.tasks), before)
            # снятие периода возвращает всё в норму
            self.panel._clear_period()
            self.assertFalse(self._warn_visible())
            self.panel.add_task()
            self._pump(0.1)
            self.assertEqual(len(self.app.store.tasks), before + 1)
            # после создания задачи срок сброшен
            self.assertIsNone(self.app.input_within)
            self.assertIsNone(self.app.input_period)

        def test_clear_cross_removes_within(self):
            self._type_within("5")
            self.assertEqual(self.app.input_within, 5)
            self.panel._clear_within()
            self._pump(0.1)
            self.assertIsNone(self.app.input_within)
            self.assertEqual(self.panel._within_entry.value(), "")
            self.assertEqual(self.panel._within_clear.winfo_manager(), "")

        def test_empty_enter_clears_within(self):
            self._type_within("5")
            self.assertEqual(self.app.input_within, 5)
            self._type_within("")
            self.assertIsNone(self.app.input_within)
            self.assertFalse(self._warn_visible())

        def test_within_beats_quick_chips(self):
            # «В течении» сильнее меток «Напомнить:» — и даёт СРОК:
            # первое упоминание завтра, конец — последний день
            now = time.time()
            self._type_within("2")
            self.app.input_chip = "30m"
            stamp, end, kind = self.app.effective_input_span(now)
            self.assertAlmostEqual(stamp, now + 24 * 60 * 60, delta=1)
            self.assertIsNotNone(end)
            self.assertGreater(end, stamp)
            self.assertEqual(kind, "within")
            # «Период» всё же сильнее «В течении»
            self.app.input_period = (now + 7 * 86400, now + 8 * 86400)
            stamp2, end2, kind2 = self.app.effective_input_span(now)
            self.assertAlmostEqual(stamp2, now + 7 * 86400, delta=1)
            self.assertAlmostEqual(end2, now + 8 * 86400, delta=1)
            self.assertEqual(kind2, "period")

        def test_period_pick_wipes_typed_within(self):
            # незавершённый ввод (без Enter) убирается, когда выбор
            # ушёл к «Периоду» — конфликта нет, поле пустое
            self.panel._within_entry.set_value("7")
            self.app.input_period = (time.time() + 86400,
                                      time.time() + 2 * 86400)
            self.panel._sync_period_state()
            self._pump(0.1)
            self.assertEqual(self.panel._within_entry.value(), "")
            self.assertIsNone(self.app.input_within)

        def test_within_state_survives_sync(self):
            # перерисовка строк (refresh без пересборки) не теряет срок
            self._type_within("4")
            self.assertEqual(self.app.input_within, 4)
            self.panel._sync_period_state()
            self.assertEqual(self.panel._within_entry.value(), "4")

    class TestPostponeBlockHasNoSpan(_UiBase):
        """«В течении» и «Период» — только при создании задачи.

        Раунд 29 позволял завести срок прямо в переносе карточки;
        раунд 32 это убрал: перенос — это выбор другого дня для
        одного напоминания, а «В течении»/«Период» задаются
        исключительно при создании задачи."""

        def setUp(self):
            super().setUp()
            self.task = self.app.add_task("Отчёт по затратам", "medium", "2h")
            panel = self.app.panel
            panel.show()
            panel._switch_tab("active")
            panel.postponing.add(self.task.id)
            panel.refresh()
            self._pump(0.25)

        def _postpone_labels(self):
            return [str(child.cget("text"))
                    for child in self._descendants(self.app.panel.inner)
                    if isinstance(child, tk.Label)]

        def test_no_within_row_in_postpone_block(self):
            labels = self._postpone_labels()
            self.assertNotIn(texts.WITHIN_LABEL, labels)
            self.assertNotIn(texts.WITHIN_DAYS_SUFFIX, labels)

        def test_no_period_row_in_postpone_block(self):
            labels = self._postpone_labels()
            self.assertNotIn(texts.PERIOD_LABEL, labels)

        def test_postpone_block_keeps_chips_and_priority(self):
            # сам перенос на месте: быстрые метки и приоритеты живы
            labels = self._postpone_labels()
            self.assertIn(texts.POSTPONE_TITLE, labels)
            self.assertIn(texts.POSTPONE_PRIORITY_LABEL, labels)
            import widgets
            chips = [chip for chip
                     in self._descendants(self.app.panel.inner)
                     if isinstance(chip, widgets.TextChip)]
            chip_texts = [chip.text for chip in chips]
            for key in texts.CHIP_ORDER:
                self.assertIn(texts.CHIP_LABELS[key], chip_texts)


if __name__ == "__main__":
    unittest.main()
