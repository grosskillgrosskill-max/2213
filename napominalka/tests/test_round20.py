# -*- coding: utf-8 -*-
"""Тесты раунда 20: чистка логов раз в 24 часа и шифрование пароля.

Пользовательские требования этого раунда:
  — журнал очищается каждые 24 часа: в «журнале работы.txt» и
    «журнале ошибок.txt» остаются только последние 50 событий;
  — в settings.json пароль больше не хранится открытым текстом:
    в Windows — шифрование системы (DPAPI), в остальных случаях —
    шифрование ключом из файла .napominalka.key рядом с настройками;
    старые открытые записи переводятся в шифрованные при первом
    запуске, заново вводить пароль не нужно.
"""
import base64
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

import journal as journal_mod
import util

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestJournalPurge(unittest.TestCase):
    """Раз в 24 часа от журнала остаются последние 50 событий."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="napominalka_r20_journal_")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _lines(self, path):
        with open(path, encoding="utf-8") as handle:
            return [line.rstrip("\n") for line in handle]

    def test_within_first_day_nothing_is_cut(self):
        log = journal_mod.Journal(self.dir)
        for i in range(80):
            log.write("событие", i)
        # сутки с последней чистки не прошли — журнал пишется целиком
        self.assertEqual(len(self._lines(log.path)), 80)

    def test_purge_keeps_last_fifty_events(self):
        log = journal_mod.Journal(self.dir, purge_interval_sec=0.3)
        for i in range(1, 81):
            log.write("событие", i)
        time.sleep(0.35)
        log.write("событие", 81)
        lines = self._lines(log.path)
        self.assertEqual(len(lines), 50)                  # только 50 событий
        self.assertTrue(lines[0].endswith("событие 32"))   # и это самые свежие
        self.assertTrue(lines[-1].endswith("событие 81"))
        # момент чистки запомнен
        with open(log.state_path, encoding="utf-8") as state:
            last = float(json.load(state)["last_purge"])
        self.assertGreaterEqual(last, time.time() - 5)

    def test_purge_on_restart_after_a_day(self):
        log = journal_mod.Journal(self.dir)
        for i in range(1, 61):
            log.write("старое событие", i)
        self.assertEqual(len(self._lines(log.path)), 60)
        # имитация: сутки прошли, программу запустили заново
        with open(log.state_path, "w", encoding="utf-8") as state:
            json.dump({"last_purge":
                       time.time() - journal_mod.PURGE_INTERVAL_SEC - 60},
                      state)
        restarted = journal_mod.Journal(self.dir)
        lines = self._lines(log.path)
        self.assertEqual(len(lines), 50)
        self.assertTrue(lines[0].endswith("старое событие 11"))
        self.assertTrue(lines[-1].endswith("старое событие 60"))
        # и сразу второй раз не чистит: следующая — через сутки
        self.assertFalse(restarted._maybe_purge())

    def test_error_log_trimmed_to_fifty_events(self):
        log = journal_mod.Journal(self.dir, purge_interval_sec=0.25)
        with open(log.error_path, "w", encoding="utf-8") as handle:
            for i in range(1, 61):
                handle.write("\n[2026-12-25 10:00:%02d] ошибка %d\n"
                              "подробность %d\n" % (i % 60, i, i))
        time.sleep(0.3)
        log.write("толчок к чистке")
        with open(log.error_path, encoding="utf-8") as handle:
            content = handle.read()
        stamps = [ln for ln in content.splitlines()
                  if ln.startswith("[2026-12-25")]
        self.assertEqual(len(stamps), 50)
        self.assertIn("ошибка 60", content)
        self.assertIn("ошибка 11", content)
        self.assertNotIn("ошибка 10", content)

    def test_read_tail_fifty_by_default(self):
        log = journal_mod.Journal(self.dir)
        for i in range(1, 61):
            log.write("хвост", i)
        tail = log.read_tail()
        self.assertEqual(len(tail), 50)
        self.assertTrue(tail[0].endswith("хвост 11"))

    def test_one_event_one_line(self):
        log = journal_mod.Journal(self.dir)
        log.write("многострочный\nтекст", "и ещё\nстрока")
        lines = self._lines(log.path)
        self.assertEqual(len(lines), 1)
        self.assertIn("; ", lines[0])


class TestSecretEncryption(unittest.TestCase):
    """Пароль не хранится открытым текстом ни при каких условиях."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="napominalka_r20_secret_")
        util.set_secret_key_dir(self.dir)

    def tearDown(self):
        util.set_secret_key_dir(None)
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_protected_record_hides_password(self):
        password = "супер-пароль-123"
        marked = util.protect_secret(password)
        self.assertTrue(marked.startswith("key:"), marked[:10])
        self.assertNotIn(password, marked)
        # и внутри base64-блока пароля нет — там только шифрованный мусор
        blob = base64.b64decode(marked[len("key:v1:"):])
        self.assertNotIn(password.encode("utf-8"), blob)

    def test_roundtrip_various_passwords(self):
        for password in ("короткий", "с пробелами в конце  ",
                         "pwd-12345", "пароль-для-внешних-приложений"):
            marked = util.protect_secret(password)
            self.assertEqual(util.unprotect_secret(marked), password)

    def test_key_file_created_and_private(self):
        util.protect_secret("пароль")
        path = os.path.join(self.dir, ".napominalka.key")
        self.assertTrue(os.path.isfile(path))
        if os.name == "posix":
            mode = os.stat(path).st_mode & 0o777
            self.assertEqual(mode, 0o600)      # читать может только владелец

    def test_tampered_record_decrypts_to_nothing(self):
        marked = util.protect_secret("пароль")
        blob = bytearray(base64.b64decode(marked[len("key:v1:"):]))
        blob[-1] ^= 0xFF
        broken = "key:v1:" + base64.b64encode(bytes(blob)).decode("ascii")
        self.assertEqual(util.unprotect_secret(broken), "")

    def test_lost_key_decrypts_to_nothing(self):
        marked = util.protect_secret("пароль")
        os.remove(os.path.join(self.dir, ".napominalka.key"))
        util.set_secret_key_dir(self.dir)     # сброс кэша ключа
        self.assertEqual(util.unprotect_secret(marked), "")

    def test_legacy_records_migrate_without_retyping(self):
        # записи старых версий — открытым текстом и с меткой plain:
        # читаются, чтобы переехать на шифрование без повторного ввода
        self.assertEqual(util.unprotect_secret("старый-пароль"), "старый-пароль")
        self.assertEqual(util.unprotect_secret("plain:старый-пароль"),
                         "старый-пароль")
        self.assertFalse(util.secret_is_protected("старый-пароль"))
        self.assertFalse(util.secret_is_protected("plain:старый-пароль"))
        self.assertTrue(util.secret_is_protected(util.protect_secret("новый")))

    def test_empty_password_stays_empty(self):
        self.assertEqual(util.protect_secret(""), "")
        self.assertEqual(util.unprotect_secret(""), "")


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestPasswordMigration(unittest.TestCase):
    """Открытый пароль из старого settings.json шифруется при запуске."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r20_app_")

    def tearDown(self):
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def test_plain_password_encrypted_on_first_start(self):
        import main as main_mod
        settings_path = os.path.join(self.data_dir, "settings.json")
        with open(settings_path, "w", encoding="utf-8") as handle:
            json.dump({"vk_password": "супер-секрет-123"}, handle,
                      ensure_ascii=False)
        app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        try:
            stored = app.settings["vk_password"]
            self.assertTrue(util.secret_is_protected(stored))
            self.assertNotIn("супер-секрет-123", stored)
            # на диске открытого текста тоже больше нет
            with open(settings_path, encoding="utf-8") as handle:
                on_disk = handle.read()
            self.assertNotIn("супер-секрет-123", on_disk)
            # а сама программа по-прежнему видит настоящий пароль
            self.assertEqual(util.unprotect_secret(stored), "супер-секрет-123")
            # журнал рассказывает, что произошло
            self.assertIn("зашифрованн",
                          "\n".join(app.journal.read_tail(20)))
            self.assertEqual(
                "\n".join(app.journal.read_tail(20)).count("переведён"), 1)
        finally:
            try:
                app.quit_app()
            except Exception:
                try:
                    app.root.destroy()
                except Exception:
                    pass
        # перезапуск: пароль уже зашифрован — второй записи о переносе нет
        second = main_mod.App(data_dir=self.data_dir, with_lock=False)
        try:
            self.assertEqual(
                "\n".join(second.journal.read_tail(100)).count("переведён"), 1)
            self.assertEqual(
                util.unprotect_secret(second.settings["vk_password"]),
                "супер-секрет-123")
        finally:
            try:
                second.quit_app()
            except Exception:
                try:
                    second.root.destroy()
                except Exception:
                    pass


if __name__ == "__main__":
    unittest.main()
