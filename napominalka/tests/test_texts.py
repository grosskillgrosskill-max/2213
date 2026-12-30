# -*- coding: utf-8 -*-
"""Лингвистическая проверка всех текстов приложения."""
import os
import sys
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

import texts


def _all_strings():
    for name in sorted(dir(texts)):
        if name.startswith("_"):
            continue
        value = getattr(texts, name)
        if isinstance(value, str):
            yield name, value


class TestTexts(unittest.TestCase):
    """Проверка орфографии, типографики и согласованности формулировок."""

    FORBIDDEN = ("буд-то", "TODO", "FIXME", "XXX", "  ", " ,", " .",
                 "  ,", "..", "!!!", "???")
    REQUIRED = ("APP_NAME", "TAB_ACTIVE", "TAB_COMPLETED", "CHIP_LABELS",
                "PRIORITY_LABELS", "SETTINGS_TITLE", "SETTING_SIDE_LEFT",
                "SETTING_SIDE_RIGHT", "NOTIFY_TITLE_ONE")

    def test_required_names_exist(self):
        for name in self.REQUIRED:
            self.assertTrue(hasattr(texts, name),
                            "нет текста: {0}".format(name))

    def test_no_forbidden_patterns(self):
        for name, value in _all_strings():
            for pattern in self.FORBIDDEN:
                self.assertNotIn(pattern, value,
                                 "{0} содержит «{1}»: {2}".format(name, pattern, value))

    def test_no_edge_whitespace(self):
        for name, value in _all_strings():
            self.assertEqual(value, value.strip(),
                             "{0} начинается или кончается пробелом".format(name))

    def test_quotes_balanced(self):
        for name, value in _all_strings():
            self.assertEqual(value.count("«"), value.count("»"),
                             "незакрытые кавычки в {0}".format(name))
            self.assertEqual(value.count("{"), value.count("}"),
                             "незакрытые фигурные скобки в {0}".format(name))

    def test_labels_match_keys(self):
        self.assertEqual(set(texts.CHIP_LABELS), set(texts.CHIP_ORDER))
        self.assertEqual(set(texts.PRIORITY_LABELS), {"low", "medium", "high"})

    def test_style_uses_yo_letter(self):
        # слова, в которых «ё» обязательна по современной норме вычитки
        for word in ("Завершённые", "Сохранить"):
            found = any(word in value for _n, value in _all_strings())
            self.assertTrue(found, "нет слова {0}".format(word))
        self.assertIn("Завершённые", texts.TAB_COMPLETED)
        self.assertIn("Сохранить", texts.BUTTON_SAVE)
        self.assertIn("переносили", texts.LOG_TOOLTIP)

    def test_placeholder_format_arguments(self):
        texts.REMIND_AT.format(when="в 14:32")
        texts.OVERDUE_AT.format(when="в 14:32")
        texts.COMPLETED_AT.format(when="сегодня в 14:32")
        texts.NOTIFY_TITLE_MANY.format(count=3)
        texts.FOOTER_SHOWN.format(shown=2, total=5)
        texts.LOG_TOOLTIP.format(created="сегодня", priority="Средний", count="2 раза")
        texts.COMMENT_LINE.format(text="готово")


if __name__ == "__main__":
    unittest.main()
