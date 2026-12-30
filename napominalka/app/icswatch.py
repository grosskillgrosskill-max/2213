# -*- coding: utf-8 -*-
"""Папка встреч: расписание из файлов .ics без ссылок и паролей.

Корпоративный VK WorkSpace иногда закрыт для программ: в настройках
календаря виден только часовой пояс, «Ссылку для CalDAV» и «пароль
для внешних приложений» создать нельзя. Зато письма-приглашения
по-прежнему приходят на почту с вложением «Приглашение.ics». Достаточно
сохранять такие файлы в одну папку и указать её в настройках
(раздел «Календарь и встречи» → «Папка встреч») — дальше Напоминалка
справится сама: заметит новые файлы, прочитает встречи и покажет их
на вкладке «Календарь» с обычными напоминаниями.

Папка — это снимок расписания, как календарь на сервере: изменённый
файл перечитывается, удалённый убирает свои встречи. Недокачанное
вложение (файл ещё пишется) не собьёт проверку с толку: при следующей
она дочитается. Файлы с ошибками пропускаются, не срывая остальные.
События хранятся с источником 'folder' и не смешиваются ни с
синхронизацией VK Почты ('vk'), ни с разовым импортом ('ics').

Проверки лёгкие — чтение небольших файлов с диска, — поэтому идут
в потоке интерфейса по таймеру Tk каждые POLL_SEC секунд и никогда
не обращаются к сети. Настройки сменились — wake() проверяет папку
сразу, не дожидаясь таймера.
"""
import os
import time

import ical
import texts
import util

SOURCE = "folder"        # метка событий папки в кэше вкладки «Календарь»
POLL_SEC = 20            # как часто заглядывать в папку
FIRST_DELAY_MS = 1500    # первая проверка после запуска приложения


def list_ics_files(folder):
    """Файлы .ics папки по алфавиту; регистр расширения не важен.

    None — папки нет или она не читается (список даже не начат).
    """
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    paths = []
    for name in sorted(names):
        if not name.lower().endswith(".ics"):
            continue
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            paths.append(path)
    return paths


def scan_folder(folder, cache=None, now=None):
    """Снимок встреч папки: (события, слепок_файлов, изменилось, ошибки).

    Слепок_файлов — словарь «путь → (время изменения, размер)»: по нему
    следующая проверка понимает, что в папке ничего не поменялось.
    Ошибки — список человекочитаемых строк по файлам, которые
    прочитать не удалось. Папки нет — None.
    """
    paths = list_ics_files(folder)
    if paths is None:
        return None
    cache = dict(cache or {})
    stamps = {}
    events, errors = [], []
    for path in paths:
        try:
            stat = os.stat(path)
        except OSError:
            continue
        stamps[path] = (stat.st_mtime, stat.st_size)
        try:
            events.extend(ical.load_file(path, now))
        except Exception as error:
            errors.append("{0}: {1}".format(
                os.path.basename(path), error))
    return events, stamps, stamps != cache, errors


def status_text(state):
    """Итог последней проверки — строкой, для настроек и вкладки.

    Понятные состояния: папка не выбрана, папка не найдена, ошибка
    и обычный итог «время, файлов, встреч» (плюс непрочитанные).
    """
    if not state or state.get("off"):
        return texts.ICS_FOLDER_STATUS_NONE
    if state.get("missing"):
        return texts.ICS_FOLDER_STATUS_MISSING.format(
            path=state.get("folder") or "")
    if state.get("error"):
        return texts.ICS_FOLDER_STATUS_ERROR.format(
            error=state.get("error") or "")
    when = util.zone_stamp("%H:%M", state.get("when") or time.time())
    text = texts.ICS_FOLDER_STATUS_OK.format(
        when=when, files=int(state.get("files") or 0),
        events=int(state.get("events") or 0))
    bad = int(state.get("bad") or 0)
    if bad:
        text = "{0} {1}".format(
            text, texts.ICS_FOLDER_STATUS_BAD.format(count=bad))
    return text


class FolderWatch:
    """Слежение за папкой встреч: проверки по таймеру Tk.

    Работает в потоке интерфейса — сеть тут не участвует, чтение
    небольших файлов мгновенно. Состояние каждой проверки публикуется
    подписчикам (окно настроек), чтобы статус был живым.
    """

    def __init__(self, app):
        self.app = app
        self._cache = {}
        self._listeners = []
        self._stopped = False
        self.last = None      # итог последней проверки (см. status_text)

    # ---------- управление ----------

    def start(self):
        """Первая проверка — сразу после запуска, дальше по таймеру."""
        self._stopped = False
        self._schedule(FIRST_DELAY_MS)

    def stop(self):
        self._stopped = True

    def wake(self):
        """Проверить немедленно (настройки сменились)."""
        self._schedule(0)

    def _schedule(self, delay_ms):
        try:
            self.app.root.after(delay_ms, self._tick)
        except Exception:
            pass                    # приложение закрывается

    def _tick(self):
        if self._stopped:
            return
        self.check()
        if not self._stopped:
            self._schedule(POLL_SEC * 1000)

    def on_status(self, callback):
        """Подписка на итоги проверок: callback(состояние)."""
        self._listeners.append(callback)

    def remove_status_listener(self, callback):
        """Отписаться (окно настроек закрылось)."""
        while callback in self._listeners:
            self._listeners.remove(callback)

    # ---------- проверки ----------

    def check(self):
        """Одна проверка папки; сбой не должен ронять поток Tk."""
        try:
            self._check()
        except Exception as error:
            self.last = {"error": str(error)}
            self._publish()

    def _check(self):
        folder = str(self.app.settings.get("ics_folder") or "").strip()
        if not folder:
            # папку убрали из настроек — её события уходят из расписания
            if self._cache:
                self._cache = {}
                self._apply([])
            self.last = {"off": True}
            self._publish()
            return
        scan = scan_folder(folder, self._cache)
        if scan is None:
            self.last = {"missing": True, "folder": folder}
            self._publish()
            return
        events, stamps, changed, errors = scan
        self._cache = stamps
        added = 0
        if changed:
            added = self._apply(events)
        self.last = {"when": time.time(), "folder": folder,
                     "files": len(stamps), "events": len(events),
                     "bad": len(errors), "changed": changed,
                     "added": added}
        self._publish()

    def _apply(self, events):
        """Заменить события папки в кэше вкладки «Календарь»."""
        added = ical.new_event_count(self.app.calendar_events, events)
        self.app.update_calendar_events(events, SOURCE)
        self.app.panel.refresh()
        return added

    def _publish(self):
        for callback in list(self._listeners):
            try:
                callback(self.last)
            except Exception:
                pass
