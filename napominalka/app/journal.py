# -*- coding: utf-8 -*-
"""Журнал работы: текстовый лог всех действий рядом с настройками.

Раньше узнать, что программа делала с календарём и почтой, можно было
только по короткой строке статуса — а подробности сбоев терялись,
и файла-лога не было вовсе. Теперь каждое значимое действие пишется
в «журнал работы.txt» рядом с settings.json: запуск программы, каждая
проверка календаря и почты (что опрашивали и что получилось), полный
отчёт «Проверить подключение» и непредвиденные ошибки с причиной.

Правила журнала:
  — записи приходят из любого потока (синхронизация идёт в фоне),
    поэтому запись защищена блокировкой;
  — пароли не пишутся никогда: только имя пользователя и адреса
    серверов;
  — каждые 24 часа журнал очищается: остаются только последние
    50 событий — то же правило применяется к «журналу ошибок.txt»,
    когда чистка доходит до него (момент каждой чистки запоминается
    в служебном файле рядом с журналом);
  — между чистками файл не растёт бесконечно: подрастая сверх лимита,
    журнал укорачивается до последних событий;
  — одна запись — одна строка: переводы строк внутри текста
    заменяются на «; », чтобы «последние 50 событий» считались
    честно, а не половиной одного события;
  — сбой записи журнала не роняет программу — лог не важнее дела.
"""
import json
import os
import re
import threading
import time

import util

FILE_NAME = "журнал работы.txt"
ERROR_FILE_NAME = "журнал ошибок.txt"
STATE_FILE_NAME = ".journal_purge.json"

PURGE_INTERVAL_SEC = 24 * 60 * 60    # чистка раз в 24 часа
KEEP_EVENTS = 50                     # остаются последние 50 событий
MAX_BYTES = 512 * 1024              # страховка от разрастания между чистками

_STAMP_RE = re.compile(r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\]")


class Journal:
    """Пополнение текстового журнала из любого потока.

    Параметры purge_interval_sec и keep_events нужны тестам, чтобы
    не ждать настоящих суток: программа всегда пользуется значениями
    по умолчанию — 24 часа и 50 событий.
    """

    def __init__(self, directory, purge_interval_sec=None, keep_events=None):
        self.directory = directory
        self.path = os.path.join(directory, FILE_NAME)
        self.error_path = os.path.join(directory, ERROR_FILE_NAME)
        self.state_path = os.path.join(directory, STATE_FILE_NAME)
        self.purge_interval_sec = (float(PURGE_INTERVAL_SEC)
                                   if purge_interval_sec is None
                                   else float(purge_interval_sec))
        self.keep_events = (KEEP_EVENTS if keep_events is None
                            else int(keep_events))
        self._lock = threading.Lock()
        self._last_purge = self._read_state()
        # сутки с прошлой чистки уже прошли — наводим порядок сразу
        self._maybe_purge()

    # ---------- служебное состояние чистки ----------
    def _read_state(self):
        """Когда чистили журнал в последний раз (0 — никогда)."""
        try:
            with open(self.state_path, encoding="utf-8") as state:
                value = json.load(state).get("last_purge")
            return float(value or 0.0)
        except Exception:
            return 0.0

    def _write_state(self, moment):
        try:
            tmp = self.state_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as state:
                json.dump({"last_purge": moment}, state)
            os.replace(tmp, self.state_path)
        except Exception:
            pass

    def _maybe_purge(self):
        """Раз в purge_interval_sec — очистка до последних событий.

        Вызывается при запуске и при каждой записи: момент прохода
        суток замечает уже первая после него запись, а «когда» именно
        чистить — не важно, результат одинаковый.
        """
        now = time.time()
        if now - self._last_purge < self.purge_interval_sec:
            return False
        self._last_purge = now
        self._write_state(now)
        self._purge_files()
        return True

    # ---------- запись ----------
    def write(self, *parts):
        """Дописать строку с меткой времени; части склеиваются пробелом."""
        line = " ".join(str(part) for part in parts if str(part))
        if not line:
            return
        line = (line.replace("\r\n", "; ").replace("\n", "; ")
                    .replace("\r", "; "))
        # метка времени — по поясу из настроек: строки журнала сходятся
        # с тем временем, которое сотрудник видит в программе
        stamp = util.zone_stamp("[%Y-%m-%d %H:%M:%S]")
        try:
            with self._lock:
                with open(self.path, "a", encoding="utf-8") as log:
                    log.write("{0} {1}\n".format(stamp, line))
                # чистим уже с новой записью: «последние 50 событий»
                # включают и ту, что запустила чистку
                self._maybe_purge()
                self._trim_size()
        except Exception:
            pass                # журнал никогда не роняет программу

    # ---------- очистка ----------
    def _purge_files(self):
        """Чистка по расписанию: оба журнала — до последних 50 событий."""
        self._trim_lines()
        self._trim_stamped(self.error_path)

    def _trim_lines(self):
        """Журнал работы: одна запись — одна строка."""
        try:
            with open(self.path, encoding="utf-8") as log:
                lines = log.readlines()
        except Exception:
            return
        if len(lines) <= self.keep_events:
            return
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as log:
                log.writelines(lines[-self.keep_events:])
            os.replace(tmp, self.path)
        except Exception:
            pass

    def _trim_size(self):
        """Страховка от гигантского файла: режем до последних событий."""
        try:
            if os.path.getsize(self.path) < MAX_BYTES:
                return
        except OSError:
            return
        self._trim_lines()

    def _trim_stamped(self, path):
        """Журнал ошибок: запись — метка времени и строки до следующей."""
        if not path or not os.path.exists(path):
            return
        try:
            with open(path, encoding="utf-8") as log:
                lines = log.read().splitlines()
        except Exception:
            return
        starts = [i for i, ln in enumerate(lines) if _STAMP_RE.match(ln)]
        if len(starts) <= self.keep_events:
            return
        cut = starts[len(starts) - self.keep_events]
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as log:
                log.write("\n".join(lines[cut:]) + "\n")
            os.replace(tmp, path)
        except Exception:
            pass

    # ---------- чтение ----------
    def read_tail(self, count=None):
        """Последние строки журнала — для показа и копирования."""
        count = self.keep_events if count is None else int(count)
        try:
            with open(self.path, encoding="utf-8") as log:
                lines = log.readlines()
        except Exception:
            return []
        return [line.rstrip("\n") for line in lines[-count:]]
