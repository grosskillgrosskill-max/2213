# -*- coding: utf-8 -*-
"""Тесты раунда 21: глаза, часовой пояс и дисциплина уведомлений.

Пользовательские требования этого раунда:
  — окно уведомлений прижато к нижнему краю: подтверждение нижней
    карточки опускает окно вниз, к панели задач, а не оставляет
    его висеть у верхнего края (новая геометрия — в test_round17);
  — панель после смены перспективы («неделя» → «сегодня») и вкладки
    возвращается в центр экрана, а не остаётся прижатой к верху;
  — часовой пояс: в настройках выбирается город (все пояса России,
    по умолчанию Москва), и всё время показывается по выбранному
    поясу — границы «сегодня» и «завтра» считаются по нему же;
  — через 15 минут после начала встречи уведомление убирается само,
    даже если реакции пользователя не было;
  — «глаза» — отслеживание изменений встреч: после синхронизации
    перенос и удаление показываются карточкой «Встреча изменена»
    с новым временем (в другой день — с датой), рамка переливается
    зелёным-жёлтым-красным; режим — все встречи или вручную;
  — отдельное уведомление «встреча началась», с красной мигающей
    рамкой, даже если «скоро встреча» уже закрыли.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "app")
sys.path.insert(0, APP)

import ical
import notify
import settings as settings_mod
import theme
import util

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


def _event(uid, title, start, end=None, **extra):
    record = {"uid": uid, "title": title, "start": start,
              "end": end, "all_day": False, "location": "",
              "room": "", "source": "vk", "lead_min": None,
              "notified": False, "start_notified": False}
    record.update(extra)
    return record


class TestStartedEvents(unittest.TestCase):
    """Уведомление «встреча началась»: окно 15 минут от начала."""

    def setUp(self):
        self.now = time.time()

    def test_meeting_started_minutes_ago_is_due(self):
        start = self.now - 10 * 60
        event = _event("a", "Планинг", start, start + 1800)
        due, expired = ical.started_events([event], 5, self.now)
        self.assertEqual(due, [event])
        self.assertFalse(expired)
        self.assertFalse(event["start_notified"])

    def test_meeting_started_too_long_ago_expires_silently(self):
        start = self.now - 16 * 60
        event = _event("a", "Планинг", start, start + 1800)
        due, expired = ical.started_events([event], 5, self.now)
        self.assertEqual(due, [])
        self.assertTrue(expired)
        self.assertTrue(event["start_notified"])

    def test_future_meeting_is_not_started(self):
        event = _event("a", "Планинг", self.now + 30 * 60)
        due, expired = ical.started_events([event], 5, self.now)
        self.assertEqual(due, [])
        self.assertFalse(expired)

    def test_already_notified_is_skipped(self):
        start = self.now - 5 * 60
        event = _event("a", "Планинг", start, start + 1800,
                       start_notified=True)
        due, expired = ical.started_events([event], 5, self.now)
        self.assertEqual(due, [])
        self.assertFalse(expired)

    def test_all_day_silent_and_legacy_muted_now_announces(self):
        allday = _event("a", "Конференция", self.now - 60, all_day=True)
        muted = _event("b", "Планинг", self.now - 60, lead_min=0)
        due, expired = ical.started_events([allday, muted], 5, self.now)
        # «весь день» молчит — у него нет момента начала; а прежнее
        # «Не напоминать» больше не существует: время едино из параметров,
        # начавшаяся встреча объявляет о начале, как и все остальные
        self.assertEqual([e["uid"] for e in due], ["b"])
        self.assertFalse(expired)

    def test_ended_meeting_does_not_wake_the_user(self):
        start = self.now - 40 * 60
        event = _event("a", "Планинг", start, start + 30 * 60)
        due, expired = ical.started_events([event], 5, self.now)
        self.assertEqual(due, [])
        self.assertTrue(event["start_notified"])


class TestTrackedModes(unittest.TestCase):
    """«Глаза»: следят за всеми или только где нажали."""

    def test_mode_all_tracks_everything_by_default(self):
        self.assertTrue(ical.event_tracked({}, "all"))
        self.assertTrue(ical.event_tracked({"tracked": None}, "all"))
        self.assertFalse(ical.event_tracked({"tracked": False}, "all"))
        self.assertTrue(ical.event_tracked({"tracked": True}, "all"))

    def test_mode_manual_tracks_only_marked(self):
        self.assertFalse(ical.event_tracked({}, "manual"))
        self.assertFalse(ical.event_tracked({"tracked": None}, "manual"))
        self.assertFalse(ical.event_tracked({"tracked": False}, "manual"))
        self.assertTrue(ical.event_tracked({"tracked": True}, "manual"))


class TestDetectMeetingChanges(unittest.TestCase):
    """Сравнение отслеживаемых встреч между снимками расписания."""

    def setUp(self):
        self.now = time.time()

    def test_unchanged_meeting_produces_nothing(self):
        old = [_event("a", "Планинг", self.now + 3600)]
        new = [_event("a", "Планинг", self.now + 3600)]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(deleted, [])

    def test_moved_meeting_same_uid_is_reported(self):
        old = [_event("a", "Планинг", self.now + 3600)]
        new = [_event("a", "Планинг", self.now + 7200)]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(len(moved), 1)
        event, record = moved[0]
        self.assertEqual(record["kind"], "moved")
        self.assertEqual(record["old_start"], self.now + 3600)
        self.assertEqual(record["new_start"], self.now + 7200)
        self.assertEqual(deleted, [])

    def test_moved_meeting_new_uid_matched_by_title(self):
        # сервер пересоздал встречу: UID сменился, название осталось
        old = [_event("old-uid", "Планинг недели", self.now + 3600)]
        new = [_event("new-uid", "планинг  недели", self.now + 7300)]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0][1]["new_start"], self.now + 7300)
        self.assertEqual(deleted, [])

    def test_same_title_same_time_new_uid_is_not_a_move(self):
        old = [_event("old-uid", "Планинг", self.now + 3600)]
        new = [_event("new-uid", "Планинг", self.now + 3600)]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(deleted, [])

    def test_deleted_meeting_becomes_a_ghost(self):
        old = [_event("a", "Планинг", self.now + 3600,
                      room="https://dion.vc/event/room1")]
        moved, deleted = ical.detect_meeting_changes(old, [], "all",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(len(deleted), 1)
        record = deleted[0]
        self.assertEqual(record["kind"], "deleted")
        self.assertEqual(record["title"], "Планинг")
        self.assertEqual(record["room"], "https://dion.vc/event/room1")
        self.assertEqual(record["start"], self.now + 3600)

    def test_two_same_title_meetings_deletion_is_not_a_move(self):
        # две одноимённые встречи: одну удалили, вторая на месте —
        # удаление не должно прикинуться переносом на время второй
        first = _event("a", "Планинг", self.now + 3600)
        second = _event("b", "Планинг", self.now + 86400)
        old = [first, second]
        new = [_event("b", "Планинг", self.now + 86400)]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(len(deleted), 1)
        self.assertEqual(deleted[0]["start"], self.now + 3600)

    def test_untracked_meetings_are_ignored(self):
        old = [_event("a", "Планинг", self.now + 3600, tracked=False)]
        new = [_event("a", "Планинг", self.now + 7200)]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(deleted, [])

    def test_manual_mode_skips_unmarked_meetings(self):
        old = [_event("a", "Планинг", self.now + 3600)]
        new = [_event("a", "Планинг", self.now + 7200)]
        moved, deleted = ical.detect_meeting_changes(old, new, "manual",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(deleted, [])

    def test_finished_meetings_are_not_tracked(self):
        # завершившаяся встреча уходит из расписания без «изменения»
        start = self.now - 2 * 3600
        old = [_event("a", "Планинг", start, start + 1800)]
        moved, deleted = ical.detect_meeting_changes(old, [], "all",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(deleted, [])


class TestMergeKeepsUserState(unittest.TestCase):
    """«Глаза», уведомление о начале и запись об изменении переживают
    пересоздание записи кэша при переносе встречи сервером."""

    def setUp(self):
        self.now = time.time()
        self.today = ical.day_start(self.now)

    def test_state_survives_server_move(self):
        stored = [_event("a", "Планинг", self.today + 3600,
                         tracked=True, start_notified=True,
                         change={"kind": "moved", "old_start": 1,
                                 "new_start": 2, "at": self.now})]
        fresh = [{"uid": "a", "title": "Планинг",
                  "start": self.today + 7200, "end": None,
                  "all_day": False, "location": "", "room": ""}]
        merged = ical.merge_events(stored, fresh, "vk", self.now)
        self.assertEqual(len(merged), 1)
        record = merged[0]
        self.assertTrue(record["tracked"])
        # встречу перенесли на новое время: уведомление о начале
        # зазвенит заново к новому моменту
        self.assertFalse(record["start_notified"])
        self.assertFalse(record["notified"])
        # непогашенная запись об изменении не потерялась
        self.assertEqual(record["change"]["kind"], "moved")

    def test_identical_meeting_keeps_the_same_object(self):
        stored = [_event("a", "Планинг", self.today + 3600, tracked=False)]
        fresh = [{"uid": "a", "title": "Планинг",
                  "start": self.today + 3600, "end": None,
                  "all_day": False, "location": "", "room": ""}]
        merged = ical.merge_events(stored, fresh, "vk", self.now)
        self.assertIs(merged[0], stored[0])


class TestTimezoneShift(unittest.TestCase):
    """Выбранный пояс: границы дней — по стенным часам сотрудника."""

    def setUp(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)   # Москва — по умолчанию
        # фиксированный «сегодня»: 15:00 по Москве некоторого дня —
        # тест не зависит от времени суток запуска
        self.now = ical.day_start(1799999999) + 15 * 3600
        self.today = ical.day_start(self.now)

    def tearDown(self):
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_late_moscow_meeting_is_tomorrow_in_khabarovsk(self):
        # встреча в 23:30 по Москве; в Хабаровске (UTC+10) это 06:30
        # следующего дня — перспектива «сегодня» её уже не видит
        late = _event("a", "Вечерний созвон", self.today + 23.5 * 3600)
        self.assertEqual(
            ical.events_in_view([late], "today", self.now), [late])
        util.set_display_zone(10 * 60)
        self.assertEqual(
            ical.events_in_view([late], "today", self.now), [])
        self.assertEqual(
            ical.events_in_view([late], "tomorrow", self.now), [late])
        # время показывается хабаровское: 23:30 по Москве = 06:30
        self.assertEqual(util.time_range(late["start"]), "06:30")

    def test_khabarovsk_day_groups_by_local_wall_clock(self):
        # события каждого часа суток: «сегодня» по Хабаровску — ровно
        # те, чей момент попадает в хабаровский день (границы — по
        # выбранному поясу, а не по часам компьютера)
        events = [_event("e{0}".format(hour), "Встреча",
                         self.today + hour * 3600)
                  for hour in range(24)]
        util.set_display_zone(10 * 60)
        lo = ical.day_start(self.now)
        expected = {"e{0}".format(hour) for hour in range(24)
                    if lo <= self.today + hour * 3600 < lo + 86400}
        got = {e["uid"] for e
               in ical.events_in_view(events, "today", self.now)}
        self.assertEqual(got, expected)
        self.assertTrue(expected, "тест не создал ни одного события")


class TestChangeAlive(unittest.TestCase):
    """Запись «встреча изменена» живёт 15 минут."""

    def test_fresh_change_is_alive(self):
        self.assertTrue(ical.change_alive({"at": time.time() - 899}))

    def test_stale_change_is_dead(self):
        self.assertFalse(ical.change_alive({"at": time.time() - 901}))
        self.assertFalse(ical.change_alive(None))
        self.assertFalse(ical.change_alive({}))


class TestNewSettings(unittest.TestCase):
    """Пояс больше не настраивается: время всегда по часам компьютера.

    Прежние параметры tz_utc_offset и tz_offset_min из старых настроек
    игнорируются и исчезают из settings.json при первом сохранении —
    ручной выбор города заменён автоматическим поясом ПК.
    """

    def test_defaults_have_no_zone_setting(self):
        data = settings_mod.sanitize({})
        self.assertEqual(data["track_mode"], "all")
        self.assertNotIn("tz_utc_offset", data)
        self.assertNotIn("tz_offset_min", data)

    def test_old_zone_settings_are_ignored(self):
        for key in ("tz_utc_offset", "tz_offset_min"):
            data = settings_mod.sanitize({key: 99999})
            self.assertNotIn(key, data)
            data = settings_mod.sanitize({key: 10})
            self.assertNotIn(key, data)

    def test_track_mode_is_validated(self):
        self.assertEqual(settings_mod.sanitize({"track_mode": "manual"})
                         ["track_mode"], "manual")
        self.assertEqual(settings_mod.sanitize({"track_mode": "чушь"})
                         ["track_mode"], "all")


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestRound21Ui(unittest.TestCase):
    """Живой прогон: уведомления о начале и изменении, «глаза», центр."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r21_")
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

    def _pump(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            try:
                self.app.root.update()
            except tk.TclError:
                return
            time.sleep(0.02)

    @staticmethod
    def _labels(window):
        out = []
        for child in window.winfo_children():
            if isinstance(child, tk.Label):
                out.append(child.cget("text"))
            out.extend(TestRound21Ui._labels(child))
        return out

    def test_started_card_blinks_red_and_expires(self):
        app = self.app
        start = time.time() - 10 * 60          # началась 10 минут назад
        event = _event("r21-started", "Планинг", start, start + 1800)
        app.calendar_events = [event]
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        key = "cal:" + ical.event_key(event)
        self.assertIn(key, toast.cards)
        self.assertEqual(toast._event_cards[key]["kind"], "started")
        self.assertEqual(toast._title_text,
                         self.texts.NOTIFY_TITLE_STARTED_ONE)
        self.assertIn("начинается сейчас", "".join(self._labels(toast)))
        # рамка карточки — красная мигалка, общая рамка окна спокойна:
        # чётная секунда горит красным, нечётная — обычная
        self.assertEqual(toast._card_border_color(key, 0),
                         theme.COLORS["alarm_red"])
        self.assertEqual(toast._card_border_color(key, 1),
                         theme.COLORS["card_border"])
        toast._watch_events_step()
        border = str(toast.cards[key].cget("highlightbackground"))
        self.assertIn(border, (theme.COLORS["alarm_red"],
                               theme.COLORS["card_border"]))
        # срок вышел (15 минут от начала) — карточка уходит сама
        toast._event_cards[key]["deadline"] = time.time() - 1
        toast._watch_events_step()
        self.assertNotIn(key, toast.cards)
        self.assertTrue(event["notified"])
        self.assertTrue(event["start_notified"])
        self._pump(0.1)
        # повторно уведомление о начале не появляется
        self.assertEqual(app.started_calendar_events(), [])

    def test_started_notification_comes_after_soon_ack(self):
        app = self.app
        start = time.time() + 2 * 60           # встреча через 2 минуты
        event = _event("r21-soon", "Синхронизация", start, start + 1800)
        app.calendar_events = [event]
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        self.assertEqual(toast._title_text,
                         self.texts.NOTIFY_TITLE_EVENTS_ONE)
        # «Понятно» до начала: «скоро» погашено, «началась» ещё впереди
        toast._ack_event(event, "soon")
        self.assertTrue(event["notified"])
        self.assertFalse(event["start_notified"])
        # окно растворилось — след дорезал, раньше новое не вспыхнет
        self._pump(0.4)
        # время пришло — отдельное уведомление о начале
        event["start"] = time.time() - 30
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        key = "cal:" + ical.event_key(event)
        self.assertEqual(toast._event_cards[key]["kind"], "started")
        self.assertEqual(toast._card_border_color(key, 0),
                         theme.COLORS["alarm_red"])
        toast._watch_events_step()
        border = str(toast.cards[key].cget("highlightbackground"))
        self.assertIn(border, (theme.COLORS["alarm_red"],
                               theme.COLORS["card_border"]))

    def test_changed_cards_rgb_blink_and_ack(self):
        app = self.app
        now = time.time()
        kept = _event("keep", "Стендап", now + 3600)
        moved = _event("moved", "Планинг недели", now + 5400)
        gone = _event("gone", "Демо для заказчика", now + 7200)
        app.calendar_events = [kept, moved, gone]
        fresh = [
            {"uid": "keep", "title": "Стендап", "start": now + 3600,
             "end": None, "all_day": False, "location": "", "room": ""},
            {"uid": "moved", "title": "Планинг недели", "start": now + 9000,
             "end": None, "all_day": False, "location": "", "room": ""},
        ]
        self.assertTrue(app.update_calendar_events(fresh, "vk"))
        # перенесённой встрече досталась запись, удалённая — «призрак»
        moved_live = next(e for e in app.calendar_events
                          if e["uid"] == "moved")
        self.assertEqual(moved_live["change"]["kind"], "moved")
        self.assertEqual(len(app.calendar_changes), 1)
        self.assertEqual(app.calendar_changes[0]["title"],
                         "Демо для заказчика")
        records = app.pending_meeting_changes()
        self.assertEqual(len(records), 2)
        # карточки «встреча изменена»: заголовок и переливание рамки
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        self.assertEqual(toast._title_text,
                         self.texts.NOTIFY_TITLE_CHANGED_MANY.format(count=2))
        toast._watch_events_step()
        # у каждой изменённой — своя рамка, и обе переливаются:
        # зелёный, жёлтый, красный — по очереди, у каждой карточки
        traffic = [theme.COLORS[name] for name in
                   ("blink_green", "blink_yellow", "alarm_red")]
        changed_keys = [record_key for record_key, info
                        in toast._event_cards.items()
                        if info["kind"] == "changed"]
        self.assertEqual(len(changed_keys), 2)
        for record_key in changed_keys:
            for phase in range(3):
                self.assertEqual(
                    toast._card_border_color(record_key, phase),
                    traffic[phase])
            border = str(toast.cards[record_key].cget(
                "highlightbackground"))
            self.assertIn(border, traffic)
        body_text = "\n".join(self._labels(toast))
        self.assertIn("новое время:", body_text)
        self.assertIn("удалена из календаря", body_text)
        # реакция гасит записи: сначала перенос, потом удаление
        for record in records:
            toast._ack_change(record)
        self.assertIsNone(moved_live["change"])
        self.assertEqual(app.calendar_changes, [])
        self.assertEqual(app.pending_meeting_changes(), [])

    def test_eyes_button_toggles_tracking(self):
        app = self.app
        import widgets
        start = time.time() + 3600
        event = _event("r21-eyes", "Планинг", start, start + 1800)
        app.calendar_events = [event]
        app.panel.show()
        app.panel._switch_tab("calendar")
        self._pump(0.2)
        # в карточке есть кнопка-«глаза», по умолчанию включённая
        eyes = [w for w in self._descendants(app.panel.inner)
                if isinstance(w, widgets.EyeButton)]
        self.assertEqual(len(eyes), 1)
        self.assertTrue(eyes[0].tracked)
        self.assertEqual(eyes[0].icon, "eye")
        # щелчок снимает отслеживание — и выбор сохраняется в кэше
        eyes[0].command()
        self.assertEqual(event["tracked"], False)
        self.assertFalse(ical.event_tracked(event, app.track_mode()))
        self._pump(0.2)
        eyes = [w for w in self._descendants(app.panel.inner)
                if isinstance(w, widgets.EyeButton)]
        self.assertEqual(eyes[0].icon, "eye_off")
        # ещё щелчок — следят снова
        eyes[0].command()
        self.assertEqual(event["tracked"], True)

    @staticmethod
    def _descendants(widget):
        out = []
        for child in widget.winfo_children():
            out.append(child)
            out.extend(TestRound21Ui._descendants(child))
        return out

    def test_panel_returns_to_center_after_view_switch(self):
        app = self.app
        app.panel.show()
        self._pump(0.2)
        # панель «уехала» к верхнему краю, вырастая на «неделе»
        app.panel._anchor_y = 8
        app.panel._switch_cal_view("today")
        self._pump(0.2)
        height = app.panel.winfo_height()
        screen_h = app.panel.winfo_screenheight()
        expected = max(8, (screen_h - height) // 2 - 16)
        expected = min(expected, screen_h - 8 - height)
        expected = max(8, expected)
        self.assertEqual(app.panel._anchor_y, expected)
        self.assertEqual(app.panel.winfo_y(), expected)

    def test_timezone_moves_meeting_between_days(self):
        # часы компьютера поставлены по Хабаровску: приложение читает
        # пояс само (запуск, открытие панели, обновление календаря)
        app = self.app
        now = time.time()
        real_pc_zone = util.pc_zone_offset_min
        util.pc_zone_offset_min = lambda: 600       # Хабаровск, UTC+10
        util.set_display_zone(600)
        # встреча в 06:30 завтрашнего хабаровского дня — это 23:30
        # московского вечера: московская встреча «уезжает»
        # на следующий день. Момент построения не зависит от того,
        # который час на часах запуска: полночь хабаровских «сегодняшних»
        # суток плюс сутки с половиной — всегда завтра по Хабаровску
        # и всегда в будущем
        late = ical.day_start(now) + 24 * 3600 + 6.5 * 3600
        event = _event("r21-tz", "Вечерний созвон", late, late + 1800)
        app.calendar_events = [event]
        app.panel.show()
        app.panel.cal_view = "today"
        app.panel.refresh()
        self._pump(0.2)
        # по Хабаровску встреча уже завтра: «сегодня» пусто
        self.assertEqual(
            [e["uid"] for e in app.panel._cal_events()], [])
        app.panel._switch_cal_view("tomorrow")
        self._pump(0.2)
        self.assertEqual(
            [e["uid"] for e in app.panel._cal_events()], ["r21-tz"])
        # заголовок дня — «Завтра», время — 06:30 по-хабаровски
        labels = [text for text in self._labels(app.panel.inner)
                  if "06:30" in str(text)]
        self.assertTrue(labels, "местное время 06:30 не показано")
        util.pc_zone_offset_min = real_pc_zone
        util.set_display_zone(util.MSK_OFFSET_MIN)

    def test_storage_keeps_ghosts_and_flags(self):
        app = self.app
        import json
        start = time.time() + 3600
        event = _event("r21-store", "Планинг", start, start + 1800,
                       tracked=False, start_notified=True,
                       change={"kind": "moved", "old_start": 1,
                               "new_start": 2, "at": time.time()})
        app.calendar_events = [event]
        app.calendar_changes = [{"kind": "deleted", "title": "Демо",
                                 "start": start, "at": time.time(),
                                 "room": "", "location": "",
                                 "event_key": "uid:x", "tracked": True}]
        app.save_calendar()
        with open(app.storage.calendar_path, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(len(data["changes"]), 1)
        app.calendar_events = app.storage.load_calendar_events()
        app.calendar_changes = app.storage.load_calendar_changes()
        self.assertEqual(len(app.calendar_events), 1)
        loaded = app.calendar_events[0]
        self.assertEqual(loaded["tracked"], False)
        self.assertTrue(loaded["start_notified"])
        self.assertEqual(loaded["change"]["kind"], "moved")
        self.assertEqual(app.calendar_changes[0]["title"], "Демо")


if __name__ == "__main__":
    unittest.main()
