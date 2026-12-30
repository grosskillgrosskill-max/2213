# -*- coding: utf-8 -*-
"""Тесты забора приглашений из почты (IMAP).

Почта — третий канал встреч: когда CalDAV и «Публикация календаря»
закрыты, расписание собирается из писем-приглашений. Проверяются:
кодировка имён папок (модифицированный UTF-7), разбор MIME-писем
(вложение .ics и часть text/calendar, разные кодировки), выбор папки,
инкремент по UID и UIDVALIDITY, интеграция с циклом синхронизации
(встречи почты не дублируют календарь, состояние сохраняется).
"""
import base64
import os
import sys
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

import ical
import mailfetch
import texts
import vkmail

ICS_MEET = ("BEGIN:VCALENDAR\r\n"
            "BEGIN:VEVENT\r\nUID:m1\r\nSUMMARY:Планёрка по проекту\r\n"
            "DTSTART:20301010T100000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
ICS_MEET2 = ("BEGIN:VCALENDAR\r\n"
             "BEGIN:VEVENT\r\nUID:m2\r\nSUMMARY:Созвон с командой\r\n"
             "DTSTART:20301011T150000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")


def _letter_with_ics(ics_text, charset="utf-8", as_attachment=False):
    """Письмо-приглашение: часть text/calendar или вложение invite.ics."""
    encoded = base64.b64encode(ics_text.encode(charset)).decode("ascii")
    if as_attachment:
        part_header = ("Content-Type: application/ics; charset={0}\r\n"
                       "Content-Transfer-Encoding: base64\r\n"
                       "Content-Disposition: attachment; "
                       "filename=\"invite.ics\"\r\n").format(charset)
    else:
        part_header = ("Content-Type: text/calendar; method=REQUEST; "
                       "charset={0}\r\n"
                       "Content-Transfer-Encoding: base64\r\n").format(charset)
    letter = (
        "From: boss@corp.ru\r\n"
        "To: user@corp.ru\r\n"
        "Subject: Приглашение: планёрка\r\n"
        "MIME-Version: 1.0\r\n"
        "Content-Type: multipart/mixed; boundary=\"BOUND\"\r\n"
        "\r\n"
        "--BOUND\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "\r\n"
        "Текст письма\r\n"
        "--BOUND\r\n"
        "{0}"
        "\r\n{1}\r\n"
        "--BOUND--\r\n"
    ).format(part_header, encoded)
    return letter.encode("ascii", "replace")


class _FakeImap:
    """Мини-сервер IMAP: папка «Встречи», письма по UID.

    Ответы те же, что возвращает imaplib: тип, список байтов,
    FETCH — кортеж (шапка, письмо) плюс закрывающая скобка.
    """

    def __init__(self, letters, folders=("INBOX", "Встречи"),
                 uidvalidity="7"):
        self.letters = dict(letters)     # uid -> байты письма
        self.folders = list(folders)
        self.uidvalidity = uidvalidity
        self.fetched = []
        self.searches = []

    def list(self):
        data = []
        for name in self.folders:
            encoded = name if name.isascii() \
                else mailfetch._utf7_encode(name)
            data.append('(\\HasNoChildren) "/" "{0}"'.format(
                encoded).encode("ascii"))
        return "OK", data

    def status(self, box, _what):
        return "OK", ['"x" (UIDVALIDITY {0})'.format(
            self.uidvalidity).encode("ascii")]

    def select(self, _box):
        return "OK", [str(len(self.letters)).encode("ascii")]

    def uid(self, command, *args):
        if command == "SEARCH":
            self.searches.append(args)
            if args and args[0] == "UID":
                start = int(str(args[1]).split(":")[0])
                found = [uid for uid in sorted(self.letters) if uid >= start]
                # сервер по RFC всегда возвращает и последнее письмо,
                # даже если оно старше запрошенной границы
                if not found and self.letters:
                    found = [max(self.letters)]
            else:
                found = sorted(self.letters)
            return "OK", [" ".join(str(uid) for uid in found).encode()]
        if command == "FETCH":
            uid = int(args[0])
            raw = self.letters.get(uid)
            self.fetched.append(uid)
            if raw is None:
                return "OK", [b")"]
            header = "{0} (UID {0} RFC822 {1})".format(uid, len(raw))
            return "OK", [(header.encode("ascii"), raw), b")"]
        raise AssertionError("неожиданная команда: {0}".format(command))

    def logout(self):
        pass


class TestUtf7(unittest.TestCase):
    """Кодировка имён папок (RFC 3501)."""

    def test_roundtrip_names(self):
        for name in ("Встречи", "INBOX", "Приглашения с коллегами",
                     "Встречи/Планёрки", "A&B", "Отдел.Совещания"):
            self.assertEqual(
                mailfetch._utf7_decode(mailfetch._utf7_encode(name)), name)

    def test_ascii_and_ampersand(self):
        self.assertEqual(mailfetch._utf7_encode("INBOX"), "INBOX")
        self.assertEqual(mailfetch._utf7_encode("A&B"), "A&-B")
        self.assertEqual(mailfetch._utf7_decode("A&-B"), "A&B")

    def test_broken_tail_kept(self):
        self.assertEqual(mailfetch._utf7_decode("AB&xx"), "AB&xx")


class TestExtractParts(unittest.TestCase):
    """Разбор письма: календарные части вынуты, кодировка угадана."""

    def test_inline_text_calendar(self):
        parts = mailfetch.extract_calendar_parts(
            _letter_with_ics(ICS_MEET))
        self.assertEqual(len(parts), 1)
        self.assertIn("Планёрка по проекту", parts[0])

    def test_attachment_by_filename(self):
        parts = mailfetch.extract_calendar_parts(
            _letter_with_ics(ICS_MEET, as_attachment=True))
        self.assertEqual(len(parts), 1)
        self.assertIn("Планёрка по проекту", parts[0])

    def test_cp1251_decoded(self):
        parts = mailfetch.extract_calendar_parts(
            _letter_with_ics(ICS_MEET, charset="windows-1251"))
        self.assertEqual(len(parts), 1)
        self.assertIn("Планёрка по проекту", parts[0])

    def test_plain_letter_gives_nothing(self):
        letter = (b"From: a@b.ru\r\nSubject: hi\r\n"
                  b"Content-Type: text/plain; charset=utf-8\r\n\r\n" +
                  "Просто письмо, без приглашений".encode("utf-8"))
        self.assertEqual(mailfetch.extract_calendar_parts(letter), [])

    def test_empty_and_broken_input(self):
        self.assertEqual(mailfetch.extract_calendar_parts(b""), [])
        self.assertEqual(mailfetch.extract_calendar_parts(None), [])


class TestPickFolder(unittest.TestCase):
    """Выбор папки: указанная пользователем или найденная сама."""

    def _folders(self, names):
        imap = _FakeImap({}, folders=names)
        return mailfetch.list_folders(imap)

    def test_auto_finds_russian_meetings(self):
        folders = self._folders(("INBOX", "Встречи", "Sent"))
        self.assertEqual(mailfetch.pick_folder(folders, ""), "Встречи")

    def test_auto_finds_english_and_nested(self):
        folders = self._folders(("INBOX", "MyStuff/Meetings"))
        self.assertEqual(mailfetch.pick_folder(folders, ""), "MyStuff/Meetings")

    def test_wanted_exact_case_insensitive(self):
        folders = self._folders(("INBOX", "Совещания Отдела"))
        self.assertEqual(mailfetch.pick_folder(folders, "совещания отдела"),
                         "Совещания Отдела")

    def test_wanted_missing_returned_as_is(self):
        folders = self._folders(("INBOX",))
        # имя указано, но его нет — доверяем пользователю: сервер
        # сам объяснит, если папки не существует
        self.assertEqual(mailfetch.pick_folder(folders, "Work"), "Work")

    def test_wanted_short_name_finds_nested(self):
        folders = self._folders(("INBOX", "INBOX/Встречи"))
        # пользователь вписал короткое имя — папка найдётся
        # и внутри другой папки
        self.assertEqual(mailfetch.pick_folder(folders, "встречи"),
                         "INBOX/Встречи")

    def test_nothing_suitable(self):
        folders = self._folders(("INBOX", "Sent", "Drafts"))
        self.assertIsNone(mailfetch.pick_folder(folders, ""))


class TestFetchVia(unittest.TestCase):
    """Опрос папки: инкремент по UID и метке UIDVALIDITY."""

    def test_first_sync_reads_all(self):
        imap = _FakeImap({1: _letter_with_ics(ICS_MEET),
                          2: _letter_with_ics(ICS_MEET2)})
        result = mailfetch.fetch_via(imap, "", 0, "")
        self.assertEqual(result["folder"], "Встречи")
        self.assertEqual(len(result["ics"]), 2)
        self.assertEqual(result["last_uid"], 2)
        self.assertEqual(result["uidvalidity"], "7")
        self.assertEqual(imap.searches[0], ("ALL",))

    def test_incremental_reads_only_new_letters(self):
        imap = _FakeImap({1: _letter_with_ics(ICS_MEET)})
        first = mailfetch.fetch_via(imap, "", 0, "")
        self.assertEqual(imap.fetched, [1])
        # в ящик приходит новое приглашение
        imap.letters[2] = _letter_with_ics(ICS_MEET2)
        second = mailfetch.fetch_via(imap, "", first["last_uid"],
                                     first["uidvalidity"])
        self.assertEqual(imap.fetched, [1, 2])       # второй раз — только новое
        self.assertEqual(len(second["ics"]), 1)
        self.assertIn("Созвон с командой", second["ics"][0])
        self.assertEqual(second["last_uid"], 2)

    def test_uidvalidity_change_resets(self):
        imap = _FakeImap({1: _letter_with_ics(ICS_MEET)})
        first = mailfetch.fetch_via(imap, "", 0, "")
        # папку пересоздали: все письма читаются заново
        imap.uidvalidity = "8"
        second = mailfetch.fetch_via(imap, "", first["last_uid"],
                                     first["uidvalidity"])
        self.assertEqual(len(second["ics"]), 1)
        self.assertEqual(second["uidvalidity"], "8")

    def test_folder_not_found_is_fatal(self):
        imap = _FakeImap({}, folders=("INBOX", "Sent"))
        with self.assertRaises(mailfetch.MailError) as caught:
            mailfetch.fetch_via(imap, "", 0, "")
        self.assertTrue(caught.exception.fatal)
        self.assertIn("INBOX", str(caught.exception))

    def test_first_sync_capped_to_newest(self):
        letters = {uid: _letter_with_ics(ICS_MEET)
                  for uid in range(1, 21)}
        imap = _FakeImap(letters)
        result = mailfetch.fetch_via(imap, "", 0, "", limit=5)
        self.assertEqual(result["last_uid"], 20)
        self.assertEqual(len(result["ics"]), 5)

    def test_plain_letters_do_not_break_poll(self):
        imap = _FakeImap({1: b"From: a@b.ru\r\nSubject: hi\r\n\r\nplain",
                          2: _letter_with_ics(ICS_MEET)})
        result = mailfetch.fetch_via(imap, "", 0, "")
        self.assertEqual(len(result["ics"]), 1)


class TestConnectGuards(unittest.TestCase):
    """До соединения: пустой сервер или логин — честная фатальная ошибка."""

    def test_no_host(self):
        with self.assertRaises(mailfetch.MailError) as caught:
            mailfetch.connect("", "user@corp.ru", "pw")
        self.assertTrue(caught.exception.fatal)
        self.assertIn("IMAP", str(caught.exception))

    def test_no_login(self):
        with self.assertRaises(mailfetch.MailError) as caught:
            mailfetch.connect("imap.x.ru", "  ", "pw")
        self.assertTrue(caught.exception.fatal)
        self.assertIn("логин", str(caught.exception))


class _FakeRoot:
    """root.after без окна: колбэк выполняется сразу, синхронно."""

    def after(self, _ms, function):
        function()


class _StubPanel:
    refreshes = 0

    def refresh(self):
        self.refreshes = getattr(self, "refreshes", 0) + 1


class _StubApp:
    """Минимальное приложение для цикла синхронизации."""

    def __init__(self, settings=None):
        import model
        self.store = model.TaskStore()
        self.settings = dict(settings or {})
        self.panel = _StubPanel()
        self.root = _FakeRoot()
        self.calendar_events = []
        self.saved_settings = 0

    def save_settings(self):
        self.saved_settings += 1

    def update_calendar_events(self, events, source):
        self.calendar_events = ical.merge_events(self.calendar_events,
                                                 events, source)


class TestSyncCycle(unittest.TestCase):
    """Почта в цикле синхронизации: кэш, состояние, статусы."""

    def _mail_result(self, ics_texts, last_uid=5, folder="Встречи"):
        return {"ics": ics_texts, "last_uid": last_uid,
                "uidvalidity": "7", "folder": folder,
                "messages": len(ics_texts), "ssl_warn": False}

    def test_mail_events_applied_with_source_mail(self):
        app = _StubApp({"event_lead_min": 5})
        sync = vkmail.VkMailSync(app)
        sync._finish_cycle(
            False, True, [], "", self._mail_result([ICS_MEET]), "", False)
        self.assertEqual(len(app.calendar_events), 1)
        event = app.calendar_events[0]
        self.assertEqual(event["title"], "Планёрка по проекту")
        self.assertEqual(event["source"], "mail")
        # состояние опроса — в настройках, чтобы не перечитывать письма
        self.assertEqual(app.settings["mail_last_uid"], 5)
        self.assertEqual(app.settings["mail_uidvalidity"], "7")
        self.assertEqual(app.saved_settings, 1)
        self.assertEqual(sync.last_error, "")
        self.assertTrue(sync.last_sync_at)
        self.assertGreater(app.panel.refreshes, 0)

    def test_mail_error_reported_state_kept(self):
        app = _StubApp({"event_lead_min": 5})
        sync = vkmail.VkMailSync(app)
        sync._finish_cycle(
            False, True, [], "", None, "сервер не принял логин", False)
        self.assertEqual(app.calendar_events, [])
        self.assertIn("сервер не принял логин", sync.last_error)
        self.assertNotIn("mail_last_uid", app.settings)
        self.assertFalse(sync.last_sync_at)

    def test_mail_does_not_duplicate_calendar(self):
        app = _StubApp({"event_lead_min": 5})
        sync = vkmail.VkMailSync(app)
        # календарь и почта отдают одну и ту же встречу
        sync._finish_cycle(
            True, True, [ICS_MEET], "",
            self._mail_result([ICS_MEET], last_uid=3), "", False)
        self.assertEqual(len(app.calendar_events), 1)
        self.assertEqual(app.calendar_events[0]["source"], "vk")

    def test_full_cycle_with_patched_fetch(self):
        app = _StubApp({"event_lead_min": 5, "mail_enabled": True,
                        "mail_host": "imap.corp.ru",
                        "mail_login": "user@corp.ru"})
        sync = vkmail.VkMailSync(app)
        original = mailfetch.fetch_meetings
        seen = {}

        def fake_fetch(host, login, _password, folder, last_uid,
                       uidvalidity):
            seen["host"] = host
            seen["login"] = login
            seen["folder"] = folder
            seen["last_uid"] = last_uid
            seen["uidvalidity"] = uidvalidity
            return self._mail_result([ICS_MEET])

        mailfetch.fetch_meetings = fake_fetch
        try:
            sync._cycle()
        finally:
            mailfetch.fetch_meetings = original
        # сервер и логин подхвачены из настроек
        self.assertEqual(seen["host"], "imap.corp.ru")
        self.assertEqual(seen["login"], "user@corp.ru")
        self.assertEqual(len(app.calendar_events), 1)
        self.assertEqual(app.calendar_events[0]["source"], "mail")

    def test_no_source_reports_honestly(self):
        app = _StubApp({"event_lead_min": 5})
        sync = vkmail.VkMailSync(app)
        sync._cycle()
        self.assertFalse(sync.last_sync_at)
        self.assertEqual(app.calendar_events, [])

    def test_split_host_port(self):
        self.assertEqual(mailfetch._split_host_port("imap.x.ru"),
                         ("imap.x.ru", 993))
        self.assertEqual(mailfetch._split_host_port("imaps://imap.x.ru"),
                         ("imap.x.ru", 993))
        self.assertEqual(mailfetch._split_host_port("imap.x.ru:143"),
                         ("imap.x.ru", 143))
        self.assertEqual(mailfetch._split_host_port("  "),
                         ("", 993))


class TestStatusTexts(unittest.TestCase):
    """Строки статусов готовы и с форматированием не спорят."""

    def test_mail_status_format(self):
        line = texts.MAIL_STATUS_OK.format(count=2, folder="Встречи",
                                           when="14:32")
        self.assertIn("Встречи", line)
        self.assertIn("14:32", line)
        texts.MAIL_STATUS_OK_EMPTY.format(folder="Встречи", when="14:32")
        texts.MAIL_STATUS_ERROR.format(error="нет связи")

    def test_help_describes_mail(self):
        self.assertIn("ПОЧТОВАЯ ПАПКА ПРИГЛАШЕНИЙ (IMAP)", texts.VK_HELP_TEXT)
        self.assertIn("ТРИ СПОСОБА", texts.VK_HELP_TEXT)
        # адрес стандартного сервера назван в справке для личной VK Почты;
        # корпоративная проверяется кнопкой диагностики, а не догадкой
        self.assertIn("imap.mail.ru", texts.VK_HELP_TEXT)
        self.assertIn("Проверить подключение", texts.VK_HELP_TEXT)
        self.assertIn("Проверить подключение", texts.MAIL_CRED_HINT)
        # порт из служебных заголовков (56874) объявлен непригодным
        self.assertIn("56874", texts.MAIL_CRED_HINT)
        self.assertIn("Пароли для внешних приложений", texts.VK_HELP_TEXT)
        # единые учётные данные: календарь и почта без повторного ввода
        self.assertIn("вводятся один раз", texts.VK_HELP_TEXT)
        self.assertIn("те же", texts.MAIL_HINT)


if __name__ == "__main__":
    unittest.main()
