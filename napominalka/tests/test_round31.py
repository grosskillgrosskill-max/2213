# -*- coding: utf-8 -*-
"""Тесты раунда 31: ответ «Не иду» — без уведомления «встреча удалена».

Пользовательское требование раунда:
  — при включённой «Реакции на событие календаря» пользователь
    ответил «Не иду», сервер убрал встречу из его календаря,
    организатор получил ответ — но пользователю тут же выскочило
    уведомление «встреча удалена». Этого не нужно: встречу удалил
    по сути сам пользователь, он в курсе. Теперь исчезновение
    отклонённой встречи проходит тихо — без «призрака», карточки
    и записи в календаре изменений. Удаление организатором чужих
    встреч по-прежнему сообщается.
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

import ical  # noqa: E402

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


def _fresh(uid, title, start):
    """Встреча «с сервера»: только данные события, без состояний."""
    return {"uid": uid, "title": title, "start": start,
            "end": None, "all_day": False, "location": "", "room": ""}


class TestDeclinedDeletionIsQuiet(unittest.TestCase):
    """«Не иду»: исчезновение встречи из расписания — не событие."""

    def setUp(self):
        self.now = time.time()

    def test_declined_disappearance_is_not_a_ghost(self):
        old = [_event("a", "Демо для заказчика", self.now + 3600,
                      rsvp="declined")]
        moved, deleted = ical.detect_meeting_changes(old, [], "all",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(deleted, [])

    def test_legacy_no_want_answer_is_also_declined(self):
        # прежний ответ «не хочу» при чтении понимается как «не иду» —
        # тихим должно быть и наследие старых версий
        old = [_event("a", "Демо для заказчика", self.now + 3600,
                      rsvp="no_want")]
        moved, deleted = ical.detect_meeting_changes(old, [], "all",
                                                     self.now)
        self.assertEqual(deleted, [])

    def test_declined_ghost_is_quiet_in_manual_mode_too(self):
        # режим «следить только за отмеченными» от отклонённой встречи
        # тоже не приносит карточку «удалена»
        old = [_event("a", "Демо", self.now + 3600,
                      rsvp="declined", tracked=True)]
        moved, deleted = ical.detect_meeting_changes(old, [], "manual",
                                                     self.now)
        self.assertEqual(deleted, [])

    def test_going_disappearance_is_still_a_ghost(self):
        # «Иду» — встречу удалил не пользователь: сообщаем как раньше
        old = [_event("a", "Планинг", self.now + 3600, rsvp="going")]
        moved, deleted = ical.detect_meeting_changes(old, [], "all",
                                                     self.now)
        self.assertEqual(len(deleted), 1)
        self.assertEqual(deleted[0]["kind"], "deleted")
        self.assertEqual(deleted[0]["title"], "Планинг")

    def test_tentative_disappearance_is_still_a_ghost(self):
        old = [_event("a", "Планинг", self.now + 3600, rsvp="tentative")]
        moved, deleted = ical.detect_meeting_changes(old, [], "all",
                                                     self.now)
        self.assertEqual(len(deleted), 1)

    def test_foreign_deletion_is_still_a_ghost(self):
        # без ответа об участии удаление — по-прежнему новость
        old = [_event("a", "Демо для заказчика", self.now + 7200,
                      room="https://dion.vc/event/room1")]
        moved, deleted = ical.detect_meeting_changes(old, [], "all",
                                                     self.now)
        self.assertEqual(moved, [])
        self.assertEqual(len(deleted), 1)
        record = deleted[0]
        self.assertEqual(record["kind"], "deleted")
        self.assertEqual(record["title"], "Демо для заказчика")
        self.assertEqual(record["room"], "https://dion.vc/event/room1")
        self.assertEqual(record["start"], self.now + 7200)

    def test_mixed_cache_only_declined_is_quiet(self):
        # в кэше две встречи: отклонённая молчит, чужая — сообщается
        declined = _event("d", "Демо", self.now + 3600, rsvp="declined")
        foreign = _event("f", "Планинг", self.now + 5400)
        moved, deleted = ical.detect_meeting_changes(
            [declined, foreign], [], "all", self.now)
        self.assertEqual(len(deleted), 1)
        self.assertEqual(deleted[0]["title"], "Планинг")

    def test_declined_still_reported_when_moved(self):
        # сервер, который не прячет отклонённые встречи: перенос
        # организатором — по-прежнему изменение, «Не иду» гасит только
        # карточку «удалена», а не все новости о встрече
        old = [_event("a", "Планинг", self.now + 3600, rsvp="declined")]
        new = [_event("a", "Планинг", self.now + 9000)]
        moved, deleted = ical.detect_meeting_changes(old, new, "all",
                                                     self.now)
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0][1]["kind"], "moved")
        self.assertEqual(deleted, [])


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestRound31Ui(unittest.TestCase):
    """Живой прогон: ответ «Не иду» и синхронизация — «призрака» нет."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r31_")
        import main as main_mod
        import texts
        self.texts = texts
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        self.app.settings["hide_delay_sec"] = 9999
        self.app.settings["rsvp_enabled"] = True
        self.app.settings["show_overdue"] = True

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
            out.extend(TestRound31Ui._labels(child))
        return out

    def test_declined_meeting_disappears_quietly(self):
        app = self.app
        now = time.time()
        keep = _event("keep", "Стендап", now + 3600)
        meeting = _event("demo", "Демо для заказчика", now + 5400)
        app.calendar_events = [keep, meeting]
        app.remember_event_resources({})
        # пользователь нажал «Не иду» — ответ уйдёт организатору,
        # а встреча исчезнет из ЕГО календаря
        app.set_event_rsvp(meeting, "declined")
        self.assertEqual(ical.event_rsvp(meeting), "declined")
        self._pump(0.05)
        # сервер убрал отклонённую встречу из ленты участника
        fresh = [_fresh("keep", "Стендап", now + 3600)]
        self.assertTrue(app.update_calendar_events(fresh, "vk"))
        # «призрака» нет, карточке «встреча удалена» взяться неоткуда
        self.assertEqual(app.calendar_changes, [])
        self.assertEqual(app.pending_meeting_changes(), [])
        app.notifier.check()
        self._pump(0.05)
        toast = app.notifier.toast
        if toast is not None and toast.winfo_exists():
            body = "\n".join(self._labels(toast))
            self.assertNotIn("удалена из календаря", body)
        # сама встреча ушла из расписания — без сожалений и новостей
        uids = [event.get("uid") for event in app.calendar_events]
        self.assertNotIn("demo", uids)
        self.assertIn("keep", uids)

    def test_foreign_deletion_is_still_announced(self):
        # контроль: встречу удалил организатор — уведомление на месте
        app = self.app
        now = time.time()
        gone = _event("gone", "Демо для заказчика", now + 7200,
                      room="https://dion.vc/event/room1")
        app.calendar_events = [gone]
        self.assertTrue(app.update_calendar_events([], "vk"))
        self.assertEqual(len(app.calendar_changes), 1)
        records = app.pending_meeting_changes()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["kind"], "deleted")
        app.notifier.check()
        self._pump(0.05)
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        body = "\n".join(self._labels(toast))
        self.assertIn("Демо для заказчика", body)
        self.assertIn("удалена из календаря", body)

    def test_declined_answer_then_sync_card_list_consistent(self):
        # полный цикл: «Не иду» из панели календаря, синхронизация,
        # повторная синхронизация — карточек «удалена» не появляется
        app = self.app
        now = time.time()
        meeting = _event("demo", "Планинг недели", now + 5400)
        app.calendar_events = [meeting]
        app.remember_event_resources({})
        app.set_event_rsvp(meeting, "declined")
        app.update_calendar_events([], "vk")
        app.update_calendar_events([], "vk")   # повторный опрос
        self.assertEqual(app.calendar_changes, [])
        self.assertEqual(app.pending_meeting_changes(), [])
        self.assertEqual(app.calendar_events, [])


if __name__ == "__main__":
    unittest.main()
