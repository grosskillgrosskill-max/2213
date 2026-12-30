# -*- coding: utf-8 -*-
"""Запуск приложения без окна консоли (для машин с установленным Python)."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _fail(message):
    print(message)
    try:
        input("Нажмите Enter, чтобы закрыть окно…")
    except Exception:
        pass


def main():
    try:
        import tkinter  # noqa: F401
    except ImportError:
        _fail("Не найдена библиотека Tkinter. Установите Python 3.10 или новее "
              "с сайта python.org — при установке она входит в комплект "
              "(компонент «tcl/tk и IDLE»).")
        return 1

    exe = sys.executable
    here = os.path.dirname(os.path.abspath(__file__))
    if os.name == "nt" and exe.lower().endswith("python.exe"):
        quiet = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.isfile(quiet):
            flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | \
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            subprocess.Popen([quiet, os.path.join(here, "main.py")],
                             creationflags=flags, cwd=here)
            return 0

    import main
    return main.run()


if __name__ == "__main__":
    sys.exit(main() or 0)
