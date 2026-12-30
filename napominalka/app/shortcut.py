# -*- coding: utf-8 -*-
"""Ярлык «Напоминалка» на рабочем столе — создаётся сам при первом запуске.

Пользователь просил без пункта в настройках: Запуск.bat просто стартует
программу, а она в первый раз тихо кладёт на рабочий стол ярлык.
Ярлык запускает тот же Запуск.bat из папки программы, поэтому программе
не важно, каким путём установлен Python: всё работает одинаково и в
лёгкой сборке (Python уже на машине), и в полной (интерпретатор в папке
runtime). Создание идёт через PowerShell (WScript.Shell) без каких-либо
окон; если PowerShell недоступен, программа просто продолжает работу.
"""
import os
import subprocess
import sys
import tempfile

IS_WINDOWS = sys.platform.startswith("win")

# Внутри PowerShell-скрипта кириллица, поэтому файл пишется в UTF-8
# с BOM — иначе PowerShell прочитает имя ярлыка неправильно.
_SCRIPT = """$ErrorActionPreference = 'Stop'
$desktop = [Environment]::GetFolderPath('Desktop')
$linkPath = Join-Path $desktop '{name}.lnk'
if (Test-Path $linkPath) {{ Write-Output 'EXISTS'; exit }}
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($linkPath)
$link.TargetPath = '{target}'
$link.WorkingDirectory = '{workdir}'
$link.IconLocation = '{icon}'
$link.Description = '{description}'
$link.Save()
Write-Output 'OK'
"""


def _q(value):
    """Одинарные кавычки внутри PowerShell-строки удваиваются."""
    return str(value).replace("'", "''")


def ensure_shortcut(root_dir, name="Напоминалка",
                    description="Напоминалка — задачи и напоминания"):
    """Положить ярлык на рабочий стол, если его там ещё нет.

    Возвращает True, если ярлык существует или был создан. Ошибки
    не поднимает: это фоновая операция первого запуска, из-за неё
    программа не должна падать или показывать окна.
    """
    if not IS_WINDOWS:
        return False
    root_dir = os.path.abspath(root_dir)
    bat = os.path.join(root_dir, "Запуск.bat")
    if not os.path.isfile(bat):
        return False                    # распакованы не все файлы — молчим
    icon = os.path.join(root_dir, "icon.ico")
    script = _SCRIPT.format(name=_q(name), target=_q(bat),
                            workdir=_q(root_dir),
                            icon=_q(icon if os.path.isfile(icon) else bat),
                            description=_q(description))
    handle, path = tempfile.mkstemp(suffix=".ps1")
    os.close(handle)
    try:
        with open(path, "w", encoding="utf-8-sig") as stream:
            stream.write(script)
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", path],
            capture_output=True, text=True, timeout=25,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = result.stdout or ""
        return "OK" in out or "EXISTS" in out
    except Exception:
        return False
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
