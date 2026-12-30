#!/bin/bash
# Регрессионный прогон Напоминалки: все тесты под Xvfb, без человека.
# NAPOMINALKA_TEST=1 гасит модальные окна ошибок в автопрогоне.
set -u
cd /home/z/my-project/napominalka

# свежий Xvfb: замки и процессы прошлого прогона не должны мешать
pkill -f "Xvfb :99" >/dev/null 2>&1 || true
rm -f /tmp/.X99-lock /tmp/.X11-unix/X99 >/dev/null 2>&1 || true
Xvfb :99 -screen 0 1600x1000x24 >/tmp/xvfb_napominalka.log 2>&1 &
XVFB_PID=$!
sleep 1.2

export DISPLAY=:99
export NAPOMINALKA_TEST=1
PYTHON=${PYTHON:-python3}

# исторические тесты удалённых каналов (папка встреч, IMAP-почта)
# отфильтрованы раннером — см. scripts/run_napominalka_tests.py
"$PYTHON" /home/z/my-project/scripts/run_napominalka_tests.py \
    > /tmp/napominalka_regress.log 2>&1
STATUS=$?
tail -n 6 /tmp/napominalka_regress.log
echo "--- полный лог: /tmp/napominalka_regress.log ---"

kill $XVFB_PID >/dev/null 2>&1 || true
exit $STATUS
