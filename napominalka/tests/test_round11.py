# -*- coding: utf-8 -*-
"""Тесты раунда 11 (второй заход): переходы без рывков, как в Windows.

Первая попытка решала мигание при переходах анимацией Tk (въезд
списка сдвигом и подгонка размера окна шагами) — Tk перерисовывает
такие вещи заметными рывками, поэтому анимация убрана полностью:

1. Смена вкладок, фильтров и перспектив — мгновенный обмен одним
   кадром: список собирается в невидимой рамке, прежний убирается
   той же парой команд, окно сразу принимает итоговый размер.
   Никаких промежуточных состояний и никаких `_slide_state`.
2. Открытие и закрытие окон (панель, напоминание, настройки) —
   мягкое проявление прозрачностью, как у окон Windows; без
   поддержки прозрачности всё работает мгновенно.
3. Ряд вкладок не перекладывается без изменений (не мигает), тот же
   текст вкладки не перерисовывает её.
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

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestInstantTransitions(unittest.TestCase):
    """Переключение вкладок и фильтров: один кадр, без анимации."""

    @classmethod
    def setUpClass(cls):
        if tk is None or not HAVE_DISPLAY:
            raise unittest.SkipTest("нет tkinter или графической среды")

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r11_")
        import main as main_mod
        self.main = main_mod
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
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

    def _pump(self, seconds, condition=None):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self.app.root.update()
            if condition is not None and condition():
                return True
            time.sleep(0.03)
        self.app.root.update()
        return False if condition is not None else True

    # ---------- анимационной механики больше нет ----------

    def test_no_step_animation_machinery(self):
        panel = self.app.panel
        self.assertFalse(hasattr(panel, "_slide_state"),
                         "въезд списка не убран")
        self.assertFalse(hasattr(panel, "_geo_anim"),
                         "пошаговая подгонка размера не убрана")

    # ---------- невидимая постройка и обмен одним кадром ----------

    def test_refresh_swaps_offscreen_and_cleans_up(self):
        panel = self.app.panel
        self.app.add_task("Первая задача", "high")
        panel.refresh()
        self.app.root.update()
        first_inner, first_item = panel.inner, panel._list_item

        self.app.add_task("Вторая задача", "medium")
        old_inner, old_item = panel.inner, panel._list_item
        panel.refresh()
        self.app.root.update()

        # прежняя рамка убрана, список — новая рамка и новый элемент
        self.assertFalse(old_inner.winfo_exists())
        self.assertIsNot(panel.inner, old_inner)
        self.assertIsNot(panel._list_item, old_item)
        self.assertIsNotNone(first_item)  # id первого списка не потерялся
        # на холсте ровно один window-элемент — ничего не копится
        self.assertEqual(len(panel.list_canvas.find_all()), 1)
        # обе карточки — в живой рамке
        self.assertEqual(len(panel.inner.winfo_children()), 2)

    def test_rapid_tab_switches_leave_no_leftovers(self):
        panel = self.app.panel
        for i in range(3):
            self.app.add_task("Задача {0}".format(i), "low")
        panel.show()
        self._pump(0.05)
        for key in ("active", "completed", "tags", "calendar", "active"):
            panel._switch_tab(key)
            self.app.root.update()
        # мгновенный обмен: и сразу, и после прокрутки цикла — ровно
        # один список, стоящий в начале координат
        self.assertEqual(len(panel.list_canvas.find_all()), 1,
                         "холст хранит больше одного списка")
        coords = panel.list_canvas.coords(panel._list_item)
        self.assertEqual((coords[0], coords[1]), (0.0, 0.0))
        self._pump(0.2)
        self.assertEqual(len(panel.list_canvas.find_all()), 1)
        coords = panel.list_canvas.coords(panel._list_item)
        self.assertEqual((coords[0], coords[1]), (0.0, 0.0))

    def test_cal_view_and_completed_filter_switch_instantly(self):
        panel = self.app.panel
        self.app.add_task("Задача номер один", "medium")
        panel.show()
        panel._switch_tab("calendar")
        self._pump(0.1)

        before = panel.inner
        panel._switch_cal_view("week")
        self.app.root.update()
        self.assertIsNot(panel.inner, before)   # содержимое обменено
        self.assertEqual(len(panel.list_canvas.find_all()), 1)
        before = panel.inner
        panel._switch_cal_view("today")
        self.app.root.update()
        self.assertIsNot(panel.inner, before)
        self.assertEqual(len(panel.list_canvas.find_all()), 1)

        panel._switch_tab("completed")
        self._pump(0.1)
        before = panel.inner
        panel._switch_completed_filter("done")
        self.app.root.update()
        self.assertIsNot(panel.inner, before)
        before = panel.inner
        panel._switch_completed_filter("meetings")
        self.app.root.update()
        self.assertIsNot(panel.inner, before)
        self.assertEqual(len(panel.list_canvas.find_all()), 1)

    # ---------- размер окна: сразу итоговый ----------

    def test_tab_switch_sets_geometry_at_once(self):
        """Смена вкладки ставит окно в итоговый размер мгновенно:
        никаких «на полпути» — Tk рисует пошаговые подгонки рывками,
        их больше нет."""
        panel = self.app.panel
        long_text = ("Очень длинное наименование задачи, от которого "
                     "карточка становится высокой, " * 3)
        for i in range(8):
            self.app.add_task("{0} {1}".format(long_text, i), "medium")
        # панель открывается на «Календаре» — короткая записка,
        # переход к «Активным» заметно растит окно
        panel.show()
        self._pump(0.3)
        before = panel.winfo_height()

        panel._switch_tab("active")
        self.app.root.update()

        # цель — ровно та, что была бы без анимации (формула _layout)
        panel.update_idletasks()
        need = panel.content.winfo_reqheight() + 2
        cap = panel.winfo_screenheight() - 70
        target = max(240, min(need, cap))
        self.assertGreater(target, before + 30,
                           "тест не создал заметной перемены размера")

        # размер — итоговый сразу же, первым же кадром
        self.assertEqual(panel.winfo_height(), target,
                         "окно не встало в итоговый размер одним кадром")
        self._pump(0.2)
        self.assertEqual(panel.winfo_height(), target,
                         "окно не удержало итоговый размер")

    def test_plain_refresh_keeps_geometry_stable(self):
        """Правка данных (не переход!) тоже ставит геометрию сразу:
        прокрутка и измерения не должны ловить окно «на полпути»."""
        panel = self.app.panel
        self.app.add_task("Первая", "high")
        panel.show()
        panel._switch_tab("active")
        self._pump(0.3)
        self.app.add_task("Вторая задача с длинным описанием " * 2, "medium")
        self.app.root.update()
        panel.update_idletasks()
        need = panel.content.winfo_reqheight() + 2
        cap = panel.winfo_screenheight() - 70
        target = max(240, min(need, cap))
        self.assertEqual(panel.winfo_height(), target)
        self._pump(0.2)

    # ---------- ряд вкладок не дёргается без изменений ----------

    def test_pack_tab_rows_keeps_rows_when_unchanged(self):
        panel = self.app.panel
        self.app.add_task("Одна задача", "high")
        panel.refresh()
        self.app.root.update()
        self.assertIsNotNone(panel._tab_pack_sig)
        rows_before = list(panel._tab_rows)

        panel.refresh()
        self.app.root.update()
        # раскладка не изменилась — те же строки, тот же отпечаток
        self.assertEqual(rows_before, panel._tab_rows)
        sig_before = panel._tab_pack_sig
        panel.refresh()
        self.assertEqual(panel._tab_pack_sig, sig_before)

    def test_tab_chip_set_text_same_text_no_redraw(self):
        import widgets
        chip = widgets.TabChip(self.app.root, "Активные (1)", key="active")
        calls = []
        original_draw = chip.draw
        chip.draw = lambda: calls.append(1)
        try:
            chip.set_text("Активные (1)")     # тот же текст
            self.assertEqual(calls, [])
            chip.set_text("Активные (2)")     # текст изменился
            self.assertEqual(calls, [1])
        finally:
            chip.draw = original_draw
            chip.destroy()


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestWindowFades(unittest.TestCase):
    """Открытие и закрытие окон — как в Windows: мягкое проявление."""

    @classmethod
    def setUpClass(cls):
        if tk is None or not HAVE_DISPLAY:
            raise unittest.SkipTest("нет tkinter или графической среды")

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_fade_")
        import main as main_mod
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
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

    def _pump(self, seconds, condition=None):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self.app.root.update()
            if condition is not None and condition():
                return True
            time.sleep(0.03)
        self.app.root.update()
        return False if condition is not None else True

    # ---------- панель ----------

    def test_panel_fades_in_on_show(self):
        panel = self.app.panel
        supported = panel.fader.supported()
        panel.show()
        if supported:
            # окно открылось невидимым и только проявляется
            self.assertLess(panel.fader._alpha, 1.0,
                           "проявление не началось с невидимого состояния")
        self.assertTrue(panel.visible)
        self._pump(0.5, condition=lambda: panel.fader._job is None)
        self.assertIsNone(panel.fader._job)
        self.assertEqual(panel.fader._alpha, 1.0)
        self.assertEqual(len(panel.list_canvas.find_all()), 1)

    def test_panel_fades_out_on_hide(self):
        panel = self.app.panel
        self.app.add_task("Задача", "low")
        panel.show()
        self._pump(0.3)
        panel.hide()
        self.assertFalse(panel.visible)   # сразу: панель уже «ушла»
        self._pump(0.5, condition=lambda: not panel.winfo_viewable())
        self.assertFalse(panel.winfo_viewable())
        # прозрачность возвращена к норме, задач-«хвостов» нет
        self.assertEqual(panel.fader._alpha, 1.0)
        self.assertIsNone(panel.fader._job)
        self.assertIsNone(panel.fader._state)

    def test_rapid_show_hide_show_is_clean(self):
        panel = self.app.panel
        panel.show()
        panel.hide()
        panel.show()
        panel.hide()
        panel.show()
        self._pump(0.6, condition=lambda: panel.fader._job is None)
        self.assertTrue(panel.visible)
        self.assertEqual(panel.fader._alpha, 1.0)
        self.assertIsNone(panel.fader._job)
        self.assertEqual(len(panel.list_canvas.find_all()), 1)
        panel.hide()
        self._pump(0.5, condition=lambda: not panel.winfo_viewable())
        self.assertFalse(panel.winfo_viewable())

    def test_tab_switch_during_fade_is_fine(self):
        panel = self.app.panel
        self.app.add_task("Задача во время проявления", "high")
        panel.show()
        panel._switch_tab("active")   # сразу, не дожидаясь конца проявления
        self.app.root.update()
        self._pump(0.5, condition=lambda: panel.fader._job is None)
        self.assertEqual(panel.fader._alpha, 1.0)
        self.assertEqual(len(panel.list_canvas.find_all()), 1)

    def test_unsupported_alpha_shows_instantly(self):
        """Без прозрачности (старые системы, чужие рабочие столы) панель
        открывается и закрывается мгновенно — эффект необязателен."""
        panel = self.app.panel
        panel.fader._supported = False
        panel.show()
        self.app.root.update()
        self.assertTrue(panel.visible)
        self.assertEqual(panel.fader._alpha, 1.0)
        panel.hide()
        self.app.root.update()
        self.assertFalse(panel.visible)
        self.assertFalse(panel.winfo_viewable())
        panel.fader._supported = None   # вернуть пробу для teardown

    # ---------- окно напоминаний ----------

    def test_toast_fades_in_on_first_appearance_only(self):
        task = self.app.add_task("Напоминание", "medium", "2h")
        task.remind_at = time.time() - 1
        task.notified = False
        self.app.save()
        self.app.notifier.check()
        toast = self.app.notifier.toast
        self.assertIsNotNone(toast)
        if toast.fader.supported():
            self.assertLess(toast.fader._alpha, 1.0)
        self._pump(0.5, condition=lambda: toast.fader._job is None)
        self.assertEqual(toast.fader._alpha, 1.0)

        # новые карточки не перезапускают проявление
        second = self.app.add_task("Ещё одно", "low", "2h")
        second.remind_at = time.time() - 1
        second.notified = False
        self.app.save()
        self.app.notifier.check()
        self.app.root.update()
        self.assertEqual(toast.fader._alpha, 1.0)
        self.assertIsNone(toast.fader._job)
        self.assertIn(second.id, toast.cards)

    def test_toast_dissolves_on_close(self):
        task = self.app.add_task("Одно напоминание", "medium", "2h")
        task.remind_at = time.time() - 1
        task.notified = False
        self.app.save()
        self.app.notifier.check()
        toast = self.app.notifier.toast
        toast._complete(task, False)      # галочка — карточка убрана
        self.assertIsNone(self.app.notifier.toast)   # сразу не числится
        # окно коротко растворяется и убирается
        self._pump(0.6, condition=lambda: not toast.winfo_exists())
        self.assertFalse(toast.winfo_exists())

    def test_toast_double_close_is_safe(self):
        task = self.app.add_task("Одно напоминание", "medium", "2h")
        task.remind_at = time.time() - 1
        task.notified = False
        self.app.save()
        self.app.notifier.check()
        toast = self.app.notifier.toast
        toast.close()
        toast.close()                     # повторный вызов — не ошибка
        self._pump(0.6, condition=lambda: not toast.winfo_exists())
        self.assertFalse(toast.winfo_exists())

    # ---------- окно настроек ----------

    def test_settings_fades_in_and_dissolves_on_close(self):
        self.app.open_settings()
        window = self.app.settings_window
        self.assertIsNotNone(window)
        if window.fader.supported():
            self.assertLess(window.fader._alpha, 1.0)
        self._pump(0.5, condition=lambda: window.fader._job is None)
        self.assertEqual(window.fader._alpha, 1.0)

        window.close()
        self.assertIsNone(self.app.settings_window)  # сразу не числится
        self._pump(0.6, condition=lambda: not window.winfo_exists())
        self.assertFalse(window.winfo_exists())

    def test_settings_double_close_is_safe(self):
        self.app.open_settings()
        window = self.app.settings_window
        window.close()
        window.close()                    # повторный вызов — не ошибка
        self._pump(0.6, condition=lambda: not window.winfo_exists())
        self.assertFalse(window.winfo_exists())


if __name__ == "__main__":
    unittest.main()
