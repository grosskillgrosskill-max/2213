# -*- coding: utf-8 -*-
"""Тесты раунда 34: чистая карточка периодичности и честные границы.

Пользовательские требования раунда:
  — из уведомления о задаче с «Периодичностью» убрана статичная
    подсказка про зелёный и красный кружки: карточка молчит и
    остаётся короткой, а у каждого кружка есть своя всплывающая
    подсказка при наведении;
  — проверены ВСЕ отрисовки: текст не выходит за видимые границы.
    Пойманы и починены два настоящих дефекта вёрстки:
      1) строка расписания в карточке списка («Периодичность:
         каждую неделю — …») была на пару пикселей шире карточки —
         последние символы брились краем; теперь длинные строки
         («Период: с … по …», месячное расписание, подпись времени)
         переносятся честно, а не режутся;
      2) когда строка расписания появлялась в форме ввода, окно
         панели не подстраивало высоту: канва списка сжималась и
         последняя строка подсказки первой вкладки резалась нижним
         краем окна. Теперь окно перекомпоновывается при каждой
         смене строк «Доп. параметров» — и красной строки тоже.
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

import util  # noqa: E402

try:
    import tkinter as tk
    import tkinter.font as tkfont
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


def walk(widget, out):
    for child in widget.winfo_children():
        out.append(child)
        walk(child, out)
    return out


class TestTextsKeptShort(unittest.TestCase):
    """Строки карточки периодичности остаются без подсказки про кнопки."""

    def test_recur_card_hint_removed(self):
        import texts
        # подсказки про кружки остались только у самих кружков —
        # статичного текста для карточки больше не существует
        self.assertFalse(hasattr(texts, "RECUR_CARD_HINT"))
        self.assertIn("по расписанию", texts.RECUR_KEEP_TIP)
        self.assertIn("навсегда", texts.RECUR_STOP_TIP)


if tk is not None and HAVE_DISPLAY:

    class _UiBase(unittest.TestCase):
        """Живое приложение во временной папке."""

        def setUp(self):
            util.set_display_zone(util.pc_zone_offset_min())
            self.data_dir = tempfile.mkdtemp(prefix="napominalka_r34_")
            import main as main_mod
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
            util.set_display_zone(util.MSK_OFFSET_MIN)
            shutil.rmtree(self.data_dir, ignore_errors=True)

        def _pump(self, seconds=0.3):
            end = time.time() + seconds
            while time.time() < end:
                try:
                    self.app.root.update()
                except tk.TclError:
                    return
                time.sleep(0.02)

        def _find_label(self, fragment, root=None):
            widgets = []
            walk(root if root is not None else self.app.panel.inner, widgets)
            for w in widgets:
                if isinstance(w, tk.Label) and fragment in w.cget("text"):
                    return w
            return None

        def _assert_fits(self, label, why):
            """Строка не бреется краем: перенос включён, слова влезают."""
            wrap = int(label.cget("wraplength") or 0)
            self.assertGreater(
                wrap, 0,
                "%s: у строки должен быть честный перенос" % why)
            font = tkfont.Font(font=label.cget("font"))
            for word in label.cget("text").split():
                self.assertLessEqual(
                    font.measure(word), wrap + 2,
                    "%s: слово '%s' длиннее ширины переноса" % (why, word))

        def _list_canvas(self):
            widgets = []
            walk(self.app.panel, widgets)
            for w in widgets:
                if isinstance(w, tk.Canvas) and w.cget("yscrollcommand"):
                    return w
            return None

        def _assert_no_fold(self, why):
            """Список без прокрутки показывает контент целиком."""
            canvas = self._list_canvas()
            self.assertIsNotNone(canvas, "канва списка не найдена")
            box = canvas.bbox("all")
            content = (box[3] - box[1]) if box else 0
            cap = max(240, self.app.panel.winfo_screenheight() - 260)
            if content <= cap:
                self.assertGreaterEqual(
                    canvas.winfo_height() + 1, content,
                    "%s: канва %dpx ниже контента %dpx — низ списка "
                    "срезан нижним краем окна"
                    % (why, canvas.winfo_height(), content))

    class TestPanelRelayoutOnFormGrowth(_UiBase):
        """Строка расписания появилась — окно подстроило высоту."""

        def test_canvas_keeps_content_when_recur_row_shows(self):
            panel = self.app.panel
            panel.show()
            self._pump()
            panel.toggle_input(True)
            panel._toggle_extras()
            self._pump()
            self._assert_no_fold("до выбора периодичности")

            import datetime as dt
            panel._recur_chip_pressed("recur_week")
            self._pump(0.3)
            picker = self.app.pickers[0]
            picker._pick_day(dt.date.today())
            picker._apply()
            self._pump(0.25)
            self.assertIsNotNone(self.app.input_recur)
            # строка расписания видна в форме — подсказка первой
            # вкладки всё равно обязана быть целиком в окне
            self._assert_no_fold("со строкой расписания")

        def test_calendar_note_bottom_inside_window(self):
            # прямая проверка: низ подсказки «…предстоящие.» выше низа окна
            panel = self.app.panel
            panel.show()
            self._pump()
            panel.toggle_input(True)
            panel._toggle_extras()
            self._pump()
            note = self._find_label("предстоящие")
            self.assertIsNotNone(note, "подсказка календаря не найдена")
            import datetime as dt
            panel._recur_chip_pressed("recur_week")
            self._pump(0.3)
            self.app.pickers[0]._pick_day(dt.date.today())
            self.app.pickers[0]._apply()
            self._pump(0.25)
            note = self._find_label("предстоящие")
            bottom = note.winfo_rooty() + note.winfo_height()
            panel_bottom = (panel.winfo_rooty()
                            + panel.winfo_height())
            self.assertLessEqual(
                bottom, panel_bottom + 1,
                "подсказка календаря срезана: низ метки %d, низ окна %d"
                % (bottom, panel_bottom))

        def test_relayout_on_recur_clear(self):
            # снятие крестиком тоже подстраивает окно
            panel = self.app.panel
            panel.show()
            self._pump()
            panel.toggle_input(True)
            panel._toggle_extras()
            self._pump()
            import datetime as dt
            panel._recur_chip_pressed("recur_week")
            self._pump(0.3)
            self.app.pickers[0]._pick_day(dt.date.today())
            self.app.pickers[0]._apply()
            self._pump(0.25)
            panel._clear_recur()
            self._pump(0.25)
            self.assertIsNone(self.app.input_recur)
            self._assert_no_fold("после снятия периодичности")

    class TestCardLinesWrapNotClip(_UiBase):
        """Длинные строки карточек переносятся, а не бреются краем."""

        def _show_active(self):
            panel = self.app.panel
            panel.show()
            panel._switch_tab("active")
            self._pump(0.4)

        def _add_task(self, **kwargs):
            return self.app.add_task_at("Задача раунда 34", "medium", **kwargs)

        def test_week_schedule_line_fits(self):
            self._add_task(recur_kind="week",
                           recur_at=time.time() + 7 * 86400)
            self._show_active()
            label = self._find_label("Периодичность: каждую неделю")
            self.assertIsNotNone(label, "строка расписания не найдена")
            self._assert_fits(label, "строка недельного расписания")

        def test_month_schedule_line_fits(self):
            self._add_task(recur_kind="month",
                           recur_at=time.time() + 31 * 86400)
            self._show_active()
            label = self._find_label("Периодичность: каждый месяц")
            self.assertIsNotNone(label, "строка месячного расписания")
            self._assert_fits(label, "строка месячного расписания")

        def test_far_period_line_fits(self):
            self._add_task(remind_at=time.time() + 86400,
                           period_end=time.time() + 370 * 86400,
                           span_kind="period")
            self._show_active()
            label = self._find_label("Период: с")
            self.assertIsNotNone(label, "строка периода не найдена")
            self._assert_fits(label, "строка дальнего периода")

        def test_time_label_fits(self):
            self._add_task(remind_at=time.time() + 370 * 86400)
            self._show_active()
            label = self._find_label("напомнить")
            self.assertIsNotNone(label, "подпись времени не найдена")
            self._assert_fits(label, "подпись времени")

        def test_toast_status_wraps_not_clips(self):
            # «просрочено — было 20 ноября 2026 г., 12:05» в узком окне:
            # подпись переносится под фактическую ширину строки
            self._add_task(remind_at=time.time() - 40 * 86400)
            self.app.panel.hide()
            self._pump()
            self.app.notifier.check()
            self._pump(0.4)
            toast = self.app.notifier.toast
            self.assertIsNotNone(toast)
            widgets_list = []
            walk(toast, widgets_list)
            status = None
            for w in widgets_list:
                if isinstance(w, tk.Label) \
                        and w.cget("text").startswith("просрочено"):
                    status = w
                    break
            self.assertIsNotNone(status, "подпись просрочки не найдена")
            self._assert_fits(status, "подпись просрочки в уведомлении")

        def test_toast_month_schedule_fits(self):
            # месячное расписание длиннее недельного — карточка тоже
            # не бреется краем
            anchor = time.time() + 31 * 86400
            task = self.app.add_task_at(
                "Оплата связи", "medium", time.time() - 5, None,
                recur_kind="month", recur_at=anchor)
            task.notified = False
            self.app.panel.hide()
            self._pump()
            self.app.notifier.check()
            self._pump(0.4)
            toast = self.app.notifier.toast
            self.assertIsNotNone(toast)
            label = None
            for w in walk(toast, []):
                if isinstance(w, tk.Label) \
                        and "Периодичность: каждый месяц" in w.cget("text"):
                    label = w
                    break
            self.assertIsNotNone(label, "строка месяца не найдена в тосте")
            self._assert_fits(label, "строка месяца в уведомлении")

    class TestOrbTooltipsStay(_UiBase):
        """Про кружки рассказывает наведение — карточка молчит."""

        def test_recur_orbs_have_hover_tips(self):
            import widgets
            anchor = time.time() + 7 * 86400
            task = self.app.add_task_at(
                "Сводка", "medium", time.time() - 5, None,
                recur_kind="week", recur_at=anchor)
            task.notified = False
            self.app.panel.hide()
            self._pump()
            self.app.notifier.check()
            self._pump(0.4)
            toast = self.app.notifier.toast
            self.assertIsNotNone(toast)
            card = toast.cards[task.id]
            orbs = [w for w in walk(card, [])
                    if isinstance(w, widgets.OrbButton)]
            self.assertEqual(len(orbs), 2)
            for orb in orbs:
                self.assertTrue(getattr(orb, "_nap_tip_text", ""))
            # подсказка у зелёного кружка — про расписание
            green = [o for o in orbs if o.kind == "green"][0]
            self.assertIn("по расписанию", green._nap_tip_text)
            # статичного текста про кружки в карточке нет
            body = " ".join(w.cget("text") for w in walk(card, [])
                            if isinstance(w, tk.Label))
            self.assertNotIn("Зелёный кружок", body)
            self.assertNotIn("красный", body)


if __name__ == "__main__":
    unittest.main()
