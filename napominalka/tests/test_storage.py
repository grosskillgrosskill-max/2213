# -*- coding: utf-8 -*-
"""Тесты хранения данных в JSON."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

import model
import storage


class TestStorage(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="napominalka_test_")
        self.storage = storage.Storage(self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_tasks_roundtrip(self):
        store = model.TaskStore()
        first = store.add("первая", "high", remind_at=time.time() + 60)
        second = store.add("вторая")
        store.complete(first.id, done=True, comment="сделано")
        store.postpone(second.id, time.time() + 300, "low")
        self.storage.save_tasks(store)

        loaded = self.storage.load_tasks()
        self.assertEqual(len(loaded), 2)
        restored_first = loaded.get(first.id)
        self.assertEqual(restored_first.status, model.STATUS_DONE)
        self.assertEqual(restored_first.comment, "сделано")
        self.assertEqual(loaded.get(second.id).priority, "low")
        self.assertEqual(loaded.get(second.id).postpones, 1)

    def test_corrupt_tasks_file_backed_up(self):
        with open(self.storage.tasks_path, "w", encoding="utf-8") as handle:
            handle.write("{ это не JSON")
        loaded = self.storage.load_tasks()
        self.assertEqual(len(loaded), 0)
        self.assertTrue(os.path.exists(self.storage.tasks_path + ".bak"))

    def test_missing_files_give_empty(self):
        self.assertEqual(len(self.storage.load_tasks()), 0)
        self.assertEqual(self.storage.load_settings(), {})

    def test_settings_roundtrip(self):
        self.storage.save_settings({"panel_side": "left", "panel_width": 300})
        loaded = self.storage.load_settings()
        self.assertEqual(loaded["panel_side"], "left")
        self.assertEqual(loaded["panel_width"], 300)

    def test_save_is_atomic(self):
        store = model.TaskStore()
        store.add("задача")
        self.storage.save_tasks(store)
        self.assertFalse(os.path.exists(self.storage.tasks_path + ".tmp"))
        with open(self.storage.tasks_path, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(len(data["tasks"]), 1)

    def test_tags_roundtrip(self):
        store = model.TaskStore()
        store.add("первая", tags="работа дом")
        self.storage.save_tasks(store)
        reloaded = self.storage.load_tasks()
        task = reloaded.active()[0]
        self.assertEqual(task.tags, ["работа", "дом"])

    def test_old_tasks_without_tags_load(self):
        store = model.TaskStore()
        task = store.add("старая")
        raw = task.to_dict()
        raw.pop("tags")
        data = {"version": 1, "tasks": [raw]}
        with open(self.storage.tasks_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        reloaded = self.storage.load_tasks()
        self.assertEqual(reloaded.active()[0].tags, [])



if __name__ == "__main__":
    unittest.main()
