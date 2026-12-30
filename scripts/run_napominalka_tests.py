# -*- coding: utf-8 -*-
"""Регрессионный прогон Напоминалки: все тесты, кроме исторических.

test_icswatch и test_mailfetch проверяли каналы данных, удалённые
из программы (папка встреч и опрос почтового ящика IMAP): их строки
и модули убраны, тесты остались историческими и в прогон не входят.
Запускается из scripts/run_tests.sh под Xvfb.
"""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "napominalka")
os.chdir(ROOT)
sys.path.insert(0, ROOT)

STALE_MODULES = {"test_icswatch", "test_mailfetch"}


def main():
    loader = unittest.TestLoader()
    suite = loader.discover("tests")
    filtered = unittest.TestSuite()
    dropped = kept = 0

    def walk(item):
        nonlocal kept, dropped
        if isinstance(item, unittest.TestSuite):
            for sub in item:
                walk(sub)
            return
        module = (type(item).__module__ or "").split(".")[-1]
        if module in STALE_MODULES:
            dropped += 1
        else:
            kept += 1
            filtered.addTest(item)

    walk(suite)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(filtered)
    print("--- учтено тестов: {0}, исторических пропущено: {1} ---".format(
        kept, dropped))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
