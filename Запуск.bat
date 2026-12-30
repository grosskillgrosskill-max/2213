@echo off
chcp 65001 >nul
rem Запуск на машинах, где Python уже установлен (3.10 или новее).
setlocal
set "MAIN=%~dp0app\boot.py"

py -3 -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    start "" /min py -3 "%MAIN%"
    exit /b 0
)

python -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    start "" /min python "%MAIN%"
    exit /b 0
)

echo Python 3.10 или новее не найден (нужен компонент tcl/tk).
echo Установите его с сайта python.org, отметьте пункт "tcl/tk and IDLE",
echo затем запустите этот файл снова.
pause
