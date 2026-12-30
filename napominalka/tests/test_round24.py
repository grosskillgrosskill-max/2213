# -*- coding: utf-8 -*-
"""Тесты раунда 24: время по часам ПК, подтверждение встреч, новые
события, персональные мигающие рамки, «глаза» на уровне «Комнаты:»,
кнопка выхода, «Период:» и «В течении:».

Пользовательские требования раунда:
  — выход из программы удобной кнопкой в шапке, нежно-алого цвета;
  — событие календаря подтверждается кнопками ИДУ / НЕ ПРИДУ / НЕ ХОЧУ
    (в раунде 25 кнопки стали «Иду» / «Не иду» / «Может быть»);
  — время встреч и списков — всегда по установленному времени ПК
    (проверка пояса — при каждом обновлении календаря);
  — паттерны напоминаний: «30 мин», «2 часа», «Завтра» (ровно
    24 часа), «Период:» (календарь с датой и временем) и «В течении:»
    (число дней);
  — новое событие календаря уведомляется синей мигающей рамкой,
    просроченное — красной, изменённое — светофором;
  — мигает каждая карточка своей рамкой, общая рамка окна спокойна;
  — значок-«глаза» всегда на уровне надписи «Комната:», даже когда
    комната не указана или это не ссылка.
"""
import datetime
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

import ical  # noqa: E402
import scheduler  # noqa: E402
import settings as settings_mod  # noqa: E402
import storage as storage_mod  # noqa: E402
import util  # noqa: E402

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


def _event(uid, title, start, end, **extra):
    record = {"uid": uid, "title": title, "start": start, "end": end,
              "all_day": False, "location": "", "room": "",
              "source": "vk", "lead_min": None, "notified": False,
              "start_notified": False}
    record.update(extra)
    return record


class TestNewEventFlags(unittest.TestCase):
    """Метка «новая встреча»: появляется после синхронизации,
    живёт 15 минут и гасится реакцией."""

    def test_first_sync_does_not_flood_with_new_cards(self):
        # первый опрос после включения календаря: всё расписание
        # «новое» разом — карточек «новая встреча» быть не должно
        stored = []
        fresh = [_event("n1", "Планинг", time.time() + 3600, None)]
        merged = ical.merge_events(stored, fresh, "vk")
        self.assertTrue(all(not isinstance(e.get("new_flag"), dict)
                            for e in merged))

    def test_unchanged_event_stays_calm_between_syncs(self):
        # повторный опрос с тем же расписанием не рождает меток
        start = time.time() + 3600
        stored = [_event("n2", "Стендап", start, None, source="vk")]
        fresh = [_event("n2", "Стендап", start, None)]
        merged = ical.merge_events(stored, fresh, "vk")
        self.assertTrue(all(not isinstance(e.get("new_flag"), dict)
                            for e in merged))

    def test_new_flag_lives_15_minutes(self):
        self.assertTrue(ical.new_flag_alive({"at": time.time() - 899}))
        self.assertFalse(ical.new_flag_alive({"at": time.time() - 901}))
        self.assertFalse(ical.new_flag_alive(None))


