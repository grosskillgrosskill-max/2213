# -*- coding: utf-8 -*-
"""Тесты модели задач."""
import os
import sys
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

import model


class TestModel(unittest.TestCase):

    def _store(self):
        return model.TaskStore()

    def test_add_requires_text(self):
        store = self._store()
        with self.assertRaises(ValueError):
            store.add("   ")

    def test_add_fixes_priority(self):
        store = self._store()
        task = store.add("Задача", priority="ultra")
        self.assertEqual(task.priority, "medium")

    def test_add_creates_log(self):
        store = self._store()
        task = store.add("Задача", priority="high", remind_at=100.0)
        event = task.log[0]
        self.assertEqual(event["event"], "created")
        self.assertEqual(event["priority"], "high")
        self.assertEqual(event["remind_at"], 100.0)

    def test_active_sorted_by_priority_then_time(self):
        store = self._store()
        low = store.add("низкий", "low")
        high = store.add("высокий", "high")
        medium = store.add("средний", "medium")
        active = store.active()
        self.assertEqual([t.id for t in active],
                         [high.id, medium.id, low.id])

    def test_completed_split_and_order(self):
        store = self._store()
        first = store.add("первая")
        second = store.add("вторая")
        third = store.add("третья")
        store.complete(first.id, done=True)
        store.complete(second.id, done=False)
        store.complete(third.id, done=True)
        done = store.completed("done")
        cancelled = store.completed("cancelled")
        self.assertEqual({t.id for t in done}, {first.id, third.id})
        self.assertEqual([t.id for t in cancelled], [second.id])
        # свежие завершённые — раньше
        self.assertEqual(done[0].id, third.id)
        self.assertEqual(len(store.completed()), 3)

    def test_complete_strips_comment_and_logs_initial_priority(self):
        store = self._store()
        task = store.add("Задача", priority="low")
        store.postpone(task.id, time.time() + 500, priority="high")
        store.complete(task.id, done=True, comment="  готово  ")
        self.assertEqual(task.comment, "готово")
        self.assertEqual(task.status, model.STATUS_DONE)
        event = task.log[-1]
        self.assertEqual(event["event"], "completed")
        self.assertEqual(event["priority"], "low")
        self.assertEqual(event["kind"], model.STATUS_DONE)

    def test_postpone_semantics(self):
        store = self._store()
        task = store.add("Задача", priority="low", remind_at=100.0)
        store.mark_notified(task.id)
        self.assertTrue(task.notified)
        store.postpone(task.id, 900.0, priority="high")
        self.assertEqual(task.remind_at, 900.0)
        self.assertFalse(task.notified)
        self.assertEqual(task.priority, "high")
        self.assertEqual(task.initial_priority, "low")
        self.assertEqual(task.postpones, 1)
        event = task.log[-1]
        self.assertEqual(event["event"], "postponed")
        self.assertEqual(event["priority"], "high")

    def test_due_unnotified(self):
        store = self._store()
        early = store.add("ранняя", remind_at=time.time() - 10)
        late = store.add("поздняя", remind_at=time.time() + 1000)
        no_time = store.add("без времени")
        due = store.due_unnotified()
        self.assertEqual([t.id for t in due], [early.id])
        store.mark_notified(early.id)
        self.assertEqual(store.due_unnotified(), [])

    def test_from_dict_tolerates_bad_data(self):
        task = model.Task.from_dict({"id": "x1", "text": "Задача",
                                     "priority": "weird", "status": "weird",
                                     "log": "not-a-list"})
        self.assertEqual(task.priority, "medium")
        self.assertEqual(task.status, model.STATUS_ACTIVE)
        self.assertEqual(task.log, [])

    def test_roundtrip_dict(self):
        store = self._store()
        task = store.add("Задача", "high", remind_at=123.0)
        store.complete(task.id, done=False, comment="нет")
        restored = model.Task.from_dict(task.to_dict())
        self.assertEqual(restored.id, task.id)
        self.assertEqual(restored.status, model.STATUS_CANCELLED)
        self.assertEqual(restored.comment, "нет")
        self.assertEqual(restored.log, task.log)


class TestTagsAndRestore(unittest.TestCase):

    def _store(self):
        return model.TaskStore()

    def test_tags_normalized(self):
        store = self._store()
        task = store.add("Задача", tags="#Работа, учёба работа #дом")
        self.assertEqual(task.tags, ["работа", "учёба", "дом"])

    def test_tags_from_string_and_list(self):
        task = model.Task.create("Текст", tags=["#a", "b", "#a"])
        self.assertEqual(task.tags, ["a", "b"])
        task2 = model.Task.create("Текст", tags="x y")
        self.assertEqual(task2.tags, ["x", "y"])

    def test_tag_counts_and_remove(self):
        store = self._store()
        first = store.add("первая", tags="работа")
        second = store.add("вторая", tags="Работа Дом")
        store.complete(second.id, done=True)
        counts = store.tag_counts()
        self.assertEqual(counts["работа"], [1, 1])
        self.assertEqual(counts["дом"], [0, 1])
        self.assertIn("работа", store.all_tags())
        touched = store.remove_tag("РАБОТА")
        self.assertEqual(touched, 2)
        self.assertEqual(first.tags, [])
        self.assertEqual(second.tags, ["дом"])
        self.assertNotIn("работа", store.tag_counts())

    def test_restore_returns_to_active(self):
        store = self._store()
        task = store.add("Задача", remind_at=time.time() - 100)
        store.complete(task.id, done=True, comment="готово")
        store.restore(task.id)
        self.assertEqual(task.status, model.STATUS_ACTIVE)
        self.assertIsNone(task.completed_at)
        self.assertEqual(task.comment, "")
        # просроченное не всплывает сразу после возврата
        self.assertTrue(task.notified)
        self.assertEqual(task.log[-1]["event"], "restored")

    def test_restore_future_reminder_waits(self):
        store = self._store()
        task = store.add("Задача", remind_at=time.time() + 500)
        store.complete(task.id, done=True)
        store.restore(task.id)
        self.assertFalse(task.notified)

    def test_matches_search(self):
        store = self._store()
        task = store.add("Купить корм коту", tags="домашние животные")
        self.assertTrue(store.matches(task, "корм"))
        self.assertTrue(store.matches(task, "#ДОМАШНИЕ"))
        self.assertTrue(store.matches(task, "куп"))
        self.assertFalse(store.matches(task, "молоток"))

    def test_old_data_without_tags_loads(self):
        task = model.Task.from_dict({"id": "z9", "text": "старая"})
        self.assertEqual(task.tags, [])



if __name__ == "__main__":
    unittest.main()
