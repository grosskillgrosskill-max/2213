# -*- coding: utf-8 -*-
"""Тесты раунда 27: время в календаре «Периода» — меню часов и минут.

Пользовательские требования раунда:
  — при выборе «Периода» время подставляется автоматически — текущие
    часы и минуты с часов компьютера, без округления;
  — щелчок по полю «часы» СРАЗУ открывает вертикальное меню: часы
    от 1 до 23 включительно, видно ШЕСТЬ значений, остальные
    прокручиваются колесом мыши; выбранный час ставит минуты «00»;
  — щелчок по полю «минуты» даёт такое же меню с минутами
    по десяткам: 10, 20, 30, 40, 50, 00;
  — свои значения вводятся и с клавиатуры и обрабатываются логично:
    например, 04:52 остаётся 04:52;
  — кнопки-шаги «+» и «−» убраны;
  — строка «Дата 1 января …» заменена форматом
    «Выбрано: с <дата + время> по <дата + время>».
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
import texts  # noqa: E402
import util  # noqa: E402

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestTypedTimeValue(unittest.TestCase):
    """Свободный ввод с клавиатуры — логичная обработка."""

    def test_hours_and_minutes_pass_through(self):
        # «04:52» — честные 4 часа и 52 минуты, без округления к десяткам
        self.assertEqual(calendar_picker.typed_time_value("04", 0, 23), 4)
        self.assertEqual(calendar_picker.typed_time_value("52", 0, 59), 52)
        self.assertEqual(calendar_picker.typed_time_value("00", 0, 23), 0)
        self.assertEqual(calendar_picker.typed_time_value("23", 0, 23), 23)

    def test_out_of_range_clamped(self):
        self.assertEqual(calendar_picker.typed_time_value("25", 0, 23), 23)
        self.assertEqual(calendar_picker.typed_time_value("99", 0, 59), 59)

    def test_garbage_and_empty_are_none(self):
        self.assertIsNone(calendar_picker.typed_time_value("", 0, 23))
        self.assertIsNone(calendar_picker.typed_time_value("ab", 0, 59))
        self.assertIsNone(calendar_picker.typed_time_value(None, 0, 59))

    def test_extra_digits_keep_last_two(self):
        # три цифры — поле двузначное, остаются последние две
        self.assertEqual(calendar_picker.typed_time_value("149", 0, 59), 49)
        self.assertEqual(calendar_picker.field_digits("1a4b9"), "49")
        self.assertEqual(calendar_picker.field_digits(""), "")


class TestPickerTextsR27(unittest.TestCase):
    """Тексты раунда: меню, формат «Выбрано: с … по …», без шага 10."""

    def test_minute_menu_order(self):
        # десятки в том порядке, как просили: 10 20 30 40 50 00
        self.assertEqual(texts.PICKER_MINUTES,
                         ("10", "20", "30", "40", "50", "00"))

    def test_step_ten_gone(self):
        # шаг «10 минут» и округление больше не нужны
        self.assertFalse(hasattr(texts, "PICKER_MINUTE_STEP"))
        self.assertFalse(hasattr(calendar_picker, "snap_minutes"))

    def test_summary_formats(self):
        # строка выбора — ровно этот формат: дата и время у обоих концов
        self.assertEqual(texts.PICKER_RANGE_SUMMARY,
                         "Выбрано: с {start} по {end}")
        self.assertTrue(texts.PICKER_ANCHOR_SUMMARY.startswith("Выбрано: с "))
        self.assertIn("укажите вторую", texts.PICKER_ANCHOR_SUMMARY)
        # прежней строки «Дата … выбрана» больше нет
        self.assertNotIn("Дата", texts.PICKER_ANCHOR_SUMMARY)
        # подсказки полей говорят и про меню, и про клавиатуру
        self.assertIn("меню", texts.PICKER_HOUR_TIP)
        self.assertIn("клавиатуры", texts.PICKER_HOUR_TIP)
        self.assertIn("меню", texts.PICKER_MINUTE_TIP)
        self.assertIn("клавиатуры", texts.PICKER_MINUTE_TIP)


if tk is not None and HAVE_DISPLAY:

    class TestPickerTimeUi(unittest.TestCase):
        """Живое окно пикера: автозаполнение, меню, клавиатура."""

        @staticmethod
        def _descendants(widget):
            out = []
            for child in widget.winfo_children():
                out.append(child)
                out.extend(TestPickerTimeUi._descendants(child))
            return out

        def setUp(self):
            self.data_dir = tempfile.mkdtemp(prefix="napominalka_r27_")
            import main as main_mod
            self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
            self.app.settings["hide_delay_sec"] = 9999
            self.picker = None
            self.picked = []

        def tearDown(self):
            if self.picker is not None:
                try:
                    if self.picker.winfo_exists():
                        self.picker.close()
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

        def _pump(self, seconds):
            deadline = time.time() + seconds
            while time.time() < deadline:
                try:
                    self.app.root.update()
                    if self.picker is not None and self.picker.winfo_exists():
                        self.picker.update()
                except (tk.TclError, RuntimeError):
                    return
                time.sleep(0.03)

        def _make_picker(self):
            self.picker = calendar_picker.DatePicker(
                self.app, self.app.panel,
                lambda ts, end: self.picked.append((ts, end)))
            self._pump(0.2)
            return self.picker

        def _flat_icons(self, widget):
            import widgets
            return [button.icon for button in self._descendants(widget)
                    if isinstance(button, widgets.FlatButton)]

        # --- время подставляется само ---
        def test_current_time_autofilled(self):
            picker = self._make_picker()
            before = calendar_picker.wall_now()
            after = calendar_picker.wall_now()
            # ровно текущие часы и минуты — без округления к десяткам
            self.assertIn((picker._hour, picker._minute),
                          {(before.hour, before.minute),
                           (after.hour, after.minute)})
            self.assertEqual(picker._hour_var.get(),
                             "{0:02d}".format(picker._hour))
            self.assertEqual(picker._minute_var.get(),
                             "{0:02d}".format(picker._minute))

        # --- кнопок-шагов больше нет ---
        def test_step_buttons_gone(self):
            picker = self._make_picker()
            self.assertNotIn("plus", self._flat_icons(picker))
            self.assertNotIn("minus", self._flat_icons(picker))
            for name in ("_hour_up", "_hour_down", "_minute_up",
                         "_minute_down"):
                self.assertFalse(hasattr(picker, name), name)

        # --- меню часов: 6 строк, скролл, «00» в минутах ---
        def test_hour_menu_shows_six_and_scrolls(self):
            picker = self._make_picker()
            picker._hour = 10
            picker._minute = 37
            picker._sync_time_fields()
            picker._open_time_menu("hour")
            self._pump(0.1)
            menu = picker._time_menu
            self.assertIsNotNone(menu)
            # видно РОВНО шесть значений, первое — текущий час
            self.assertEqual(menu.row_texts(),
                             ["10", "11", "12", "13", "14", "15"])
            # остальное прокручивается — вниз и вверх
            menu._scroll(1)
            self.assertEqual(menu.row_texts()[0], "11")
            menu.event_generate("<Button-5>")      # колесо вниз (X11)
            self._pump(0.05)
            self.assertEqual(menu.row_texts()[0], "12")
            menu.event_generate("<MouseWheel>", delta=-120)  # Windows
            self._pump(0.05)
            self.assertEqual(menu.row_texts()[0], "13")
            menu.event_generate("<Button-4>")       # колесо вверх (X11)
            self._pump(0.05)
            self.assertEqual(menu.row_texts()[0], "12")
            # меню открывается и от щелчка по полю — курсор в поле,
            # меню уже тут
            picker._close_time_menu()
            picker._hour_entry.event_generate("<Button-1>")
            self._pump(0.15)
            self.assertIsNotNone(picker._time_menu)

        def test_hour_menu_last_is_23(self):
            picker = self._make_picker()
            picker._hour = 23
            picker._open_time_menu("hour")
            menu = picker._time_menu
            # последовательность от 1 до 23 включительно: докрутили до конца
            menu._scroll(50)
            self.assertEqual(menu.row_texts()[-1], "23")
            self.assertEqual(len([text for text in menu.row_texts()
                                 if text]), 6)

        def test_hour_pick_zeros_minutes(self):
            picker = self._make_picker()
            picker._hour = 10
            picker._minute = 37
            picker._open_time_menu("hour")
            menu = picker._time_menu
            # выбираем час щелчком по строке меню
            menu._click(menu._rows[2])
            self._pump(0.05)
            self.assertEqual(picker._hour, 12)
            # минуты «00» проставились автоматически — начало часа
            self.assertEqual(picker._minute, 0)
            self.assertEqual(picker._minute_var.get(), "00")
            # после выбора меню закрыто
            self.assertIsNone(picker._time_menu)

        def test_hour_menu_opens_on_focus(self):
            picker = self._make_picker()
            picker._hour = 14
            picker._hour_entry.focus_set()
            self._pump(0.2)
            menu = picker._time_menu
            self.assertIsNotNone(menu)
            self.assertEqual(menu.row_texts()[0], "14")
            # Esc закрывает меню, но не окно пикера
            picker._hour_entry.event_generate("<Escape>")
            self._pump(0.1)
            self.assertIsNone(picker._time_menu)
            self.assertTrue(picker.winfo_exists())
            # Esc без меню закрывает окно — прежнее поведение
            picker._hour_entry.event_generate("<Escape>")
            self._pump(0.15)
            self.assertFalse(picker.winfo_exists())

        # --- меню минут: десятки 10..50, 00 ---
        def test_minute_menu_tens(self):
            picker = self._make_picker()
            picker._minute = 37
            picker._open_time_menu("minute")
            self._pump(0.1)
            menu = picker._time_menu
            self.assertEqual(menu.row_texts(),
                             ["10", "20", "30", "40", "50", "00"])
            # выбор «30» из меню
            menu._click(menu._rows[2])
            self._pump(0.05)
            self.assertEqual(picker._minute, 30)
            self.assertIsNone(picker._time_menu)

        # --- клавиатура: свои значения, логичная обработка ---
        def test_keyboard_values_kept_verbatim(self):
            picker = self._make_picker()
            picker._hour_var.set("04")
            picker._on_hour_key()
            self.assertEqual(picker._hour, 4)
            picker._minute_var.set("52")
            picker._on_minute_key()
            # 52 остаётся 52 — никакой округлости к десяткам
            self.assertEqual(picker._minute, 52)
            # выход за диапазон ограничивается, мусор не ломает
            picker._minute_var.set("99")
            picker._on_minute_key()
            self.assertEqual(picker._minute, 59)
            picker._hour_var.set("25")
            picker._on_hour_key()
            self.assertEqual(picker._hour, 23)
            picker._hour_var.set("")
            picker._on_hour_key()
            self.assertEqual(picker._hour, 23)

        def test_focus_out_normalizes_fields(self):
            picker = self._make_picker()
            picker._hour_var.set("7")
            picker._on_hour_key()
            picker._hour_entry.event_generate("<FocusOut>")
            self._pump(0.3)
            self.assertEqual(picker._hour_var.get(), "07")
            # меню при этом прикрылось
            self.assertIsNone(picker._time_menu)

        # --- строка выбора: «Выбрано: с … по …» с датами и временем ---
        def test_summary_speaks_chosen_range_with_time(self):
            picker = self._make_picker()
            picker._hour = 14
            picker._minute = 30
            picker._sync_time_fields()
            first = datetime.date(2026, 6, 23)
            second = datetime.date(2029, 10, 15)
            picker._pick_day(first)
            anchor = str(picker._summary.cget("text"))
            self.assertTrue(anchor.startswith("Выбрано: с "))
            self.assertIn("по —", anchor)
            self.assertIn("укажите вторую", anchor)
            self.assertIn("14:30", anchor)
            picker._pick_day(second)
            summary = str(picker._summary.cget("text"))
            expected = texts.PICKER_RANGE_SUMMARY.format(
                start=picker._moment_label(first),
                end=picker._moment_label(second))
            self.assertEqual(summary, expected)
            # время показано у ОБОИХ концов
            self.assertEqual(summary.count("14:30"), 2)
            self.assertIn(" по ", summary)

        def test_empty_summary_still_invites_two_dates(self):
            picker = self._make_picker()
            self.assertEqual(str(picker._summary.cget("text")),
                             texts.PICKER_EMPTY_SUMMARY)

        # --- меню закрывается, когда щёлкают даты и кнопки ---
        def test_menu_closes_on_day_click(self):
            picker = self._make_picker()
            picker._open_time_menu("hour")
            self.assertIsNotNone(picker._time_menu)
            picker._pick_day(calendar_picker.wall_now().date()
                             + datetime.timedelta(days=1))
            self.assertIsNone(picker._time_menu)

        # --- применение: минуты проходят в напоминание как есть ---
        def test_apply_keeps_custom_minutes(self):
            picker = self._make_picker()
            wall = calendar_picker.wall_now()
            start_date = wall.date() + datetime.timedelta(days=1)
            end_date = wall.date() + datetime.timedelta(days=3)
            picker._pick_day(end_date)
            picker._pick_day(start_date)
            hour = (wall.hour + 1) % 24
            picker._hour = hour
            picker._minute = 52
            picker._sync_time_fields()
            picker._apply()
            self._pump(0.15)
            self.assertEqual(len(self.picked), 1)
            remind_at, period_end = self.picked[0]
            # свои «:52» дожили до напоминания без округления
            self.assertEqual(util.zone_stamp("%H:%M", remind_at),
                             "{0:02d}:52".format(hour))
            # конец периода — прежний: последний день целиком, до 23:59
            self.assertEqual(
                util.zone_stamp("%d.%m.%Y %H:%M", period_end),
                "{0:02d}.{1:02d}.{2} 23:59".format(
                    end_date.day, end_date.month, end_date.year))


if __name__ == "__main__":
    unittest.main()
