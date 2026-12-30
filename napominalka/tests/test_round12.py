# -*- coding: utf-8 -*-
"""Тесты раунда 12: веб-Outlook и честное окно справки.

1. Подсчёт строк с переносами (_wrapped_line_count) — без капризов
   Tk: раньше count('displaylines') возвращал кортеж, int() падал,
   окно получало запасные 26 строк без прокрутки — и длинная справка
   молча обрезалась.
2. Окно «Где взять ссылку?» со справкой про VK WorkSpace и веб-Outlook:
   текст длиннее экрана — значит, обязана быть прокрутка, и весь текст
   (включая раздел про OWA) лежит в виджете целиком.
"""
import os
import shutil
import sys
import tempfile
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestWrappedLineCount(unittest.TestCase):
    """Чистый подсчёт строк — без графики."""

    def test_short_lines(self):
        import settings_ui
        self.assertEqual(settings_ui._wrapped_line_count(
            "первая\nвторая", 58), 3)      # две строки да одна запасная

    def test_long_line_wraps(self):
        import settings_ui
        # 7 символов при ширине 3 — три строки: ааа/ааа/а
        self.assertEqual(settings_ui._wrapped_line_count("а" * 7, 3), 4)

    def test_empty_text(self):
        import settings_ui
        self.assertEqual(settings_ui._wrapped_line_count("", 58), 1)

    def test_help_text_needs_scrollbar(self):
        # справка о двух календарях длинная: в окно из 28 строк она
        # не влезает, значит без прокрутки её обрежет
        import settings_ui
        import texts
        need = settings_ui._wrapped_line_count(
            texts.VK_HELP_TEXT, 58)
        self.assertGreater(need, 26)


class TestVkHelpWindow(unittest.TestCase):
    """Окно справки целиком: прокрутка и полный текст на месте."""

    @classmethod
    def setUpClass(cls):
        if tk is None or not HAVE_DISPLAY:
            raise unittest.SkipTest("нет tkinter или графической среды")

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r12_")
        import main as main_mod
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        self.app.settings["hide_delay_sec"] = 9999
        self.app.root.update()

    @staticmethod
    def _descendants(widget):
        """Все потомки виджета (включая внуков) — без порядка."""
        out = []
        for child in widget.winfo_children():
            out.append(child)
            out.extend(TestVkHelpWindow._descendants(child))
        return out

    def tearDown(self):
        try:
            self.app.quit_app()
        except Exception:
            try:
                self.app.root.destroy()
            except Exception:
                pass
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def test_long_help_has_scrollbar_and_full_text(self):
        self.app.open_settings()
        self.app.root.update()
        settings = self.app.settings_window
        settings.update_idletasks()
        settings._vk_show_help()
        self.app.root.update()
        window = settings._vk_help
        window.fader.snap()               # проявить сразу, без анимации
        window.update_idletasks()
        self.app.root.update()

        text_widgets = [child for child
                        in TestVkHelpWindow._descendants(window)
                        if child.winfo_class() == "Text"]
        self.assertEqual(len(text_widgets), 1)
        text_widget = text_widgets[0]
        # окно не обязано сжиматься: тексту нужно ~372 пикселей ширины
        self.assertGreaterEqual(text_widget.winfo_reqwidth(), 300,
                                "текст запросил крошечную ширину — окно "
                                "сожмётся, как в баге с прокруткой внутри "
                                "Text")
        # текст длинный — прокрутка обязана быть (теперь она сосед
        # текста внутри рамки-контейнера)
        scrollbars = [child for child
                      in TestVkHelpWindow._descendants(window)
                      if child.winfo_class() == "Scrollbar"]
        self.assertTrue(
            scrollbars,
            "в длинной справке нет прокрутки")
        # окно получилось не спичечной коробкой
        self.assertGreaterEqual(window.winfo_width(), 300)
        self.assertGreaterEqual(window.winfo_height(), 300)
        # высота окна не раздута
        self.assertLessEqual(int(text_widget.cget("height")), 28)
        # не просто «что-то видно», а листается: диапазон прокрутки есть
        first, last = text_widget.yview()
        self.assertEqual(first, 0.0)
        self.assertLess(last, 0.95, "справка не помещается — но не листается")
        # весь текст в виджете, включая раздел про веб-Outlook
        content = text_widget.get("1.0", "end")
        self.assertIn("СПОСОБ 2. ВЕБ-OUTLOOK", content)
        self.assertIn("Публикация календаря", content)
        self.assertIn("Поэтому CalDAV — первый способ", content)
        # раунд 13: объяснение ссылок с «#…», самопроверка ссылки
        # в инкогнито и вариант раздела в новых OWA
        self.assertIn("#…", content)
        self.assertIn("инкогнито", content)
        self.assertIn("Общие календари", content)
        # заголовок окна больше не «только VK»
        self.assertIn("веб-Outlook", window.title())


if __name__ == "__main__":
    unittest.main()
