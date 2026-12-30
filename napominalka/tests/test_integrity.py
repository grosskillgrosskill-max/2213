# -*- coding: utf-8 -*-
"""Целостность программы: набор файлов полон, ошибки видны, а не молчат.

Регрессия из жизни: после частичного обновления у пользователя кнопка
«Настройки» молча перестала работать — в папке app не хватало одного
из файлов программы. Эти тесты держат всю защиту: стартовую проверку
набора, видимые ошибки и метку сборки.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestCheckAppModules(unittest.TestCase):
    """Стартовая проверка набора файлов программы."""

    def test_full_set_passes(self):
        import util
        self.assertEqual(util.check_app_modules(), [])

    def test_missing_module_reported_with_reason(self):
        import util
        # settings_ui мог остаться в кэше с прошлого теста — убираем,
        # чтобы проверка честно импортировала его заново
        sys.modules.pop("settings_ui", None)
        # с «испорченным» texts падают оба: сам texts и settings_ui,
        # который его импортирует (раньше роль «зависимости» играл
        # удалённый из программы icswatch)
        with mock.patch.dict(sys.modules, {"texts": None}):
            problems = util.check_app_modules(["texts", "settings_ui"])
        self.assertEqual([name for name, _reason in problems],
                         ["texts", "settings_ui"])
        self.assertIn("texts", problems[0][1])
        self.assertIn("texts", problems[1][1])


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestVisibleErrors(unittest.TestCase):
    """Кнопка «Настройки» больше не умирает молча."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_integrity_")
        import main as main_mod
        import texts
        self.main = main_mod
        self.texts = texts
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        # под Xvfb курсор всегда «вне» панели — выключаем автоскрытие
        self.app.settings["hide_delay_sec"] = 9999

    def tearDown(self):
        try:
            self.app.quit_app()
        except Exception:
            pass
        try:
            self.app.root.destroy()
        except Exception:
            pass
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def test_clean_startup_writes_no_log(self):
        log = os.path.join(self.data_dir, "журнал ошибок.txt")
        self.assertFalse(os.path.exists(log),
                         "при полном наборе старт не должен писать журнал")

    def test_settings_title_shows_build(self):
        app = self.app
        app.open_settings()
        self.assertIsNotNone(app.settings_window)
        self.assertIn(self.texts.APP_BUILD, app.settings_window.title())
        app.settings_window.close()

    def test_open_settings_survives_missing_module(self):
        # как у пользователя с «полуобновлённым» набором: модуль не грузится
        app = self.app
        with mock.patch.dict(sys.modules, {"settings_ui": None}):
            app.open_settings()          # исключение наружу не выходит
        self.assertIsNone(app.settings_window)
        log = os.path.join(self.data_dir, "журнал ошибок.txt")
        self.assertTrue(os.path.exists(log))
        with open(log, encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("settings_ui", content)

    def test_open_settings_shows_dialog_when_not_testing(self):
        # в обычной (не тестовой) среде ошибка видна и на экране
        app = self.app
        env = {k: v for k, v in os.environ.items() if k != "NAPOMINALKA_TEST"}
        with mock.patch.dict(sys.modules, {"settings_ui": None}):
            with mock.patch.dict(os.environ, env, clear=True):
                with mock.patch.object(self.main.messagebox,
                                       "showerror") as show:
                    app.open_settings()
        show.assert_called_once()
        message = show.call_args[0][1]
        self.assertIn("настроек", message)
        self.assertIn("журнал ошибок.txt", message)

    def test_callback_exception_reported(self):
        app = self.app
        self.assertEqual(app.root.report_callback_exception,
                         app._on_callback_exception)
        try:
            raise KeyError("невидимая причина")
        except KeyError as error:
            app._on_callback_exception(KeyError, error, None)
        log = os.path.join(self.data_dir, "журнал ошибок.txt")
        self.assertTrue(os.path.exists(log))
        with open(log, encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("невидимая причина", content)


if __name__ == "__main__":
    unittest.main()