class TestRsvpPersistence(unittest.TestCase):
    """Ответ ИДУ/НЕ ПРИДУ/НЕ ХОЧУ живёт на встрече и переживает всё."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r24_store_")
        self.storage = storage_mod.Storage(self.data_dir)

    def tearDown(self):
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def test_storage_keeps_rsvp_and_new_flag(self):
        start = time.time() + 3600
        events = [_event("r1", "Планинг", start, None,
                         rsvp="going",
                         new_flag={"at": time.time()})]
        self.storage.save_calendar_events(events)
        loaded = self.storage.load_calendar_events()
        self.assertEqual(loaded[0]["rsvp"], "going")
        self.assertIsInstance(loaded[0]["new_flag"], dict)
        # мусор в ответе не выживает после перезагрузки
        events[0]["rsvp"] = "куда хочу"
        self.storage.save_calendar_events(events)
        self.assertIsNone(self.storage.load_calendar_events()[0]["rsvp"])

    def test_merge_carries_rsvp_through_sync(self):
        # опрос календаря приносит ту же встречу с сервера заново —
        # ответ пользователя не теряется
        start = time.time() + 3600
        stored = [_event("r2", "Демо", start, start + 1800, rsvp="declined")]
        fresh = [_event("r2", "Демо", start, start + 1800)]
        merged = ical.merge_events(stored, fresh, "vk")
        self.assertEqual(merged[0]["rsvp"], "declined")
        # перенос встречи ответ тоже не стирает
        fresh[0]["start"] = start + 7200
        merged = ical.merge_events(stored, fresh, "vk")
        self.assertEqual(merged[0]["rsvp"], "declined")

    def test_event_rsvp_tolerates_garbage(self):
        # прежний третий ответ «не хочу» читается как «не иду» —
        # так старые ответы не пропадают после обновления
        self.assertEqual(ical.event_rsvp({"rsvp": "no_want"}), "declined")
        self.assertEqual(ical.event_rsvp({"rsvp": "going"}), "going")
        self.assertEqual(ical.event_rsvp({"rsvp": "tentative"}), "tentative")
        self.assertIsNone(ical.event_rsvp({"rsvp": "может быть"}))
        self.assertIsNone(ical.event_rsvp(None))
        self.assertIsNone(ical.event_rsvp({}))


class TestChipsRound24(unittest.TestCase):
    """Набор быстрых меток: три штуки, «Завтра» — 24 часа."""

    def test_only_three_quick_chips(self):
        import texts
        self.assertEqual(texts.CHIP_ORDER, ("30m", "2h", "tomorrow"))
        self.assertEqual(texts.CHIP_LABELS["30m"], "30 мин")
        self.assertEqual(texts.CHIP_LABELS["2h"], "2 часа")
        self.assertEqual(texts.CHIP_LABELS["tomorrow"], "Завтра")

    def test_tomorrow_chip_hint_says_24_hours(self):
        import texts
        self.assertIn("24 часа", texts.CHIP_TOMORROW_HINT)


if tk is not None and HAVE_DISPLAY:

    class _UiBase(unittest.TestCase):
        """Живое приложение во временной папке."""

        def setUp(self):
            self.data_dir = tempfile.mkdtemp(prefix="napominalka_r24_")
            import main as main_mod
            import texts
            self.texts = texts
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
            out = []
            for child in self._descendants(window):
                if isinstance(child, tk.Label):
                    out.append(str(child.cget("text")))
            return out

        def _buttons(self, window, widget_class):
            import widgets
            return [item for item in self._descendants(window)
                    if isinstance(item, widget_class)]

    class TestExitButton(_UiBase):
        """Кнопка выхода в шапке — на уровне «плюса» и «настроек»."""

        def test_exit_button_present_and_asks(self):
            app = self.app
            panel = app.panel
            panel.show()
            self._pump(0.2)
            # кнопка в шапке, нежно-алый значок питания
            self.assertTrue(hasattr(panel, "btn_exit"))
            import theme
            self.assertEqual(panel.btn_exit.color, theme.COLORS["exit_soft"])
            # раунд 28: щелчок не закрывает программу сразу —
            # сначала спрашивает ДА/НЕТ; НЕТ оставляет работать
            panel._exit_app()
            self._pump(0.2)
            ask = getattr(panel, "_exit_ask", None)
            self.assertIsNotNone(ask, "окно вопроса не появилось")
            self.assertFalse(getattr(app, "_quitting", False))
            panel._exit_no()
            self._pump(0.2)
            self.assertIsNone(getattr(panel, "_exit_ask", None))
            self.assertFalse(getattr(app, "_quitting", False))
            # ДА завершает программу
            panel._exit_app()
            self._pump(0.2)
            panel._exit_yes()
            self._pump(0.3, condition=lambda: getattr(app, "_quitting", False),
                       timeout=1)
            self.assertTrue(app._quitting)

    class TestRsvpUi(_UiBase):
        """Иду / Не иду / Может быть — в уведомлении и в карточке."""

        def _due_event(self, uid="rsvp-1", minutes=2):
            # встреча на пороге: напоминание «за 5 минут» уже наступило
            start = time.time() + minutes * 60
            event = _event(uid, "Планинг с заказчиком", start, start + 1800)
            self.app.calendar_events = [event]
            return event

        def test_toast_offers_rsvp_buttons(self):
            import widgets
            event = self._due_event()
            self.app.notifier.check()
            toast = self.app.notifier.toast
            self.assertIsNotNone(toast)
            # кнопки — тонкие метки (как «Напомнить:»), их подписи
            # собираются отдельно от ярлыков
            chips_text = " ".join(
                str(chip.text)
                for chip in self._buttons(toast, widgets.TextChip))
            texts_all = " ".join(self._labels(toast)) + " " + chips_text
            for word in ("Иду", "Не иду", "Может быть", "Пойдёте?"):
                self.assertIn(word, texts_all)
            # ответ «Иду» записывается, карточка закрывается
            going = [chip for chip in self._buttons(toast, widgets.TextChip)
                     if str(chip.text) == self.texts.RSVP_GOING]
            self.assertEqual(len(going), 1)
            going[0].command("going")
            self._pump(0.4, condition=lambda: self.app.notifier.toast is None,
                       timeout=2)
            # ответ записан, окно закрылось — реакция получена
            self.assertEqual(ical.event_rsvp(event), "going")
            self.assertIsNone(self.app.notifier.toast)
            # напоминание «скоро» погашено: ответ = реакция
            self.assertTrue(event["notified"])
            # выбор доехал до диска
            with open(os.path.join(self.data_dir, "calendar.json"),
                      encoding="utf-8") as handle:
                stored = json.load(handle)
            self.assertEqual(stored["events"][0].get("rsvp"), "going")

        def test_panel_card_shows_status_and_reset(self):
            import widgets
            event = self._due_event(uid="rsvp-2")
            self.app.set_event_rsvp(event, "declined")
            panel = self.app.panel
            panel.show()
            panel._switch_tab("calendar")
            self._pump(0.2)
            self.assertIn(self.texts.RSVP_STATUS_DECLINED,
                          " ".join(self._labels(panel.inner)))
            # «сменить» возвращает кнопки
            links = [item for item in self._descendants(panel.inner)
                     if isinstance(item, widgets.LinkLabel)
                     and str(item.cget("text")) == self.texts.RSVP_RESET_LABEL]
            self.assertEqual(len(links), 1)
            links[0].command()
            self._pump(0.2)
            self.assertIsNone(ical.event_rsvp(event))
            self.assertIn("Пойдёте?", " ".join(self._labels(panel.inner)))

    class TestNewEventUi(_UiBase):
        """Новое событие — карточка с синей мигающей рамкой."""

        def test_new_event_gets_blue_blinking_card(self):
            import theme
            app = self.app
            app.settings["event_lead_min"] = 5
            now = time.time()
            first = [_event("base", "Стендап", now + 3600, now + 5400)]
            app.update_calendar_events(first, "vk")
            self.assertFalse(any(isinstance(e.get("new_flag"), dict)
                                 for e in app.calendar_events))
            # вторая синхронизация приносит новую встречу — не первую
            second = [dict(first[0]),
                      _event("fresh", "Внеплановое демо", now + 7200,
                             now + 9000)]
            app.update_calendar_events(second, "vk")
            flagged = {e["uid"] for e in app.calendar_events
                       if isinstance(e.get("new_flag"), dict)}
            self.assertEqual(flagged, {"fresh"})
            app.notifier.check()
            toast = app.notifier.toast
            self.assertIsNotNone(toast)
            key = "new:uid:fresh"
            self.assertIn(key, toast.cards)
            self.assertEqual(toast._event_cards[key]["kind"], "new")
            self.assertEqual(toast._card_border_color(key, 0),
                             theme.COLORS["blink_blue"])
            self.assertEqual(toast._card_border_color(key, 1),
                             theme.COLORS["card_border"])
            self.assertEqual(toast._title_text,
                             self.texts.NOTIFY_TITLE_NEW_ONE)
            # «скоро встреча» по ней не дублирует карточку
            self.assertNotIn("cal:uid:fresh", toast.cards)
            # 15 минут без реакции — карточка уходит сама
            toast._event_cards[key]["deadline"] = time.time() - 1
            toast._watch_events_step()
            self.assertNotIn(key, toast.cards)
            live = next(e for e in app.calendar_events if e["uid"] == "fresh")
            self.assertIsNone(live.get("new_flag"))

        def test_expired_new_flag_silently_dropped(self):
            app = self.app
            now = time.time()
            first = [_event("base2", "Синхронизация", now + 3600, None)]
            app.update_calendar_events(first, "vk")
            second = [dict(first[0]),
                      _event("old-news", "Прежняя новость", now + 7200, None)]
            app.update_calendar_events(second, "vk")
            live = next(e for e in app.calendar_events
                        if e["uid"] == "old-news")
            live["new_flag"]["at"] = time.time() - 16 * 60
            records = app.pending_new_events()
            self.assertEqual(records, [])
            self.assertIsNone(live.get("new_flag"))

    class TestSeparateBordersUi(_UiBase):
        """Одновременно — синее, красное и светофор, каждый в своей рамке."""

        def test_each_card_blinks_own_border(self):
            import theme
            app = self.app
            now = time.time()
            # базовое расписание, чтобы «новая» не была первой синхронизацией
            base = [_event("sep-base", "Стендап", now + 3600, None)]
            app.update_calendar_events(base, "vk")
            started = _event("sep-start", "Идёт сейчас", now - 60,
                             now + 1800)
            started["start_notified"] = False
            app.calendar_events.append(started)
            fresh = [dict(base[0]), started,
                     _event("sep-new", "Новая", now + 7200, None)]
            app.update_calendar_events(fresh, "vk")
            # и живое изменение: перенос отслеживаемой встречи
            moved_old = _event("sep-moved", "Перенесённая", now + 5400, None)
            app.calendar_events.append(moved_old)
            moved_new = dict(moved_old)
            moved_new["start"] = now + 9000
            fresh = [dict(base[0]), started, dict(moved_new),
                     _event("sep-new", "Новая", now + 7200, None)]
            app.update_calendar_events(fresh, "vk")
            app.notifier.check()
            toast = app.notifier.toast
            self.assertIsNotNone(toast)
            kinds = {info["kind"] for info in toast._event_cards.values()}
            self.assertIn("new", kinds)
            self.assertIn("started", kinds)
            self.assertIn("changed", kinds)
            # цвета — по виду события, у каждого своя рамка
            for key, info in toast._event_cards.items():
                if info["kind"] == "new":
                    self.assertEqual(toast._card_border_color(key, 0),
                                     theme.COLORS["blink_blue"])
                elif info["kind"] == "changed":
                    self.assertEqual(toast._card_border_color(key, 0),
                                     theme.COLORS["blink_green"])
                elif info["kind"] in ("started", "soon") \
                        and time.time() >= info["start"]:
                    self.assertEqual(toast._card_border_color(key, 0),
                                     theme.COLORS["alarm_red"])
            # общая рамка окна спокойна: толщина не менялась
            self.assertEqual(int(toast.border.cget("padx")), 1)

    class TestEyeInRoomLineUi(_UiBase):
        """«Глаза» — всегда на уровне строки «Комната:»."""

        def test_eye_present_even_without_room(self):
            import widgets
            start = time.time() + 2 * 60
            event = _event("eye-1", "Созвон без комнаты", start, start + 900)
            self.app.calendar_events = [event]
            self.app.notifier.check()
            toast = self.app.notifier.toast
            self.assertIsNotNone(toast)
            labels = self._labels(toast)
            self.assertIn("Комната:", labels)
            self.assertIn(self.texts.CAL_ROOM_NONE, labels)
            eyes = self._buttons(toast, widgets.EyeButton)
            self.assertEqual(len(eyes), 1)

        def test_eye_present_with_plain_text_instead_of_link(self):
            import widgets
            start = time.time() + 2 * 60
            event = _event("eye-2", "Созвон с местом-текстом", start,
                           start + 900, location="переговорная 7-1")
            self.app.calendar_events = [event]
            self.app.notifier.check()
            toast = self.app.notifier.toast
            self.assertIsNotNone(toast)
            labels = self._labels(toast)
            self.assertIn("Комната:", labels)
            self.assertIn("Место: переговорная 7-1", labels)
            self.assertEqual(len(self._buttons(toast, widgets.EyeButton)), 1)

    class TestPeriodRowUi(_UiBase):
        """Строка «Период:» и «В течении:» у поля ввода и в переносе."""

        def test_input_block_has_period_and_within(self):
            import widgets
            panel = self.app.panel
            panel.show()
            panel.toggle_input(True)
            self._pump(0.2)
            labels = " ".join(self._labels(panel.input_frame))
            self.assertIn(self.texts.PERIOD_LABEL, labels)
            self.assertIn(self.texts.WITHIN_LABEL, labels)
            self.assertIn(self.texts.WITHIN_DAYS_SUFFIX, labels)
            calendars = [item for item in self._descendants(panel.input_frame)
                         if isinstance(item, widgets.FlatButton)
                         and item.icon == "calendar"]
            self.assertEqual(len(calendars), 1)

        def test_within_days_creates_task_with_exact_deadline(self):
            panel = self.app.panel
            panel.show()
            panel.toggle_input(True)
            # строки ввода живут в «Доп. параметрах» — раунд 33 свернул
            # их за одной кнопкой; тесту нужна строка «В течении»
            panel._toggle_extras()
            self._pump(0.2)
            panel.entry.set_value("Позвать подрядчика")
            entries = [item for item in self._descendants(panel.input_frame)
                       if isinstance(item, tk.Entry)]
            days_entry = None
            for entry in entries:
                if str(entry.cget("width")) in ("2",):
                    days_entry = entry
            self.assertIsNotNone(days_entry)
            before = time.time()
            days_entry.set_value("3")
            days_entry.focus_set()
            days_entry.event_generate("<Return>", when="now")
            self._pump(0.2)
            # Enter в поле дней выбирает срок «В течении: 3 дн.»;
            # задача создаётся основным Enter. Срок — это ежедневные
            # напоминания: первое — завтра, конец — третий день
            self.assertEqual(self.app.input_within, 3)
            panel.entry.focus_set()
            panel.entry.event_generate("<Return>", when="now")
            self._pump(0.2)
            tasks = self.app.store.active()
            self.assertEqual(len(tasks), 1)
            task = tasks[0]
            remind_at = task.remind_at
            # первое упоминание — завтра, час в час от создания
            self.assertGreaterEqual(remind_at, before + 86400 - 5)
            self.assertLessEqual(remind_at, time.time() + 86400 + 5)
            # конец срока — третий день включительно; вид — «В течении»
            self.assertIsNotNone(task.period_end)
            self.assertGreater(task.period_end, remind_at)
            self.assertEqual(task.span_kind, "within")
            # срок выбран на одну задачу: после создания сброшен
            self.assertIsNone(self.app.input_within)

        def test_picker_applies_chosen_moment(self):
            import calendar_picker
            picked = []
            picker = calendar_picker.DatePicker(
                self.app, self.app.panel,
                lambda ts, end: picked.append((ts, end)))
            self._pump(0.2)
            wall = calendar_picker.wall_now()
            # ПЕРИОД — ДВЕ ДАТЫ: щёлкаем «конец» раньше «начала» —
            # порядок не важен, период всегда от меньшей даты к большей
            end_date = wall.date() + datetime.timedelta(days=2)
            start_date = wall.date() + datetime.timedelta(days=1)
            picker._pick_day(end_date)
            self._pump(0.05)
            self.assertIsNone(picker._range)
            self.assertEqual(picker._anchor, end_date)  # первая дата помнится
            picker._pick_day(start_date)
            self._pump(0.05)
            self.assertEqual(picker._range, (start_date, end_date))
            # время — через час от сейчас: момент заведомо будущий,
            # каким бы ни было время запуска теста
            hour = (wall.hour + 1) % 24
            picker._hour = hour
            picker._minute = 30
            picker._sync_time_fields()
            picker._apply()
            self._pump(0.1)
            self.assertEqual(len(picked), 1)
            remind_at, period_end = picked[0]
            self.assertGreater(remind_at, time.time())
            self.assertEqual(util.zone_stamp("%H:%M", remind_at),
                             "{0:02d}:30".format(hour))
            # конец периода — последний день включительно, до 23:59:59
            expected_end = "{0:02d}.{1:02d}.{2} 23:59".format(
                end_date.day, end_date.month, end_date.year)
            self.assertEqual(
                util.zone_stamp("%d.%m.%Y %H:%M", period_end), expected_end)

        def test_picker_needs_two_dates(self):
            import calendar_picker
            picked = []
            picker = calendar_picker.DatePicker(
                self.app, self.app.panel,
                lambda ts, end: picked.append((ts, end)))
            self._pump(0.2)
            wall = calendar_picker.wall_now()
            # «Выбрать» без единой даты — окно не закрывается, красная
            # подсказка просит ДВЕ даты
            picker._apply()
            self._pump(0.05)
            self.assertEqual(len(picked), 0)
            self.assertTrue(picker.winfo_exists())
            self.assertTrue(picker._warn)
            # одна дата — тоже мало: период — это «С … ПО …»
            picker._pick_day(wall.date() + datetime.timedelta(days=1))
            picker._apply()
            self._pump(0.05)
            self.assertEqual(len(picked), 0)
            self.assertTrue(picker.winfo_exists())
            # повторный щелчок по уже отмеченной дате выбор НЕ снимает
            # (раунд 29: случайный щелчок по выбранной дате ничего
            # не должен терять) — отметка остаётся на месте
            picker._pick_day(wall.date() + datetime.timedelta(days=1))
            self._pump(0.05)
            self.assertIsNotNone(picker._anchor)
            picker.close()

        def test_postpone_block_has_no_period_row(self):
            # раунд 32: «В течении» и «Период» задаются только
            # при создании задачи — в переносе этих строк больше нет
            panel = self.app.panel
            start = time.time() + 30 * 60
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


if __name__ == "__main__":
    unittest.main()
