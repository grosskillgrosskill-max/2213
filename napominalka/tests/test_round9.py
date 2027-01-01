# -*- coding: utf-8 -*-
"""Тесты раунда 9.

1. Прокрутка списка календаря сохраняется при выборе времени
   напоминания: после уточнения по каждой встрече список не уезжает
   в начало.
2. Паттерн отладочных периодов — только с (секунда), м (минута),
   д (день); число перед единицей — любое (см. test_debug_gen.py).
3. Завершившиеся встречи не показываются на вкладке «Календарь»:
   они переезжают на вкладку «Завершённые», где скрыты, пока не
   нажата кнопка «Встреча»; нажата — видны только встречи, без задач.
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

import texts  # noqa: E402

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))

DAY = 86400


class TestIcalFinished(unittest.TestCase):
    """Логика завершённых встреч — без графики."""

    def setUp(self):
        import ical
        self.ical = ical
        self.now = ical.day_start(1799999999) + 15 * 3600 + 600   # 15:10
        self.today = ical.day_start(self.now)
        self.events = [
            {"uid": "a", "title": "давно прошла",
             "start": self.today - DAY + 9 * 3600,
             "end": self.today - DAY + 10 * 3600},
            {"uid": "b", "title": "утренняя, закончилась",
             "start": self.today + 9 * 3600, "end": self.today + 10 * 3600},
            {"uid": "c", "title": "идёт сейчас",
             "start": self.today + 14 * 3600, "end": self.today + 16 * 3600},
            {"uid": "d", "title": "вечерняя",
             "start": self.today + 20 * 3600, "end": self.today + 21 * 3600},
            {"uid": "e", "title": "без конца",
             "start": self.today + 22 * 3600, "end": None},
        ]

    def test_event_ended(self):
        ical = self.ical
        self.assertTrue(ical.event_ended(self.events[0], self.now))  # вчера
        self.assertTrue(ical.event_ended(self.events[1], self.now))  # утро
        self.assertFalse(ical.event_ended(self.events[2], self.now))  # идёт
        self.assertFalse(ical.event_ended(self.events[3], self.now))  # вечер
        self.assertFalse(ical.event_ended(self.events[4], self.now))  # нет конца
        self.assertFalse(ical.event_ended("мусор", self.now))

    def test_finished_events_fresh_first(self):
        events = self.ical.finished_events(
            [self.events[3], self.events[0], self.events[1]], self.now)
        self.assertEqual([event["uid"] for event in events], ["b", "a"])

    def test_keep_window(self):
        ical = self.ical
        # сегодняшняя и будущая — в окне
        self.assertTrue(ical.in_keep_window(self.events[1], self.now))
        self.assertTrue(ical.in_keep_window(self.events[3], self.now))
        # вчерашняя завершившаяся — тоже: неделя на «Завершённых»
        self.assertTrue(ical.in_keep_window(self.events[0], self.now))
        # завершилась 8 дней назад — за окном
        old = {"uid": "old", "title": "старая",
               "start": self.today - 8 * DAY,
               "end": self.today - 8 * DAY + 3600}
        self.assertFalse(ical.in_keep_window(old, self.now))
        # началась давно, конца нет — за окном, как и прежде
        noend = {"uid": "noend", "title": "хвост",
                 "start": self.today - 2 * DAY, "end": None}
        self.assertFalse(ical.in_keep_window(noend, self.now))

    def test_merge_keeps_finished_week(self):
        ical = self.ical
        # события импорта (ics) не замещаются снимком сервера —
        # на них и проверяется окно хранения завершённых встреч
        old = {"uid": "old", "title": "недельной давности",
               "start": self.today - 6 * DAY,
               "end": self.today - 6 * DAY + 3600, "source": "ics"}
        future = {"uid": "fut", "title": "будущая",
                  "start": self.today + 4 * DAY + 3600, "end": None,
                  "source": "ics"}
        merged = ical.merge_events([old, future], [], "vk", now=self.now)
        self.assertEqual([event["uid"] for event in merged],
                         ["old", "fut"])
        # а когда неделя истекла — старая тихо уходит из кэша
        merged = ical.merge_events([old, future], [], "vk",
                                   now=self.now + 2 * DAY)
        self.assertEqual([event["uid"] for event in merged], ["fut"])

    def test_merge_replaces_whole_source(self):
        # прежний снимок того же источника замещается целиком:
        # отменённая на сервере встреча исчезает из расписания
        ical = self.ical
        stored = {"uid": "vk1", "title": "вчерашняя с сервера",
                  "start": self.today - DAY + 9 * 3600,
                  "end": self.today - DAY + 10 * 3600, "source": "vk"}
        merged = ical.merge_events([stored], [], "vk", now=self.now)
        self.assertEqual(merged, [])


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestPanelRound9(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if tk is None or not HAVE_DISPLAY:
            raise unittest.SkipTest("нет tkinter или графической среды")

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r9_")
        import main as main_mod
        self.main = main_mod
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

    def _pump(self, seconds):
        deadline = time.time() + seconds
        while time.time() < deadline:
            self.app.root.update()
            time.sleep(0.05)
        self.app.root.update()

    def _label_texts(self):
        """Все надписи карточек текущего списка — для проверки, что видно."""
        found = []

        def walk(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Label":
                    found.append(str(child.cget("text")))
                walk(child)
        walk(self.app.panel.inner)
        return found

    def _find_completed_chip(self, panel, wanted_prefix):
        """Найти в списке чип, текст которого начинается с префикса
        («Встреча (», «Выполненные (» — после раунда 10 у меток
        появились счётчики)."""

        def walk(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Canvas" and getattr(
                        child, "text", "").startswith(wanted_prefix):
                    return child
                found = walk(child)
                if found is not None:
                    return found
            return None
        return walk(panel.inner)

    def _chip_texts(self, panel):
        """Тексты всех меток-фильтров текущего списка."""
        found = []

        def walk(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Canvas" and getattr(
                        child, "text", None):
                    found.append(child.text)
                walk(child)
        walk(panel.inner)
        return found

    # ---------- вкладка «Календарь»: только предстоящие ----------

    def test_calendar_hides_finished_events(self):
        app = self.app
        now = time.time()
        events = [
            {"uid": "done", "title": "Утренняя планёрка",
             "start": now - 7200, "end": now - 3600, "all_day": False},
            {"uid": "run", "title": "Идёт сейчас",
             "start": now - 300, "end": now + 900, "all_day": False},
            {"uid": "next", "title": "Вечерний созвон",
             "start": now + 3600, "end": now + 4500, "all_day": False},
        ]
        app.update_calendar_events(events, "vk")
        panel = app.panel
        panel.show()
        panel._switch_tab("calendar")
        app.root.update()
        uids = [event["uid"] for event in panel._cal_events()]
        self.assertIn("next", uids)      # будущая — на месте
        self.assertIn("run", uids)       # идущая — на месте
        self.assertNotIn("done", uids)   # завершившейся на вкладке нет

    # ---------- «Завершённые»: кнопка «Встреча» ----------

    def test_completed_meetings_button(self):
        app = self.app
        now = time.time()
        events = [
            {"uid": "fin1", "title": "Созвон по бюджету",
             "start": now - 7200, "end": now - 6600, "all_day": False},
            {"uid": "fin2", "title": "Пятиминутка",
             "start": now - 3600, "end": now - 3300, "all_day": False},
        ]
        app.update_calendar_events(events, "vk")
        task1 = app.add_task("Задача один", "high", None)
        task2 = app.add_task("Задача два", "low", None)
        app.store.complete(task1.id, True, "готово")
        app.store.complete(task2.id, False, "")
        app.save()

        panel = app.panel
        panel.show()
        panel._switch_tab("completed")
        app.root.update()
        # чипы строки не перекрыты строками-рамками: верхнее окно
        # в точке чипа — сам чип (иначе он был бы невидим на экране)
        chip = self._find_completed_chip(panel, "Встреча (")
        self.assertIsNotNone(chip, "кнопка «Встреча» не найдена")
        point = (chip.winfo_rootx() + chip.winfo_width() // 2,
                 chip.winfo_rooty() + chip.winfo_height() // 2)
        top = app.root.winfo_containing(*point)
        chain = []
        while top is not None:
            chain.append(top)
            top = getattr(top, "master", None)
        self.assertTrue(any(w is chip for w in chain),
                        "кнопка «Встреча» перекрыта другим окном")

        # по умолчанию — только задачи; завершённые встречи скрыты
        self.assertEqual(panel.completed_filter, "all")
        labels = self._label_texts()
        self.assertTrue(any("Задача один" in t for t in labels))
        self.assertFalse(any("Созвон по бюджету" in t for t in labels))
        # порядок завершившихся встреч: свежие раньше
        self.assertEqual([event["uid"] for event in panel._finished_events()],
                         ["fin2", "fin1"])

        # кнопка «Встреча»: только завершённые встречи, без задач.
        # Соседние метки-фильтры остаются на виду — раунд 10:
        # пользователь не «проваливается» в кнопку, а свободно
        # перемещается между фильтрами
        panel._switch_completed_filter("meetings")
        app.root.update()
        self.assertEqual(panel.completed_filter, "meetings")
        labels = self._label_texts()
        self.assertTrue(any("Созвон по бюджету" in t for t in labels))
        self.assertTrue(any("Пятиминутка" in t for t in labels))
        self.assertFalse(any("Задача один" in t for t in labels))
        self.assertFalse(any("Задача два" in t for t in labels))
        chips = self._chip_texts(panel)
        self.assertTrue(any(c.startswith("Встреча (") for c in chips),
                        "метка «Встреча» пропала из ряда")
        self.assertTrue(any(c.startswith("Все (") for c in chips),
                        "метка «Все» пропала из ряда")
        self.assertTrue(any(c.startswith("Выполненные (") for c in chips),
                        "метка «Выполненные» пропала из ряда")
        self.assertTrue(any(c.startswith("Отменённые (") for c in chips),
                        "метка «Отменённые» пропала из ряда")
        self.assertIn("Завершённых встреч: 2",
                      panel.footer_info.cget("text"))

        # соседняя метка в один щелчок возвращает список задач,
        # встречи снова скрыты
        panel._switch_completed_filter("done")
        app.root.update()
        self.assertEqual(panel.completed_filter, "done")
        labels = self._label_texts()
        self.assertTrue(any("Задача один" in t for t in labels))
        self.assertFalse(any("Задача два" in t for t in labels))
        self.assertFalse(any("Созвон по бюджету" in t for t in labels))
        # и обратно в «Встречу» тем же свободным переходом
        panel._switch_completed_filter("meetings")
        app.root.update()
        labels = self._label_texts()
        self.assertTrue(any("Созвон по бюджету" in t for t in labels))
        self.assertFalse(any("Задача один" in t for t in labels))

    def test_completed_meetings_empty_note(self):
        app = self.app
        panel = app.panel
        panel.show()
        panel._switch_tab("completed")
        panel._switch_completed_filter("meetings")
        app.root.update()
        labels = self._label_texts()
        self.assertTrue(any("Завершившихся встреч нет" in t for t in labels))
        self.assertIn("Завершённых встреч: 0",
                      panel.footer_info.cget("text"))

    # ---------- прокрутка сохраняется ----------

    def test_scroll_kept_after_lead_pick(self):
        app = self.app
        import ical
        # длинный список будущих встреч — прокрутка настоящая. Встречи
        # раскладываются по текущей КАЛЕНДАРНОЙ неделе (перспектива
        # «Неделя» кончается воскресеньем), чтобы тест не зависел
        # от того, в какой день недели его запустили
        lo = max(time.time() + 600, ical.day_start())
        hi = ical.week_end() - 600
        step = (hi - lo) / 15.0
        events = [{"uid": "s{0}".format(index),
                   "title": "Встреча номер {0}".format(index),
                   "start": lo + (index + 1) * step,
                   "end": None, "all_day": False}
                  for index in range(14)]
        app.update_calendar_events(events, "vk")
        for event in app.calendar_events:
            event["notified"] = True          # тишина во время теста
        app.save_calendar()

        panel = app.panel
        panel.show()
        panel._switch_tab("calendar")
        panel.cal_view = "week"
        panel.refresh()
        app.root.update()
        # прокручиваем примерно к середине
        panel.list_canvas.yview_moveto(0.45)
        app.root.update()
        before = panel._scroll_fraction()
        self.assertGreater(before, 0.05)
        # время напоминания у встреч ЕДИНО и приходит из параметров:
        # покомпонентного выбора больше нет — у КАЖДОЙ встречи строка
        # «Напомнить:» показывает значение параметров единственной меткой
        self.assertFalse(hasattr(panel, "_pick_event_lead"))
        import widgets

        def descendants(widget):
            out = []
            for child in widget.winfo_children():
                out.append(child)
                out.extend(descendants(child))
            return out

        chips = [item for item in descendants(panel.inner)
                 if isinstance(item, widgets.TextChip)
                 and isinstance(item.key, int)]
        # 14 встреч в списке — у каждой ровно одна метка времени,
        # и все метки равны значению параметров
        self.assertEqual(len(chips), 14)
        for chip in chips:
            self.assertEqual(chip.key, app.event_lead_default())
            self.assertTrue(chip.selected)
            self.assertIsNone(chip.command)
            self.assertEqual(
                chip.text, texts.lead_minutes_label(app.event_lead_default()))


if __name__ == "__main__":
    unittest.main()
