# -*- coding: utf-8 -*-
"""Тесты «Папки встреч»: расписание собирается из .ics-файлов.

Папка — снимок расписания: новые и изменённые файлы читаются,
удалённые убирают свои встречи, события хранятся с источником
'folder' и не смешиваются с 'vk' и разовым импортом 'ics'.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

import ical
import icswatch
import texts

ICS_A = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:a1@vk\r\n"
         "SUMMARY:Планёрка\r\nDTSTART:20300915T100000\r\n"
         "DTEND:20300915T110000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
ICS_B = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:b1@vk\r\n"
         "SUMMARY:Созвон по проекту\r\nDTSTART:20300916T150000\r\n"
         "END:VEVENT\r\nEND:VCALENDAR\r\n")


def _write(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


class TestScanFolder(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="icswatch-")
        self.addCleanup(shutil.rmtree, self.folder, True)

    def _path(self, name):
        return os.path.join(self.folder, name)

    def test_reads_events_and_reports_change(self):
        _write(self._path("a.ics"), ICS_A)
        events, stamps, changed, errors = icswatch.scan_folder(self.folder)
        self.assertEqual([e["uid"] for e in events], ["a1@vk"])
        self.assertTrue(changed)
        self.assertEqual(errors, [])
        self.assertEqual(list(stamps), [self._path("a.ics")])

    def test_second_scan_without_changes(self):
        _write(self._path("a.ics"), ICS_A)
        _first, stamps, _changed, _errors = icswatch.scan_folder(
            self.folder)
        events, stamps2, changed, _errors = icswatch.scan_folder(
            self.folder, cache=stamps)
        self.assertFalse(changed)
        self.assertEqual(stamps2, stamps)
        self.assertEqual(len(events), 1)   # события всё равно прочитаны

    def test_new_file_extends_snapshot(self):
        _write(self._path("a.ics"), ICS_A)
        events, stamps, _changed, _errors = icswatch.scan_folder(
            self.folder)
        _write(self._path("b.ics"), ICS_B)
        events, stamps, changed, _errors = icswatch.scan_folder(
            self.folder, cache=stamps)
        self.assertTrue(changed)
        self.assertEqual({e["uid"] for e in events}, {"a1@vk", "b1@vk"})

    def test_deleted_file_shrinks_snapshot(self):
        _write(self._path("a.ics"), ICS_A)
        _write(self._path("b.ics"), ICS_B)
        events, stamps, _changed, _errors = icswatch.scan_folder(
            self.folder)
        os.unlink(self._path("b.ics"))
        events, stamps, changed, _errors = icswatch.scan_folder(
            self.folder, cache=stamps)
        self.assertTrue(changed)
        self.assertEqual([e["uid"] for e in events], ["a1@vk"])

    def test_changed_file_reread(self):
        _write(self._path("a.ics"), ICS_A)
        _first, stamps, _changed, _errors = icswatch.scan_folder(
            self.folder)
        _write(self._path("a.ics"), ICS_B)     # тот же файл, новое содержимое
        events, stamps, changed, _errors = icswatch.scan_folder(
            self.folder, cache=stamps)
        self.assertTrue(changed)
        self.assertEqual([e["uid"] for e in events], ["b1@vk"])

    def test_missing_folder_is_none(self):
        missing = os.path.join(self.folder, "нет-такой")
        self.assertIsNone(icswatch.scan_folder(missing))
        self.assertIsNone(icswatch.list_ics_files(missing))

    def test_only_ics_picked(self):
        _write(self._path("a.ics"), ICS_A)
        _write(self._path("notes.txt"), "не календарь")
        _write(self._path("BUPPER.ICs"), ICS_B)
        events, _stamps, _changed, _errors = icswatch.scan_folder(
            self.folder)
        self.assertEqual({e["uid"] for e in events}, {"a1@vk", "b1@vk"})

    def test_broken_file_does_not_break_scan(self):
        _write(self._path("a.ics"), ICS_A)
        _write(self._path("broken.ics"), "мусор вместо календаря")
        events, _stamps, _changed, errors = icswatch.scan_folder(
            self.folder)
        self.assertEqual([e["uid"] for e in events], ["a1@vk"])
        self.assertEqual(errors, [])   # мусорный файл — просто пустой


class _StubPanel:
    refreshes = 0

    def refresh(self):
        self.refreshes = getattr(self, "refreshes", 0) + 1


class _StubApp:
    """Минимальное приложение для слежения за папкой."""

    def __init__(self, settings=None):
        import model
        self.store = model.TaskStore()
        self.settings = dict(settings or {})
        self.panel = _StubPanel()
        self.calendar_events = []
        self.root = _FakeRoot()

    def update_calendar_events(self, events, source):
        """Кэш вкладки «Календарь» — тот же алгоритм, что в приложении."""
        self.calendar_events = ical.merge_events(self.calendar_events,
                                                 events, source)


class _FakeRoot:
    """Заменитель Tk: запоминает заказанные таймеры."""

    def __init__(self):
        self.calls = []

    def after(self, delay, function):
        self.calls.append((delay, function))


class TestFolderWatch(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="icswatch-app-")
        self.addCleanup(shutil.rmtree, self.folder, True)

    def _app(self, folder):
        return _StubApp({"ics_folder": folder})

    def test_check_puts_events_on_calendar(self):
        _write(os.path.join(self.folder, "a.ics"), ICS_A)
        app = self._app(self.folder)
        watch = icswatch.FolderWatch(app)
        states = []
        watch.on_status(states.append)
        watch.check()
        self.assertEqual(len(app.calendar_events), 1)
        event = app.calendar_events[0]
        self.assertEqual(event["source"], icswatch.SOURCE)
        self.assertEqual(event["title"], "Планёрка")
        self.assertEqual(event["uid"], "a1@vk")
        self.assertEqual(app.panel.refreshes, 1)
        self.assertEqual(states[-1]["added"], 1)
        self.assertEqual(states[-1]["files"], 1)
        self.assertTrue(states[-1]["changed"])   # первый снимок — событие

    def test_second_check_no_duplicates(self):
        _write(os.path.join(self.folder, "a.ics"), ICS_A)
        app = self._app(self.folder)
        watch = icswatch.FolderWatch(app)
        watch.check()
        watch.check()
        self.assertEqual(len(app.calendar_events), 1)
        self.assertEqual(app.panel.refreshes, 1)   # без изменений — без перерисовок
        self.assertFalse(watch.last["changed"])

    def test_lead_min_survives_refresh(self):
        _write(os.path.join(self.folder, "a.ics"), ICS_A)
        app = self._app(self.folder)
        watch = icswatch.FolderWatch(app)
        watch.check()
        app.calendar_events[0]["lead_min"] = 30
        with open(os.path.join(self.folder, "a.ics"), "a") as handle:
            handle.write("")          # меняет время файла
        watch.check()
        self.assertEqual(app.calendar_events[0]["lead_min"], 30)

    def test_removing_folder_clears_events(self):
        _write(os.path.join(self.folder, "a.ics"), ICS_A)
        app = self._app(self.folder)
        watch = icswatch.FolderWatch(app)
        watch.check()
        self.assertEqual(len(app.calendar_events), 1)
        app.settings["ics_folder"] = ""
        watch.check()
        self.assertEqual(app.calendar_events, [])
        self.assertTrue(watch.last["off"])

    def test_missing_folder_reported(self):
        app = self._app(os.path.join(self.folder, "нет-такой"))
        watch = icswatch.FolderWatch(app)
        watch.check()
        self.assertTrue(watch.last["missing"])
        self.assertIn("нет-такой",
                      icswatch.status_text(watch.last))

    def test_manual_import_source_not_touched(self):
        # разовый импорт ('ics') живёт отдельно: замена снимка папки
        # его события не стирает
        _write(os.path.join(self.folder, "a.ics"), ICS_A)
        app = self._app(self.folder)
        app.update_calendar_events(
            ical.parse_events(ICS_B), "ics")
        watch = icswatch.FolderWatch(app)
        watch.check()
        watch.check()
        self.assertEqual({event["source"] for event in app.calendar_events},
                         {"folder", "ics"})

    def test_start_and_tick_use_timer(self):
        app = self._app("")
        watch = icswatch.FolderWatch(app)
        watch.start()
        first_delay, first_call = app.root.calls[0]
        self.assertEqual(first_delay, icswatch.FIRST_DELAY_MS)
        first_call()
        self.assertEqual(len(app.root.calls), 2)   # перезаказ таймера
        self.assertEqual(app.root.calls[1][0], icswatch.POLL_SEC * 1000)
        watch.stop()
        planned = len(app.root.calls)
        first_call = app.root.calls[-1][1]
        first_call()
        self.assertEqual(len(app.root.calls), planned)  # стоп — таймер умер

    def test_wake_schedules_immediately(self):
        app = self._app("")
        watch = icswatch.FolderWatch(app)
        watch.wake()
        self.assertEqual(app.root.calls[0][0], 0)

    def test_broken_scan_state_is_error(self):
        app = self._app(self.folder)
        watch = icswatch.FolderWatch(app)

        def boom(*_args, **_kwargs):
            raise RuntimeError("диск исчез")

        original = icswatch.scan_folder
        icswatch.scan_folder = boom
        try:
            watch.check()
        finally:
            icswatch.scan_folder = original
        self.assertIn("диск исчез", watch.last["error"])
        self.assertIn("диск исчез", icswatch.status_text(watch.last))


class TestStatusText(unittest.TestCase):

    def test_none_state(self):
        self.assertEqual(icswatch.status_text(None),
                         texts.ICS_FOLDER_STATUS_NONE)
        self.assertEqual(icswatch.status_text({"off": True}),
                         texts.ICS_FOLDER_STATUS_NONE)

    def test_ok_state(self):
        state = {"when": time.time(), "files": 2, "events": 3, "bad": 0}
        text = icswatch.status_text(state)
        self.assertIn("2", text)
        self.assertIn("3", text)

    def test_bad_files_counted(self):
        state = {"when": time.time(), "files": 2, "events": 1, "bad": 1}
        text = icswatch.status_text(state)
        self.assertIn(texts.ICS_FOLDER_STATUS_BAD.format(count=1), text)

    def test_missing_state(self):
        text = icswatch.status_text({"missing": True,
                                     "folder": "C:\\Встречи"})
        self.assertIn("C:\\Встречи", text)


if __name__ == "__main__":
    unittest.main()
