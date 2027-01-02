# -*- coding: utf-8 -*-
"""Тесты раунда 25: три строки выбора напоминания, выход слева,
ответы «Иду» / «Не иду» / «Может быть» с отправкой в календарь.

Пользовательские требования раунда:
  — вариант «не напоминать» убран полностью: в одной визуальной
    строке — «Напомнить: <паттерны>», ниже — «В течении:», ниже —
    «Период: <календарь>»;
  — приоритет выбора: «Период:» и «В течении:» сильнее меток
    «Напомнить:»; одновременно «В течении:» и «Период:» выбрать
    нельзя — под строкой выбора появляется красная надпись
    «Не корректный выбор», задача не создаётся;
  — кнопка «Ок» убрана: применяется Enter или значок «Плюс»;
  — кнопка закрытия программы — слева, возле «параметров», чтобы
    случайно не закрыть ПО вместо сворачивания;
  — «Пойдёте?» даёт три ответа, как в самой встрече VK Почты:
    «Иду», «Не иду», «Может быть»; ответ фактически отправляется
    в календарь; функция включается галочкой «Реакция на событие
    календаря» и показывает кнопки в списке событий и уведомлениях.
"""
import datetime as _dt
import os
import shutil
import sys
import tempfile
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

import ical  # noqa: E402
import scheduler  # noqa: E402
import settings as settings_mod  # noqa: E402
import storage as storage_mod  # noqa: E402
import util  # noqa: E402
import vkmail  # noqa: E402

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))

# встреча в примере — завтра: parse_events оставляет только ещё
# не начавшиеся встречи, и жёсткая дата в примере умирала бы
# вместе с наступившим днём
_MEET_DAY = (_dt.datetime.now(_dt.timezone.utc)
             + _dt.timedelta(days=1))
_MEET_START = _MEET_DAY.strftime("%Y%m%dT090000Z")
_MEET_END = _MEET_DAY.strftime("%Y%m%dT100000Z")

SAMPLE_ICS = (
    "BEGIN:VCALENDAR\r\n"
    "PRODID:-//VK//Mail Calendar//EN\r\n"
    "VERSION:2.0\r\n"
    "BEGIN:VEVENT\r\n"
    "UID:meet-25@vk\r\n"
    "SUMMARY:Планинг с заказчиком\r\n"
    "DTSTART:" + _MEET_START + "\r\n"
    "DTEND:" + _MEET_END + "\r\n"
    "ORGANIZER;CN=Руководитель:mailto:boss@vtb.ru\r\n"
    "ATTENDEE;CN=Иван Иванов;ROLE=REQ-PARTICIPANT;"
    "PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:ivanov@vtb.ru\r\n"
    "ATTENDEE;CN=Коллега;PARTSTAT=ACCEPTED:mailto:other@vtb.ru\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n")


def _event(uid, title, start, end, **extra):
    record = {"uid": uid, "title": title, "start": start, "end": end,
              "all_day": False, "location": "", "room": "",
              "source": "vk", "lead_min": None, "notified": False,
              "start_notified": False}
    record.update(extra)
    return record


