# -*- coding: utf-8 -*-
"""Тесты раунда 32: вкладка «Активные» не прячет панель; календарь
«Периода» — единое целое с приложением; метка периода — «изменить»;
«Период» и «В течении» — только при создании задачи.

Пользовательские требования раунда:
  — переход по вкладкам в «Активные» ИНОГДА прятал панель, как будто
    щёлкнули мимо приложения: щелчок по вкладке переставляет окно
    в центр экрана, окно уходит из-под курсора — и глобальный
    «щелчок» закрывал панель. Теперь ближайшие мгновения после
    программного перемещения панели её не прячут;
  — календарь «Периода» открывается у курсора, но его можно
    переносить мышкой — а нужно «нечто единое с приложением»:
    теперь окно без рамки и заголовка, как панель и уведомления,
    перетащить его невозможно;
  — при ошибке в дате начала или конца даты будто «выкалывались»
    из периода — теперь любой щелчок по другой дате тут же начинает
    выбор НОВОГО периода: период всегда един, переоткрывать
    календарь не нужно;
  — щелчок по метке выбранного периода стирал его — теперь это
    «изменить»: календарь открывается снова с прежним выбором,
    а снимается период крестиком;
  — строки «Период» и «В течении» завелись в уведомлении о
    задаче-сроке и в переносе карточки — теперь их нет: период
    и «в течении» задаются ИСКЛЮЧИТЕЛЬНО при создании задачи.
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
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestMoveGraceSeconds(unittest.TestCase):
    """Отсрочка «щелчка мимо» после перемещения панели."""

    def test_grace_is_reasonably_short(self):
        # отсрочка должна быть: доли секунды — щелчок по вкладке
        # успевает «доехать» до проверки, но ожидание панели
        # человеком незаметно
        import main
        self.assertGreaterEqual(main.App.MOVE_GRACE_SEC, 0.5)
        self.assertLessEqual(main.App.MOVE_GRACE_SEC, 2.0)


class TestPeriodTexts(unittest.TestCase):
    """Подсказки метки периода: щелчок — «изменить», крестик — снять."""

    def test_chip_tip_speaks_of_change(self):
        self.assertIn("Щелчок", texts.PERIOD_SET_TIP)
        self.assertIn("календар", texts.PERIOD_SET_TIP)
        # «снимает выбор» из подсказки ушло: метка больше не стирается
        self.assertNotIn("снимает", texts.PERIOD_SET_TIP)

    def test_clear_tip_exists(self):
        self.assertTrue(texts.PERIOD_CLEAR_TIP.strip())


if tk is not None and HAVE_DISPLAY:

    class _UiBase(unittest.TestCase):
        """Живое приложение во временной папке."""

        def setUp(self):
            util.set_display_zone(util.pc_zone_offset_min())
            self.data_dir = tempfile.mkdtemp(prefix="napominalka_r32_")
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

        @staticmethod
        def _labels(window):
            out = []
            for child in window.winfo_children():
                if isinstance(child, tk.Label):
                    out.append(str(child.cget("text")))
                out.extend(_UiBase._labels(child))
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

        def _make_picker(self, anchor, initial=None):
            picked = []
            picker = calendar_picker.DatePicker(
                self.app, anchor, lambda ts, end: picked.append((ts, end)),
                initial=initial)
            self.pickers.append(picker)
            self._pump(0.25)
            return picker, picked

    class TestTabClickKeepsPanel(_UiBase):
        """Щелчок по вкладке не прячет панель, даже когда окно
        уезжает из-под курсора возвращением в центр экрана."""

        def _fill_tasks(self, count=10):
            for index in range(count):
                self.app.add_task("Задача номер {0} с текстом".format(
                    index + 1), "medium", "2h")

        def _fake_click(self, times=1):
            """Сымитировать глобальный щелчок: настоящий ClickWatcher
            гасит флаг при первом же опросе — здесь то же самое."""
            queue = [True] * times
            real = self.app.click_watcher.click_since_last_check

            def clicked():
                return bool(queue) and queue.pop(0) is not False
            self.addCleanup(
                lambda: setattr(
                    self.app.click_watcher, "click_since_last_check",
                    real))
            self.app.click_watcher.click_since_last_check = clicked

        def _fake_pointer(self, x, y):
            real_px = self.app.root.winfo_pointerx
            real_py = self.app.root.winfo_pointery
            self.addCleanup(lambda: setattr(
                self.app.root, "winfo_pointerx", real_px))
            self.addCleanup(lambda: setattr(
                self.app.root, "winfo_pointery", real_py))
            self.app.root.winfo_pointerx = lambda: x
            self.app.root.winfo_pointery = lambda: y

        def test_switch_tab_marks_window_move(self):
            # высота вкладок разная: смена вкладки переставляет окно —
            # приложение отмечает перемещение
            self._fill_tasks()
            panel = self.app.panel
            panel.show()
            panel._switch_tab("active")
            self._pump(0.3)
            self.app.panel_moved_at = 0.0
            panel._switch_tab("tags")
            self._pump(0.3)
            self.assertLess(time.time() - self.app.panel_moved_at, 1.0)

        def test_click_right_after_move_keeps_panel(self):
            # сценарий жалобы: щёлкнул по вкладке — окно уехало в центр,
            # курсор остался снаружи; глобальный щелчок зарегистрирован,
            # но панель НЕ прячется
            self._fill_tasks()
            panel = self.app.panel
            panel.show()
            panel._switch_tab("active")
            self._pump(0.3)
            panel._switch_tab("tags")
            self._pump(0.1)
            self.assertTrue(panel.visible)
            # курсор — далеко слева, панель прижата к правому краю:
            # после перецентровки он точно вне окна
            self._fake_pointer(120, 100)
            self._fake_click(times=3)
            for _ in range(3):
                self.app._poll()
                self._pump(0.05)
            self.assertTrue(panel.visible)

        def test_click_after_grace_still_hides_panel(self):
            # отсрочка — только на ближайшие мгновения: настоящий
            # щелчок мимо по-прежнему закрывает панель
            panel = self.app.panel
            panel.show()
            self._pump(0.3)
            self.app.panel_moved_at = time.time() - 10.0
            self._fake_pointer(120, 100)
            self._fake_click(times=2)
            for _ in range(2):
                self.app._poll()
                self._pump(0.05)
            self.assertFalse(panel.visible)

        def test_honest_outside_click_hides_panel(self):
            # без недавнего перемещения поведение прежнее: панель
            # прячется сразу после щелчка мимо — эта функция
            # автоскрытия не сломана
            panel = self.app.panel
            panel.show()
            self._pump(0.3)
            self.app.panel_moved_at = 0.0
            self._fake_pointer(120, 100)
            self._fake_click()
            self.app._poll()
            self._pump(0.05)
            self.assertFalse(panel.visible)

    class TestPickerIsUnified(_UiBase):
        """Календарь «Периода» — одно целое с приложением: без рамки
        и заголовка диспетчера окон, как панель и уведомления."""

        def test_picker_has_no_window_frame(self):
            anchor = self._anchor_at(700, 300)
            picker, _picked = self._make_picker(anchor)
            self.assertTrue(bool(picker.overrideredirect()))
            self.assertTrue(bool(self.app.panel.overrideredirect()))

        def test_escape_still_closes(self):
            anchor = self._anchor_at(700, 300)
            picker, _picked = self._make_picker(anchor)
            picker.event_generate("<Escape>")
            self._pump(0.15)
            self.assertFalse(picker.winfo_exists())
            self.assertEqual(self.app.pickers, [])

        def test_open_with_initial_period(self):
            # «изменить период»: календарь открывается с прежним
            # выбором — месяц начала, обе даты, прежнее время
            start = datetime.datetime.now() + datetime.timedelta(days=3)
            end = start + datetime.timedelta(days=4)
            start_ts = start.replace(hour=14, minute=30).timestamp()
            end_ts = end.replace(hour=23, minute=59).timestamp()
            anchor = self._anchor_at(700, 300)
            picker, _picked = self._make_picker(
                anchor, initial=(start_ts, end_ts))
            start_date = datetime.datetime.fromtimestamp(start_ts).date()
            end_date = datetime.datetime.fromtimestamp(end_ts).date()
            self.assertEqual(picker._range, (start_date, end_date))
            self.assertIsNone(picker._anchor)
            self.assertEqual(picker._view_month, start_date.month)
            self.assertEqual(picker._view_year, start_date.year)
            self.assertIn("Выбрано:", str(picker._summary.cget("text")))

    class TestPeriodChipOpensCalendar(_UiBase):
        """Метка выбранного периода: щелчок — «изменить» в календаре,
        крестик — снять; сама метка ничего не стирает."""

        def _open_input_with_period(self):
            panel = self.app.panel
            panel.show()
            panel.toggle_input(True)
            # раунд 33: строка «Периода» — в «Доп. параметрах»;
            # метка периода нужна тесту видимой — раскрываем блок
            panel._toggle_extras()
            self._pump(0.2)
            self.start_ts, self.end_ts = scheduler.within_days_span(4)
            # честный период через метки времени на 4 дня вперёд
            self.app.input_period = (self.start_ts, self.end_ts)
            panel._sync_period_state()
            self._pump(0.1)
            return panel

        def _period_chip(self, panel):
            import widgets
            chips = [chip for chip
                     in self._descendants(panel.input_frame)
                     if isinstance(chip, widgets.TextChip)
                     and chip.key == "period"]
            self.assertEqual(len(chips), 1)
            return chips[0]

        def test_chip_click_opens_picker_with_period(self):
            panel = self._open_input_with_period()
            chip = self._period_chip(panel)
            chip.event_generate("<Button-1>")
            self._pump(0.25)
            self.assertEqual(len(self.app.pickers), 1)
            picker = self.app.pickers[0]
            self.assertIsNotNone(picker._range)
            # период на месте — метка его не стёрла
            self.assertIsNotNone(self.app.input_period)
            # подсказка метки говорит про изменение, не про снятие
            self.assertIn("календар", texts.PERIOD_SET_TIP)

        def test_chip_click_apply_new_period(self):
            panel = self._open_input_with_period()
            chip = self._period_chip(panel)
            chip.event_generate("<Button-1>")
            self._pump(0.25)
            picker = self.app.pickers[0]
            self.pickers.append(picker)
            wall = calendar_picker.wall_now()
            first = wall.date() + datetime.timedelta(days=10)
            last = wall.date() + datetime.timedelta(days=12)
            picker._pick_day(first)
            picker._pick_day(last)
            self.assertEqual(picker._range, (first, last))
            picker._apply()
            self._pump(0.2)
            # новый период лёг в строку создания задачи
            self.assertIsNotNone(self.app.input_period)
            new_start, new_end = self.app.input_period
            self.assertGreater(new_start, time.time() + 9 * 86400)

        def test_chip_click_cancel_keeps_period(self):
            panel = self._open_input_with_period()
            chip = self._period_chip(panel)
            chip.event_generate("<Button-1>")
            self._pump(0.25)
            picker = self.app.pickers[0]
            picker.close()
            self._pump(0.15)
            # отмена — прежний период жив
            self.assertIsNotNone(self.app.input_period)
            self.assertEqual(self.app.pickers, [])
            labels = self._labels(panel.input_frame)
            self.assertTrue(any("по" in text for text in labels))

        def test_cross_icon_clears_period(self):
            import widgets
            panel = self._open_input_with_period()
            # свежесозданный крестик должен успеть отрисоваться:
            # синтетический щелчок доходит только до настоящего окна
            panel.update_idletasks()
            self._pump(0.2)
            frame = panel._period_state
            crosses = [child for child in frame.winfo_children()
                       if isinstance(child, widgets.FlatButton)
                       and child.icon == "close"]
            self.assertEqual(len(crosses), 1)
            crosses[0].event_generate("<Button-1>")
            self._pump(0.15)
            self.assertIsNone(self.app.input_period)
            # метка вернулась к тихой «с … по …»
            self.assertIn(texts.PERIOD_CHIP, self._labels(panel.input_frame))

    class TestNotifySpanCardPlain(_UiBase):
        """Уведомление о задаче-сроке — как об обычной задаче:
        ни «Периода», ни «В течении», ни подсказки о повторе."""

        def test_span_card_has_no_period_lines(self):
            now = time.time()
            for kind in ("within", "period"):
                self.app.add_task_at(
                    "{0} срок".format(kind), "medium", now - 5, None,
                    period_end=now + 2 * 86400, span_kind=kind)
            self.app.notifier.check()
            self._pump(0.3)
            toast = self.app.notifier.toast
            self.assertIsNotNone(toast)
            self.assertEqual(len(toast.cards), 2)
            for card in toast.cards.values():
                labels = " ".join(self._labels(card))
                self.assertNotIn("В течении:", labels)
                self.assertNotIn("Период:", labels)
                self.assertNotIn("срок включительно", labels)
            # автоуход карточек срока работает, как раньше
            for task_id in toast.cards:
                self.assertIn(task_id, toast._span_deadlines)


if __name__ == "__main__":
    unittest.main()
