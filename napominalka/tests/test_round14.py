# -*- coding: utf-8 -*-
"""Тесты раунда 14 (после чистки R15): журнал, вставка, кнопка проверки.

Регрессии из жизни:
  — кнопка «Проверить и синхронизировать» читала сохранённые настройки,
    а не открытого окна: свежезаполненные поля получали ошибку
    «не указан источник встреч», хотя всё было заполнено;
  — журнала работы не было вовсе: сбои синхронизации терялись,
    и «файл лога не создавался»;
  — вставка из буфера обмена не работала в полях логина и пароля.

Почтовый канал (IMAP) и его диагностика в раунде 15 удалены целиком —
соответствующие тесты ушли вместе с модулем.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

import journal as journal_mod
import texts
import vkmail

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestJournal(unittest.TestCase):
    """Журнал работы пишется всегда и читается целиком."""

    def test_write_and_read_tail(self):
        directory = tempfile.mkdtemp(prefix="napominalka_journal_")
        try:
            log = journal_mod.Journal(directory)
            log.write("Первая строка")
            log.write("Вторая строка")
            self.assertTrue(os.path.exists(log.path))
            self.assertIn("журнал работы", os.path.basename(log.path))
            lines = log.read_tail()
            self.assertEqual(len(lines), 2)
            self.assertIn("Первая строка", lines[0])
            self.assertIn("[", lines[0])          # метка времени на месте
        finally:
            shutil.rmtree(directory, ignore_errors=True)


class _FakeRoot:
    def after(self, _ms, function):
        function()


class _StubJournalApp:
    """Приложение без окна: цикл синхронизации пишет в журнал."""

    def __init__(self, settings, journal):
        import model
        self.store = model.TaskStore()
        self.settings = dict(settings)
        self.root = _FakeRoot()
        self.journal = journal
        self.calendar_events = []

    def save_settings(self):
        pass

    def update_calendar_events(self, events, source):
        self.calendar_events = list(events)


class TestSyncCycleJournal(unittest.TestCase):
    """Итоги каждой проверки — в журнал, даже если источник не настроен."""

    def test_no_source_cycle_is_journalled(self):
        directory = tempfile.mkdtemp(prefix="napominalka_syncjournal_")
        try:
            app = _StubJournalApp({"event_lead_min": 5},
                                  journal_mod.Journal(directory))
            sync = vkmail.VkMailSync(app)
            sync._cycle()
            lines = app.journal.read_tail()
            joined = "\n".join(lines)
            self.assertIn("источник встреч не настроен", joined)
        finally:
            shutil.rmtree(directory, ignore_errors=True)


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestSettingsRound14(unittest.TestCase):
    """Окно настроек: кнопка применяет значения, вставка, один логин."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r14_")
        import main as main_mod
        import settings as settings_mod
        import settings_ui
        import util
        self.main = main_mod
        self.settings_mod = settings_mod
        self.settings_ui = settings_ui
        self.util = util
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        self.app.settings["hide_delay_sec"] = 9999
        self.app.root.update()

    def tearDown(self):
        try:
            self.app.quit_app()
        except Exception:
            try:
                self.app.root.destroy()
            except Exception:
                pass
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def test_journal_created_at_startup(self):
        self.assertTrue(os.path.exists(self.app.journal.path))
        joined = "\n".join(self.app.journal.read_tail())
        self.assertIn("Запуск", joined)
        self.assertIn(texts.APP_BUILD, joined)

    def test_sync_button_saves_dialog_before_poll(self):
        app = self.app
        app.open_settings()
        window = app.settings_window
        window.var_vk_enabled.set(True)
        window.ent_vk_url.delete(0, "end")
        window.ent_vk_url.insert(0, "https://caldav.corp.ru/cal/")
        window.ent_vk_login.delete(0, "end")
        window.ent_vk_login.insert(0, "ivanov@corp.ru")
        window.ent_vk_password.delete(0, "end")
        window.ent_vk_password.insert(0, "domain-pw")
        with mock.patch.object(app, "apply_settings") as apply_mock:
            with mock.patch.object(app.sync, "sync_now") as sync_mock:
                window._vk_sync_now()
        apply_mock.assert_called_once()
        saved = apply_mock.call_args[0][0]
        # то, что набрано в окне, уходит в опрос без нажатия «Сохранить»
        self.assertTrue(saved["vk_enabled"])
        self.assertEqual(saved["vk_url"], "https://caldav.corp.ru/cal/")
        self.assertEqual(saved["vk_login"], "ivanov@corp.ru")
        sync_mock.assert_called_once()
        window.close()

    def test_single_credentials_fill_and_save(self):
        app = self.app
        app.apply_settings({"vk_login": "ivanov@corp.ru",
                            "vk_password": self.util.protect_secret("pw")})
        app.open_settings()
        window = app.settings_window
        self.assertEqual(window.ent_vk_login.get(), "ivanov@corp.ru")
        self.assertEqual(window.ent_vk_password.get(), "pw")
        # сменили один раз — сохранилось; почтовых полей больше нет
        window.ent_vk_login.delete(0, "end")
        window.ent_vk_login.insert(0, "petrov@corp.ru")
        window._save()
        self.assertEqual(app.settings["vk_login"], "petrov@corp.ru")
        self.assertNotIn("mail_login", app.settings)
        self.assertFalse(hasattr(window, "ent_mail_host"))

    def test_paste_from_clipboard(self):
        app = self.app
        app.open_settings()
        window = app.settings_window
        window.clipboard_clear()
        window.clipboard_append("  ivanov@corp.ru  ")
        window.update()
        window._paste_into(window.ent_vk_login)
        # обычные поля чистят пробелы по краям
        self.assertEqual(window.ent_vk_login.get(), "ivanov@corp.ru")
        window.clipboard_clear()
        window.clipboard_append("pw-with-spaces  ")
        window.update()
        window._paste_into(window.ent_vk_password)
        # пароль вставляется как есть: пробелы бывают частью пароля
        self.assertEqual(window.ent_vk_password.get(), "pw-with-spaces  ")

    def test_paste_empty_clipboard_explains(self):
        app = self.app
        app.open_settings()
        window = app.settings_window
        window.clipboard_clear()
        window.update()
        window.ent_vk_login.delete(0, "end")
        with mock.patch.object(self.settings_ui.messagebox,
                               "showinfo") as show:
            window._paste_into(window.ent_vk_login)
        show.assert_called_once()
        self.assertEqual(window.ent_vk_login.get(), "")

    def test_folder_feature_gone(self):
        app = self.app
        self.assertNotIn("ics_folder", self.settings_mod.DEFAULTS)
        self.assertFalse(hasattr(texts, "ICS_FOLDER_LABEL"))
        self.assertFalse(hasattr(texts, "CAL_STATUS_FOLDER"))
        app.open_settings()
        window = app.settings_window
        self.assertFalse(hasattr(window, "ent_ics_folder"))
        self.assertFalse(hasattr(window, "_folder_watch"))
        window.close()

    def test_stale_folder_events_dropped(self):
        import ical
        future = time.time() + 86400
        events = [
            {"uid": "f1", "title": "Из папки", "start": future,
             "source": "folder"},
            {"uid": "v1", "title": "Из календаря", "start": future,
             "source": "vk"},
        ]
        self.app.quit_app()
        self.app.storage.save_calendar_events(events)
        second = self.main.App(data_dir=self.data_dir, with_lock=False)
        sources = [event.get("source") for event in second.calendar_events]
        self.assertEqual(sources, ["vk"])
        # события папки больше не вернутся в расписание
        self.assertTrue(ical.in_keep_window(events[0]))
        second.quit_app()
        try:
            second.root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    unittest.main()