class TestRsvpIcs(unittest.TestCase):
    """PARTSTAT участника в тексте .ics — чистыми функциями vkmail."""

    def test_partstat_replaced_for_matching_attendee(self):
        out = vkmail.set_attendee_partstat(SAMPLE_ICS, "ivanov@vtb.ru",
                                           "TENTATIVE")
        self.assertIsNotNone(out)
        self.assertIn("PARTSTAT=TENTATIVE", out)
        self.assertNotIn("NEEDS-ACTION", out)
        # чужой ответ и остальные параметры не тронуты
        self.assertIn("PARTSTAT=ACCEPTED:mailto:other@vtb.ru", out)
        self.assertIn("RSVP=TRUE", out)
        self.assertIn("ROLE=REQ-PARTICIPANT", out)
        self.assertIn("CN=Иван Иванов", out)

    def test_mailto_compare_is_case_insensitive(self):
        out = vkmail.set_attendee_partstat(SAMPLE_ICS, "Ivanov@VTB.RU",
                                           "DECLINED")
        self.assertIsNotNone(out)
        self.assertIn("PARTSTAT=DECLINED", out)

    def test_no_matching_attendee_returns_none(self):
        self.assertIsNone(vkmail.set_attendee_partstat(
            SAMPLE_ICS, "nobody@vtb.ru", "ACCEPTED"))

    def test_folded_lines_are_unfolded_and_refolded(self):
        # длинная строка с многобайтовым CN: свёрнута сервером,
        # программа должна склеить и вернуть корректную свёртку
        long_name = "Очень Длинное Отчество Фамилия Сотрудника" * 3
        folded = ("ATTENDEE;CN={0};PARTSTAT=NEEDS-ACTION"
                  ":mailto:ivanov@vtb.ru\r\n".format(long_name))
        folded = folded[:74] + "\r\n " + folded[74:]
        text = SAMPLE_ICS.replace(
            "ATTENDEE;CN=Иван Иванов;ROLE=REQ-PARTICIPANT;"
            "PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:ivanov@vtb.ru\r\n",
            folded)
        out = vkmail.set_attendee_partstat(text, "ivanov@vtb.ru", "ACCEPTED")
        self.assertIsNotNone(out)
        for line in out.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75,
                                 "строка длиннее 75 байтов: {0}".format(
                                     line[:50]))
        logical = vkmail._unfold_lines(out)
        self.assertTrue(any("PARTSTAT=ACCEPTED" in line and long_name in line
                            for line in logical),
                        "логическая строка потерялась при свёртке")

    def test_quoted_param_with_semicolon_survives(self):
        text = SAMPLE_ICS.replace(
            "CN=Иван Иванов;", 'CN="Иванов; Иван";')
        out = vkmail.set_attendee_partstat(text, "ivanov@vtb.ru", "ACCEPTED")
        self.assertIsNotNone(out)
        self.assertIn('CN="Иванов; Иван"', out)

    def test_send_rsvp_reasons_without_network(self):
        # без логина и пароля — вежливый отказ без сети
        ok, reason = vkmail.send_rsvp({"href": "https://x", "ics": SAMPLE_ICS},
                                      "", "", "going")
        self.assertFalse(ok)
        self.assertEqual(reason, vkmail.RSVP_NO_LOGIN)
        # лента без адреса события (публикация OWA) — ответ только
        # в Напоминалке
        ok, reason = vkmail.send_rsvp(None, "ivanov@vtb.ru", "pw", "going")
        self.assertFalse(ok)
        self.assertEqual(reason, vkmail.RSVP_NO_RESOURCE)
        ok, reason = vkmail.send_rsvp({"href": "https://x", "ics": SAMPLE_ICS},
                                      "nobody@vtb.ru", "pw", "going")
        self.assertFalse(ok)
        self.assertEqual(reason, vkmail.RSVP_NO_ATTENDEE)

    def test_send_rsvp_puts_updated_event(self):
        seen = []

        def fake_try_request(url, login, password, **kwargs):
            seen.append((url, login, password, kwargs))
            return "", False

        original = vkmail._try_request
        vkmail._try_request = fake_try_request
        try:
            ok, reason = vkmail.send_rsvp(
                {"href": "https://caldav/ev1.ics", "ics": SAMPLE_ICS},
                "ivanov@vtb.ru", "pw", "declined")
        finally:
            vkmail._try_request = original
        self.assertTrue(ok, reason)
        self.assertEqual(len(seen), 1)
        url, login, _password, kwargs = seen[0]
        self.assertEqual(url, "https://caldav/ev1.ics")
        self.assertEqual(login, "ivanov@vtb.ru")
        self.assertEqual(kwargs.get("method"), "PUT")
        self.assertIn("text/calendar",
                      kwargs.get("headers", {}).get("Content-Type", ""))
        body = kwargs["data"].decode("utf-8")
        self.assertIn("PARTSTAT=DECLINED", body)
        self.assertNotIn("NEEDS-ACTION", body)


class TestMultistatusPairs(unittest.TestCase):
    """REPORT-ответ разбирается на пары (href, .ics)."""

    XML = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<D:multistatus xmlns:D="DAV:" '
        'xmlns:C="urn:ietf:params:xml:ns:caldav">\n'
        ' <D:response>\n'
        '  <D:href>/caldav/me/ev1.ics</D:href>\n'
        '  <C:calendar-data>BEGIN:VEVENT\n'
        'UID:ev1\nSUMMARY:Первая\nEND:VEVENT</C:calendar-data>\n'
        ' </D:response>\n'
        ' <D:response>\n'
        '  <D:href>/caldav/me/ev2.ics</D:href>\n'
        '  <C:calendar-data>BEGIN:VEVENT\n'
        'UID:ev2\nSUMMARY:Вторая\nEND:VEVENT</C:calendar-data>\n'
        ' </D:response>\n'
        '</D:multistatus>\n')

    def test_pairs_carry_hrefs(self):
        pairs = vkmail._calendar_data_from_multistatus(
            self.XML, "https://caldav.vtb.ru/principal/")
        self.assertEqual(len(pairs), 2)
        hrefs = [href for href, _body, _etag in pairs]
        self.assertIn("https://caldav.vtb.ru/caldav/me/ev1.ics", hrefs)
        self.assertIn("https://caldav.vtb.ru/caldav/me/ev2.ics", hrefs)
        self.assertTrue(all("BEGIN:VEVENT" in body
                            for _h, body, _e in pairs))
        # версий (getetag) в этом ответе нет — они просто пустые
        self.assertTrue(all(etag is None for _h, _b, etag in pairs))

    def test_calendar_data_outside_response_gets_no_href(self):
        xml = ('<D:multistatus xmlns:D="DAV:">'
               '<C:calendar-data xmlns:C="urn:ietf:params:xml:ns:caldav">'
               'BEGIN:VEVENT\nUID:x\nEND:VEVENT</C:calendar-data>'
               '</D:multistatus>')
        pairs = vkmail._calendar_data_from_multistatus(xml, "https://x/")
        self.assertEqual(pairs, [(None, "BEGIN:VEVENT\nUID:x\nEND:VEVENT",
                                 None)])

    def test_fetch_endpoint_returns_pairs_for_plain_ics(self):
        original = vkmail._try_request

        def fake(url, login, password, **kwargs):
            if kwargs.get("method") == "REPORT":
                raise vkmail.SyncError("нет CalDAV")
            return SAMPLE_ICS, False

        vkmail._try_request = fake
        try:
            pairs, _warn = vkmail._fetch_endpoint(
                "https://example/feed.ics", "", "")
        finally:
            vkmail._try_request = original
        self.assertEqual(pairs, [(None, SAMPLE_ICS, None)])


class TestRsvpSettings(unittest.TestCase):
    """Галочка «Реакция на событие календаря»: умолчание и хранение."""

    def test_default_is_on(self):
        self.assertTrue(settings_mod.DEFAULTS["rsvp_enabled"])

    def test_sanitize_keeps_bool(self):
        data = settings_mod.sanitize({"rsvp_enabled": False})
        self.assertFalse(data["rsvp_enabled"])
        data = settings_mod.sanitize({"rsvp_enabled": "да"})
        self.assertTrue(data["rsvp_enabled"])

    def test_storage_roundtrip_send_state(self):
        directory = tempfile.mkdtemp(prefix="napominalka_r25_store_")
        try:
            store = storage_mod.Storage(directory)
            start = time.time() + 3600
            events = [_event("s1", "Демо", start, None, rsvp="tentative",
                             rsvp_send="sent")]
            store.save_calendar_events(events)
            loaded = store.load_calendar_events()
            self.assertEqual(loaded[0]["rsvp"], "tentative")
            self.assertEqual(loaded[0]["rsvp_send"], "sent")
            # прежний ответ «не хочу» читается как «не иду»
            events[0]["rsvp"] = "no_want"
            events[0]["rsvp_send"] = "fail"
            events[0]["rsvp_error"] = "нет связи"
            store.save_calendar_events(events)
            loaded = store.load_calendar_events()
            self.assertEqual(loaded[0]["rsvp"], "declined")
            self.assertEqual(loaded[0]["rsvp_send"], "fail")
            self.assertEqual(loaded[0]["rsvp_error"], "нет связи")
            # мусор не выживает
            events[0]["rsvp_send"] = "куда-то"
            store.save_calendar_events(events)
            self.assertIsNone(store.load_calendar_events()[0]["rsvp_send"])
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_merge_carries_send_state_through_sync(self):
        start = time.time() + 3600
        stored = [_event("m1", "Демо", start, None, rsvp="going",
                         rsvp_send="sent")]
        fresh = [_event("m1", "Демо", start, None)]
        merged = ical.merge_events(stored, fresh, "vk")
        self.assertEqual(merged[0]["rsvp"], "going")
        self.assertEqual(merged[0]["rsvp_send"], "sent")


if tk is not None and HAVE_DISPLAY:

    class _UiBase(unittest.TestCase):
        """Живое приложение во временной папке."""

        def setUp(self):
            self.data_dir = tempfile.mkdtemp(prefix="napominalka_r25_")
            import main as main_mod
            import texts
            self.texts = texts
            self.main_mod = main_mod
            self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
            self.app.settings["hide_delay_sec"] = 9999

        def tearDown(self):
            try:
                self.app.quit_app()
            except Exception:
                pass
            try:
                self.app.root.destroy()
            except Exception:
                pass
            shutil.rmtree(self.data_dir, ignore_errors=True)

        def _pump(self, seconds, condition=None, timeout=None):
            deadline = time.time() + (timeout or seconds)
            while time.time() < deadline:
                try:
                    self.app.root.update()
                except tk.TclError:
                    return False
                if condition is not None and condition():
                    return True
                time.sleep(0.05)
            try:
                self.app.root.update()
            except tk.TclError:
                pass
            return False if condition is not None else True

        @staticmethod
        def _descendants(widget):
            out = []
            for child in widget.winfo_children():
                out.append(child)
                out.extend(_UiBase._descendants(child))
            return out

        def _labels(self, window):
            return [str(child.cget("text"))
                    for child in self._descendants(window)
                    if isinstance(child, tk.Label)]

        def _buttons(self, window, widget_class):
            return [item for item in self._descendants(window)
                    if isinstance(item, widget_class)]

        def _input_entries(self):
            return [item for item in
                    self._descendants(self.app.panel.input_frame)
                    if isinstance(item, tk.Entry)]

        def _days_entry(self):
            for entry in self._input_entries():
                if str(entry.cget("width")) in ("2",):
                    return entry
            return None

    class TestReminderRowsUi(_UiBase):
        """«Напомнить:», «В течении:», «Период:» — три строки и без
        варианта «не напоминать»."""

        def _open_input(self):
            panel = self.app.panel
            panel.show()
            panel.toggle_input(True)
            # раунд 33: строки «В течении», «Периода», «Периодичности»
            # спрятаны за кнопкой «Доп. параметры» — открываем блок:
            # тесты строки выбора работают с видимыми виджетами
            panel._toggle_extras()
            self._pump(0.2)
            return panel

        def test_no_never_reminder_option(self):
            import widgets
            panel = self._open_input()
            # метки — только три быстрые, «none» не существует
            self.assertEqual(set(panel.chips), set(self.texts.CHIP_ORDER))
            all_text = " ".join(self._labels(panel.input_frame)) + " " + \
                " ".join(str(chip.text) for chip in
                         self._buttons(panel.input_frame, widgets.TextChip))
            self.assertNotIn("Без напоминания", all_text)
            self.assertNotIn("без напоминания", all_text)
            self.assertFalse(hasattr(self.texts, "CHIP_NO_REMINDER"))
            self.assertFalse(hasattr(self.texts, "WITHIN_APPLY"))

        def test_chips_behave_like_radio(self):
            panel = self._open_input()
            # одна из меток выбрана всегда — по умолчанию «30 мин»
            self.assertEqual(self.app.input_chip, "30m")
            self.assertTrue(panel.chips["30m"].selected)
            # переключение снимает прежнюю, подсвечивает новую
            panel._pick_chip("2h")
            self.assertFalse(panel.chips["30m"].selected)
            self.assertTrue(panel.chips["2h"].selected)
            # повторный щелчок по выбранной НЕ снимает выбор —
            # «не напоминать» больше не существует
            panel._pick_chip("2h")
            self.assertEqual(self.app.input_chip, "2h")
            self.assertTrue(panel.chips["2h"].selected)

        def test_three_rows_in_order(self):
            panel = self._open_input()
            frame = panel.chip_rows_frame
            rows = {}
            for child in self._descendants(frame):
                if isinstance(child, tk.Label):
                    text = str(child.cget("text"))
                    if text in (self.texts.CHIP_ROW_TITLE,
                                self.texts.WITHIN_LABEL,
                                self.texts.PERIOD_LABEL):
                        rows.setdefault(text, child.winfo_rooty())
            self.assertIn(self.texts.CHIP_ROW_TITLE, rows)
            self.assertIn(self.texts.WITHIN_LABEL, rows)
            self.assertIn(self.texts.PERIOD_LABEL, rows)
            # «Напомнить:» выше «В течении:», та выше «Периода:»
            self.assertLess(rows[self.texts.CHIP_ROW_TITLE],
                            rows[self.texts.WITHIN_LABEL])
            self.assertLess(rows[self.texts.WITHIN_LABEL],
                            rows[self.texts.PERIOD_LABEL])
            # подсказка «выбрать дату» — в строке «Периода:»
            self.assertIn(self.texts.PERIOD_CHIP,
                          self._labels(panel.input_frame))

        def test_no_ok_button_anywhere_in_input(self):
            import widgets
            panel = self._open_input()
            oks = [b for b in self._buttons(panel.input_frame,
                                            widgets.VistaButton)]
            self.assertEqual(oks, [], "кнопка «Ок» должна была исчезнуть")

        def test_enter_in_days_field_sets_within(self):
            panel = self._open_input()
            entry = self._days_entry()
            self.assertIsNotNone(entry)
            entry.set_value("3")
            entry.focus_set()
            entry.event_generate("<Return>", when="now")
            self._pump(0.1)
            self.assertEqual(self.app.input_within, 3)
            # красной строки нет — выбор корректен
            self.assertEqual(str(panel._input_warn.cget("text")), "")
            self.assertFalse(panel._input_warn.winfo_ismapped())

        def test_bad_days_shows_red_line_under_chips(self):
            panel = self._open_input()
            entry = self._days_entry()
            entry.set_value("сто")
            entry.focus_set()
            entry.event_generate("<Return>", when="now")
            self._pump(0.1)
            # выбор не применился, красная строка говорит о некорректности
            self.assertIsNone(self.app.input_within)
            self.assertEqual(str(panel._input_warn.cget("text")),
                             self.texts.WITHIN_BAD_DAYS)
            self.assertTrue(panel._input_warn.winfo_ismapped())
            self.assertEqual(str(panel._input_warn.cget("fg")),
                             self.main_mod.theme.COLORS["danger"])
            # исправили — красная строка ушла
            entry.set_value("5")
            entry.event_generate("<Return>", when="now")
            self._pump(0.1)
            self.assertEqual(self.app.input_within, 5)
            self.assertFalse(panel._input_warn.winfo_ismapped())

        def test_conflict_blocks_task_creation_with_red_line(self):
            import widgets
            panel = self._open_input()
            # выбрали срок «В течении: 3 дн.»
            entry = self._days_entry()
            entry.set_value("3")
            entry.focus_set()
            entry.event_generate("<Return>", when="now")
            self._pump(0.1)
            self.assertEqual(self.app.input_within, 3)
            # и период «С … ПО …» — как будто выбрали две даты в календаре
            when = time.time() + 5 * 86400
            self.app.input_period = (when, when + 3 * 86400)
            panel._sync_period_state()
            panel._sync_input_warn()
            self._pump(0.1)
            # красная строка «Не корректный выбор» — под «Напомнить:»
            self.assertEqual(str(panel._input_warn.cget("text")),
                             self.texts.INPUT_WARN_CONFLICT)
            self.assertIn("Не корректный выбор",
                          str(panel._input_warn.cget("text")))
            self.assertTrue(panel._input_warn.winfo_ismapped())
            # Enter по полю задачи задачу НЕ создаёт
            panel.entry.set_value("Не создать")
            panel.entry.focus_set()
            panel.entry.event_generate("<Return>", when="now")
            self._pump(0.2)
            self.assertEqual(len(self.app.store.active()), 0)
            # сняли срок крестиком — конфликт ушёл, задача создаётся
            self.assertIsNotNone(panel._within_clear)
            panel._within_clear.command()
            self._pump(0.1)
            self.assertFalse(panel._input_warn.winfo_ismapped())
            panel.entry.event_generate("<Return>", when="now")
            self._pump(0.2)
            tasks = self.app.store.active()
            self.assertEqual(len(tasks), 1)
            # приоритет за «Периодом:» — задача получила его дату
            self.assertAlmostEqual(tasks[0].remind_at, when, delta=2)

        def test_priority_period_beats_chip_and_within_helper(self):
            self.app.input_chip = "2h"
            self.app.input_within = 2
            self.app.input_period = (time.time() + 3600,
                                     time.time() + 5 * 86400)
            got, end, kind = self.app.effective_input_span()
            self.assertAlmostEqual(got, self.app.input_period[0], delta=2)
            self.assertAlmostEqual(end, self.app.input_period[1], delta=2)
            self.assertEqual(kind, "period")
            self.app.input_period = None
            got, end, kind = self.app.effective_input_span()
            # «В течении» даёт СРОК: первое упоминание — завтра
            self.assertGreater(got, time.time() + 86400 - 10)
            self.assertLess(got, time.time() + 86400 + 10)
            self.assertIsNotNone(end)
            self.assertEqual(kind, "within")

        def test_chip_alone_applies_and_resets_extras(self):
            panel = self._open_input()
            panel._pick_chip("tomorrow")
            panel.entry.set_value("Позвонить складу")
            before = time.time()
            panel.entry.focus_set()
            panel.entry.event_generate("<Return>", when="now")
            self._pump(0.2)
            tasks = self.app.store.active()
            self.assertEqual(len(tasks), 1)
            # «Завтра» = ровно 24 часа, приоритетов выше не выбрали
            self.assertGreaterEqual(tasks[0].remind_at, before + 86400 - 5)
            self.assertLessEqual(tasks[0].remind_at, time.time() + 86400 + 5)

        def test_within_beats_chip(self):
            panel = self._open_input()
            panel._pick_chip("2h")
            entry = self._days_entry()
            entry.set_value("2")
            entry.focus_set()
            entry.event_generate("<Return>", when="now")
            self._pump(0.1)
            panel.entry.set_value("Отчёт в течение двух дней")
            before = time.time()
            panel.entry.focus_set()
            panel.entry.event_generate("<Return>", when="now")
            self._pump(0.2)
            tasks = self.app.store.active()
            self.assertEqual(len(tasks), 1)
            # «В течении: 2 дн.» сильнее метки «2 часа»: первое
            # упоминание — завтра, задача-срок живёт до конца срока
            self.assertGreaterEqual(tasks[0].remind_at, before + 86400 - 5)
            self.assertLessEqual(tasks[0].remind_at,
                                 time.time() + 86400 + 5)
            self.assertIsNotNone(tasks[0].period_end)
            self.assertGreater(tasks[0].period_end, tasks[0].remind_at)
            self.assertEqual(tasks[0].span_kind, "within")
            # после создания выбор сброшен — дата была нужна одной задаче
            self.assertIsNone(self.app.input_within)
            self.assertIsNone(self.app.input_period)

        def test_period_chip_click_opens_calendar_and_cross_clears(self):
            # раунд 32: щелчок по метке периода — «изменить» в календаре,
            # а снятие — крестиком рядом с меткой
            import widgets
            panel = self._open_input()
            when = time.time() + 86400 * 3
            self.app.input_period = (when, when + 2 * 86400)
            panel._sync_period_state()
            panel.update_idletasks()
            self._pump(0.2)
            chips = self._buttons(panel.input_frame, widgets.TextChip)
            date_chips = [chip for chip in chips if chip.key == "period"]
            self.assertEqual(len(date_chips), 1)
            self.assertTrue(date_chips[0].selected)
            # щелчок по метке НЕ стирает период: открывается календарь
            date_chips[0].command("period")
            self._pump(0.25)
            self.assertEqual(len(self.app.pickers), 1)
            self.assertIsNotNone(self.app.input_period)
            self.app.pickers[0].close()
            self._pump(0.1)
            self.assertEqual(self.app.pickers, [])
            # снимается выбор крестиком рядом с меткой
            crosses = [b for b in self._buttons(panel.input_frame,
                                                widgets.FlatButton)
                       if b.icon == "close"
                       and b.master is panel._period_state]
            self.assertEqual(len(crosses), 1)
            crosses[0].command()
            self._pump(0.1)
            self.assertIsNone(self.app.input_period)
            self.assertIn(self.texts.PERIOD_CHIP,
                          self._labels(panel.input_frame))

        def test_empty_enter_clears_within(self):
            panel = self._open_input()
            entry = self._days_entry()
            entry.set_value("4")
            entry.focus_set()
            entry.event_generate("<Return>", when="now")
            self._pump(0.1)
            self.assertEqual(self.app.input_within, 4)
            entry.set_value("")
            entry.event_generate("<Return>", when="now")
            self._pump(0.1)
            self.assertIsNone(self.app.input_within)

        def test_postpone_block_has_chips_and_no_span_rows(self):
            # раунд 32: «В течении» и «Период» — только при создании
            # задачи; в переносе их больше нет, как и кнопки «Ок»
            import widgets
            panel = self.app.panel
            task = self.app.add_task("Задача на вечер", "medium", "2h")
            panel.show()
            panel._switch_tab("active")
            panel.postponing.add(task.id)
            panel.refresh()
            self._pump(0.2)
            labels = " ".join(self._labels(panel.inner))
            self.assertNotIn(self.texts.PERIOD_LABEL, labels)
            self.assertNotIn(self.texts.WITHIN_LABEL, labels)
            self.assertIn(self.texts.POSTPONE_TITLE, labels)
            self.assertIn(self.texts.POSTPONE_PRIORITY_LABEL, labels)
            # «Ок» в переносе тоже нет
            oks = [b for b in self._buttons(panel.inner, widgets.VistaButton)
                   if str(b.text) == "Ок"]
            self.assertEqual(oks, [])
            # быстрые метки переноса живы
            chip_texts = [chip.text for chip
                          in self._buttons(panel.inner, widgets.TextChip)]
            for key in self.texts.CHIP_ORDER:
                self.assertIn(self.texts.CHIP_LABELS[key], chip_texts)

    class TestExitButtonLeftUi(_UiBase):
        """Кнопка закрытия — слева, возле «параметров»."""

        def test_exit_sits_left_next_to_gear(self):
            panel = self.app.panel
            panel.show()
            self._pump(0.3)
            header = panel.header
            exit_xy = header.coords(panel._hw_exit)
            hide_xy = header.coords(panel._hw_hide)
            gear_xy = header.coords(panel._hw_gear)
            self.assertEqual(exit_xy[0], 72)
            self.assertEqual(gear_xy[0], 40)
            # «свернуть» осталась у правого края, выход — далеко от неё
            width = header.winfo_width()
            self.assertGreater(exit_xy[0], gear_xy[0])
            self.assertAlmostEqual(hide_xy[0], width - 8, delta=1)
            self.assertLess(exit_xy[0], width / 2)

    class TestRsvpUi(_UiBase):
        """«Иду» / «Не иду» / «Может быть»: тексты, галочка, отправка."""

        def setUp(self):
            super().setUp()
            self._saved_send = self.main_mod.vkmail.send_rsvp

        def tearDown(self):
            self.main_mod.vkmail.send_rsvp = self._saved_send
            super().tearDown()

        def _due_event(self, uid="r25-1", minutes=2):
            start = time.time() + minutes * 60
            event = _event(uid, "Планинг с заказчиком", start, start + 1800)
            self.app.calendar_events = [event]
            return event

        def test_texts_match_vk_mail(self):
            self.assertEqual(self.texts.RSVP_GOING, "Иду")
            self.assertEqual(self.texts.RSVP_DECLINED, "Не иду")
            self.assertEqual(self.texts.RSVP_TENTATIVE, "Может быть")
            self.assertEqual(ical.RSVP_VALUES,
                             ("going", "declined", "tentative"))

        def test_panel_card_offers_three_chips(self):
            import widgets
            event = self._due_event(uid="r25-chips")
            panel = self.app.panel
            panel.show()
            panel._switch_tab("calendar")
            self._pump(0.2)
            labels = " ".join(self._labels(panel.inner))
            self.assertIn("Пойдёте?", labels)
            chips = " ".join(str(chip.text) for chip in
                             self._buttons(panel.inner, widgets.TextChip))
            for word in ("Иду", "Не иду", "Может быть"):
                self.assertIn(word, chips)

        def test_setting_hides_rsvp_in_panel_and_toast(self):
            import widgets
            event = self._due_event(uid="r25-off")
            # галочка снята — строки «Пойдёте?» нет ни в списке…
            self.app.settings["rsvp_enabled"] = False
            self.assertFalse(self.app.rsvp_enabled())
            panel = self.app.panel
            panel.show()
            panel._switch_tab("calendar")
            self._pump(0.2)
            self.assertNotIn("Пойдёте?", " ".join(self._labels(panel.inner)))
            # …ни в уведомлении
            self.app.notifier.check()
            toast = self.app.notifier.toast
            self.assertIsNotNone(toast)
            self.assertNotIn("Пойдёте?", " ".join(self._labels(toast)))
            chips = [chip for chip in self._buttons(toast, widgets.TextChip)]
            self.assertEqual(chips, [])
            toast.close()
            # галочка возвращена — кнопки на месте
            self.app.settings["rsvp_enabled"] = True
            panel.refresh()
            self._pump(0.2)
            self.assertIn("Пойдёте?", " ".join(self._labels(panel.inner)))

        def test_local_answer_without_credentials(self):
            # календарь не подключён: ответ живёт в Напоминалке
            event = self._due_event(uid="r25-local")
            self.app.set_event_rsvp(event, "tentative")
            self.assertEqual(ical.event_rsvp(event), "tentative")
            self.assertEqual(event.get("rsvp_send"), "local")

        def test_answer_goes_to_calendar_and_shows_status(self):
            import widgets
            event = self._due_event(uid="r25-send")
            key = ical.event_key(event)
            self.app.remember_event_resources(
                {key: {"href": "https://caldav/ev1.ics", "ics": SAMPLE_ICS}})
            self.app.settings["vk_login"] = "ivanov@vtb.ru"
            self.app.settings["vk_password"] = "pw"
            calls = []

            def fake_send(resource, login, password, value):
                calls.append((resource["href"], login, value))
                return True, ""

            self.main_mod.vkmail.send_rsvp = fake_send
            self.app.set_event_rsvp(event, "going")
            self._pump(0.6, condition=lambda: calls, timeout=2)
            self.assertEqual(calls, [("https://caldav/ev1.ics",
                                      "ivanov@vtb.ru", "going")])
            # итог вернулся в поток интерфейса: «отправлено в календарь»
            self.assertEqual(event.get("rsvp_send"), "sent")
            panel = self.app.panel
            panel.show()
            panel._switch_tab("calendar")
            self._pump(0.3)
            labels = " ".join(self._labels(panel.inner))
            self.assertIn(self.texts.RSVP_STATUS_GOING, labels)
            self.assertIn(self.texts.RSVP_SENT_NOTE, labels)

        def test_failed_send_shows_red_note(self):
            event = self._due_event(uid="r25-fail")
            key = ical.event_key(event)
            self.app.remember_event_resources(
                {key: {"href": "https://caldav/ev1.ics", "ics": SAMPLE_ICS}})
            self.app.settings["vk_login"] = "ivanov@vtb.ru"
            self.app.settings["vk_password"] = "pw"

            def fake_send(_resource, _login, _password, _value):
                return False, "нет связи с сервером"

            self.main_mod.vkmail.send_rsvp = fake_send
            self.app.set_event_rsvp(event, "declined")
            self._pump(0.6, condition=lambda: event.get("rsvp_send") == "fail",
                       timeout=2)
            self.assertEqual(event.get("rsvp_send"), "fail")
            self.assertEqual(event.get("rsvp_error"), "нет связи с сервером")
            panel = self.app.panel
            panel.show()
            panel._switch_tab("calendar")
            self._pump(0.3)
            labels = " ".join(self._labels(panel.inner))
            self.assertIn(self.texts.RSVP_STATUS_DECLINED, labels)
            self.assertIn(self.texts.RSVP_FAIL_NOTE.format(
                error="нет связи с сервером"), labels)

        def test_sync_cycle_remembers_event_addresses(self):
            parsed = ical.parse_events(SAMPLE_ICS, time.time())
            self.assertTrue(parsed)
            pairs = [("https://caldav/ev1.ics", SAMPLE_ICS, '"e1"')]
            original = self.main_mod.vkmail.fetch_calendar

            def fake_fetch(_url, _login, _password):
                return pairs, False

            self.main_mod.vkmail.fetch_calendar = fake_fetch
            try:
                self.app.settings["vk_enabled"] = True
                self.app.settings["vk_url"] = "https://caldav/"
                self.app.sync._cycle(generation=self.app.sync._generation)
                self._pump(0.6, timeout=2)
            finally:
                self.main_mod.vkmail.fetch_calendar = original
            key = ical.event_key(parsed[0])
            resource = self.app._event_resources.get(key)
            self.assertIsNotNone(resource,
                                  "адрес события не запомнился после проверки")
            self.assertEqual(resource["href"], "https://caldav/ev1.ics")
            # версия события тоже запомнилась — по ней ответ уйдёт
            # с If-Match и не наткнётся на 412
            self.assertEqual(resource["etag"], '"e1"')

    class TestSettingsWindowUi(_UiBase):
        """Галочка «Реакция на событие календаря» в настройках."""

        def test_checkbox_present_and_collects(self):
            import settings_ui
            window = settings_ui.SettingsWindow(self.app)
            self._pump(0.2)
            boxes = [item for item in self._descendants(window)
                     if isinstance(item, tk.Checkbutton)
                     and str(item.cget("text")) == self.texts.SETTING_RSVP]
            self.assertEqual(len(boxes), 1)
            # сброс снимает галочку, выбор собирается в настройки
            window.var_rsvp.set(False)
            self.assertFalse(window._collect()["rsvp_enabled"])
            window.var_rsvp.set(True)
            self.assertTrue(window._collect()["rsvp_enabled"])
            window.close()
            self._pump(0.1)


if __name__ == "__main__":
    unittest.main()
