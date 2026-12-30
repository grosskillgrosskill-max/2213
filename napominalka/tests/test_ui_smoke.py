# -*- coding: utf-8 -*-
"""Смоук-тест интерфейса под Xvfb: полный путь пользователя."""
import os
import shutil
import sys
import tempfile
import time
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))


class TestUiSmoke(unittest.TestCase):
    """Прогон ключевых сценариев без участия человека."""

    @classmethod
    def setUpClass(cls):
        if tk is None or not HAVE_DISPLAY:
            raise unittest.SkipTest("нет tkinter или графической среды")

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_ui_")
        import main as main_mod
        import texts
        import widgets
        self.main = main_mod
        self.texts = texts
        self.widgets = widgets
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        # под Xvfb курсор всегда «вне» панели — выключаем автоскрытие
        self.app.settings["hide_delay_sec"] = 9999

    def tearDown(self):
        try:
            self.app.root.destroy()
        except Exception:
            pass
        shutil.rmtree(self.data_dir, ignore_errors=True)

    def test_full_user_path(self):
        app = self.app
        # 1. молниеносная регистрация двух задач
        first = app.add_task("Купить хлеб", "high", "30m")
        second = app.add_task("Позвонить мастеру", "low", None)
        self.assertEqual(len(app.store.active()), 2)

        # 2. панель отрисовывается на обеих вкладках
        app.panel.show()
        self.assertTrue(app.panel.visible)
        app.panel.refresh()
        app.panel._switch_tab("completed")
        app.panel.refresh()
        app.panel._switch_tab("active")
        self.assertEqual(len(app.panel.inner.winfo_children()), 2)

        # 3. двухкликовое завершение с комментарием
        app.panel._confirm(second, "done")
        self.assertEqual(app.panel.confirming.get(second.id), "done")
        app.panel.drafts[second.id] = "всё куплено"
        app.panel._confirm(second, "done")
        done = app.store.get(second.id)
        self.assertEqual(done.status, "done")
        self.assertEqual(done.comment, "всё куплено")
        self.assertFalse(app.panel.confirming)

        # 4. откладывание меняет приоритет и заводит новое время
        app.panel._set_pending(first, "medium")
        app.panel._postpone_now(first, "2h")
        moved = app.store.get(first.id)
        self.assertEqual(moved.priority, "medium")
        self.assertFalse(moved.notified)
        self.assertEqual(moved.postpones, 1)

        # 5. накопившееся напоминание всплывает
        moved.remind_at = time.time() - 5
        moved.notified = False
        app.notifier.check()
        self.assertIsNotNone(app.notifier.toast)
        self.assertIn(first.id, app.notifier.toast.cards)

        # 6. действие из окна напоминания убирает карточку
        app.notifier.toast._complete(moved, False)
        cancelled = app.store.get(first.id)
        self.assertEqual(cancelled.status, "cancelled")
        self.assertIsNone(app.notifier.toast)

        # 7. данные сохранены и читаются заново
        app.save()
        reloaded = self.main.storage_mod.Storage(self.data_dir).load_tasks()
        self.assertEqual(len(reloaded), 2)

    def test_settings_window(self):
        app = self.app
        app.open_settings()
        window = app.settings_window
        self.assertIsNotNone(window)
        self.assertEqual(window.var_side.get(), "right")
        window.var_side.set("left")
        window.var_width.set(320)
        window.var_sound.set("Без звука")
        window.var_vk_enabled.set(True)
        window.ent_vk_url.insert(0, "https://vk-mail.vtb.ru/cal/ivanov.ics")
        window.ent_vk_login.insert(0, "ivanov")
        window.ent_vk_password.insert(0, "внешний-пароль")
        window.var_vk_poll.set(7)
        window._save()
        self.assertEqual(app.settings["panel_side"], "left")
        self.assertEqual(app.settings["panel_width"], 320)
        self.assertEqual(app.settings["notify_sound"], "")
        self.assertEqual(app.settings["panel_width"], 320)
        self.assertTrue(app.settings["vk_enabled"])
        self.assertEqual(app.settings["vk_url"],
                         "https://vk-mail.vtb.ru/cal/ivanov.ics")
        self.assertEqual(app.settings["vk_login"], "ivanov")
        self.assertEqual(app.settings["vk_poll_min"], 7)
        # пароль в настройках хранится только в зашифрованном виде
        self.assertTrue(app.settings["vk_password"].startswith(
            ("key:", "dpapi:")))
        storage_settings = self.main.storage_mod.Storage(self.data_dir).load_settings()
        self.assertEqual(storage_settings["panel_side"], "left")
        self.assertIn("vk_url", storage_settings)

    def test_settings_have_no_shortcut_section(self):
        """Раздела «Ярлык» в настройках больше нет — ни интерфейса,
        ни сохраняемого флага."""
        app = self.app
        app.open_settings()
        window = app.settings_window
        self.assertFalse(hasattr(self.texts, "SECTION_SHORTCUT"))
        self.assertFalse(hasattr(window, "var_shortcut"))
        self.assertNotIn("shortcut_created", app.settings)
        window.close()

    def test_filters_and_footer(self):
        app = self.app
        first = app.add_task("важная", "high")
        second = app.add_task("незначимая", "low")
        app.apply_settings({**app.settings, "filter_low": False, "filter_high": True})
        app.panel.show()
        app.panel._switch_tab("active")
        visible = app.panel._apply_last_n(app.store.active(), lambda t: t.created_at)
        shown = [t for t in visible if app.panel._visible_by_priority(t)]
        self.assertEqual([t.id for t in shown], [first.id])
        # ссылка «Показать все» включается, когда лимит обрезает список
        for i in range(12):
            app.add_task("задача {0}".format(i), "low")
        app.apply_settings({**app.settings, "last_n": 10, "filter_low": True})
        app.panel.refresh()
        self.assertEqual(app.panel._shown, 10)
        self.assertEqual(app.panel._total, 14)
        app.panel.show_all()
        self.assertEqual(app.panel._shown, 14)

    def test_tags_search_and_undo(self):
        app = self.app
        bread = app.add_task("Купить хлеб", "high", None, "дом магазин")
        app.add_task("Отчёт", "medium", None, "работа")
        app.add_task("Корм коту", "low", "30m", "дом")
        app.panel.show()
        self.assertEqual(len(app.store.tag_counts()), 3)

        # вкладка «Тэги» показывает все теги с кнопкой удаления
        app.panel._switch_tab("tags")
        rows = [w for w in app.panel.inner.winfo_children()]
        self.assertEqual(len(rows), 3)

        # клик по тегу из карточки открывает поиск по активным
        app.panel._switch_tab("active")
        app.panel._tag_search("дом")
        self.assertEqual(app.panel._query(), "#дом")
        shown = [t.id for t in app.store.active()
                 if app.store.matches(t, app.panel._query())]
        self.assertIn(bread.id, shown)

        # удаление тега убирает его из всех задач
        app.panel._delete_tag__ = None
        app.store.remove_tag("дом")
        app.panel.refresh()
        self.assertNotIn("дом", app.store.tag_counts())

        # отмена завершения: галочка -> вернуть
        app.panel._clear_search()
        app.panel._confirm(bread, "done")
        app.panel._confirm(bread, "done")
        done = app.store.get(bread.id)
        self.assertEqual(done.status, "done")
        app.restore(done)
        self.assertEqual(done.status, "active")
        self.assertIn(bread.id, [t.id for t in app.store.active()])

    def test_add_button_by_mouse(self):
        app = self.app
        app.panel.show()
        app.panel.toggle_input(True)
        app.panel.entry.set_value("Задача кнопкой")
        app.panel.tags_entry.set_value("тест")
        app.panel.add_task()
        tasks = app.store.active()
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].text, "Задача кнопкой")
        self.assertEqual(tasks[0].tags, ["тест"])

    def test_toast_compact_and_postpone_chips(self):
        app = self.app
        task = app.add_task("Одна короткая", "medium", "30m")
        task.remind_at = time.time() - 3
        task.notified = False
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        width = toast._width
        self.assertLessEqual(width, 420)
        app.root.update_idletasks()
        # одна задача — окно лишь немного выше строки списка
        self.assertLessEqual(toast.winfo_height(), 250)
        # метки переноса присутствуют и кликабельны
        toast._postpone_now(task, "30m")
        moved = app.store.get(task.id)
        self.assertEqual(moved.postpones, 1)
        self.assertFalse(moved.notified)
        self.assertTrue(app.notifier.toast is None
                        or not app.notifier.toast.winfo_exists())

    def test_cancel_confirm_in_panel(self):
        """Случайное нажатие «подтвердить» можно отменить без завершения."""
        app = self.app
        task = app.add_task("Случайное нажатие", "high")
        app.panel.show()
        app.panel._confirm(task, "done")
        self.assertEqual(app.panel.confirming.get(task.id), "done")
        app.panel.drafts[task.id] = "случайный черновик"
        app.panel._cancel_confirm(task)
        self.assertNotIn(task.id, app.panel.confirming)
        self.assertNotIn(task.id, app.panel.drafts)
        self.assertEqual(app.store.get(task.id).status, "active")

    def test_comment_field_keeps_card_in_place(self):
        """Поле комментария добавляется без смещения окна панели."""
        app = self.app
        task = app.add_task("Задача на месте", "medium")
        app.panel.show()
        y_before = app.panel._anchor_y
        self.assertIsNotNone(y_before)
        app.panel._confirm(task, "done")
        self.assertEqual(app.panel._anchor_y, y_before)
        app.panel._cancel_confirm(task)
        self.assertEqual(app.panel._anchor_y, y_before)

    def test_toast_cancel_keeps_card_order(self):
        """Взвод завершения и его отмена не двигают карточки в тосте."""
        app = self.app
        first = app.add_task("Первая встреча", "high", "30m")
        second = app.add_task("Вторая встреча", "low", "30m")
        for task in (first, second):
            task.remind_at = time.time() - 3
            task.notified = False
        app.notifier.check()
        toast = app.notifier.toast
        self.assertEqual(list(toast.cards), [first.id, second.id])
        y_anchor = toast._anchor_y

        toast._confirm(first, True)
        self.assertIn(first.id, toast._armed)
        order = list(toast.inner.pack_slaves())
        self.assertIs(order[0], toast.cards[first.id])
        self.assertIs(order[1], toast.cards[second.id])
        self.assertEqual(toast._anchor_y, y_anchor)

        toast._cancel_confirm(first)
        self.assertNotIn(first.id, toast._armed)
        self.assertEqual(app.store.get(first.id).status, "active")
        order = list(toast.inner.pack_slaves())
        self.assertIs(order[0], toast.cards[first.id])
        self.assertIs(order[1], toast.cards[second.id])
        self.assertEqual(toast._anchor_y, y_anchor)

    def test_calendar_is_first_tab_and_default(self):
        """«Календарь» — первая вкладка и открыта при запуске: так
        расписание дня встречает пользователя раньше списка дел."""
        app = self.app
        self.assertEqual(app.panel.tab, "calendar")
        self.assertEqual(list(app.panel.tab_chips),
                         ["calendar", "active", "completed", "tags"])
        app.panel.show()
        app.root.update()
        first_chip = app.panel.tabs_row.pack_slaves()[0]
        self.assertEqual(first_chip, app.panel.tab_chips["calendar"])
        self.assertTrue(app.panel.tab_chips["calendar"].selected)

    def test_calendar_tab_shows_meetings(self):
        """Вкладка «Календарь»: расписание по дням и живой кэш встреч."""
        app = self.app
        self.assertIn("calendar", app.panel.tab_chips)

        # пока календарь не подключён — понятная подсказка вместо пустоты
        app.panel.show()
        app.panel._switch_tab("calendar")
        app.root.update()
        self.assertTrue(any("не подключён" in str(w.cget("text"))
                            for w in app.panel.inner.winfo_children()
                            if isinstance(w, tk.Label)))

        # имитация успешной синхронизации: кэш пополнился встречами
        import ical
        now = time.time()
        today = ical.day_start()
        # «Планёрка» — сегодня (не позже полуночи), «Обед» — завтра
        soon = min(now + 3600, today + 86400 - 1800)
        tomorrow = today + 86400 + 3600
        events = [
            {"uid": "e1", "title": "Планёрка", "start": soon,
             "end": soon + 3600, "all_day": False},
            {"uid": "e2", "title": "Обед с командой", "start": tomorrow,
             "end": None, "all_day": False},
        ]
        app.settings["vk_url"] = "https://calendarx.vk-mail.vtb.ru/week/today"
        app.update_calendar_events(events, "vk")
        self.assertEqual(len(app.calendar_events), 2)
        # встречи не создают задач
        self.assertEqual(len(app.store.active()), 0)
        app.panel._switch_tab("calendar")
        app.root.update()

        def label_texts(widget, acc):
            for child in widget.winfo_children():
                if isinstance(child, tk.Label):
                    acc.append(str(child.cget("text")))
                label_texts(child, acc)
            return acc

        # перспектива по умолчанию — «Сегодня»: только сегодняшний день
        self.assertEqual(app.panel.cal_view, "today")
        joined = " ".join(label_texts(app.panel.inner, []))
        self.assertIn("Планёрка", joined)
        self.assertIn("Сегодня", joined)
        self.assertNotIn("Обед с командой", joined)
        # метки напоминания — если до встречи больше 15 минут
        if soon - now > 15 * 60:
            self.assertIn("Напомнить:", joined)
        # быстрая перспектива «Неделя» — календарная: завтрашняя встреча
        # рядом, пока завтра не выпадает из недели (в воскресенье
        # «Неделя» — это один сегодняшний день)
        app.panel._switch_cal_view("week")
        app.root.update()
        joined = " ".join(label_texts(app.panel.inner, []))
        self.assertIn("Планёрка", joined)
        if tomorrow + 3600 < ical.week_end():
            self.assertIn("Обед с командой", joined)
            self.assertIn("Завтра", joined)
        self.assertIn("Календарь",
                      app.panel.tab_chips["calendar"].text)
        # события не попадают на вкладку «Активные»
        app.panel._switch_tab("active")
        app.root.update()
        self.assertEqual(len(app.store.active()), 0)
        app.panel._switch_tab("calendar")

        # каждая проверка календаря — полный снимок: прежние события
        # того же источника заменяются, а не копятся
        moved = [{"uid": "e1", "title": "Планёрка", "start": now + 2 * 86400,
                  "end": None, "all_day": False}]
        app.update_calendar_events(moved, "vk")
        self.assertEqual(len(app.calendar_events), 1)
        self.assertEqual(app.calendar_events[0]["start"], now + 2 * 86400)

        # кэш сохраняется на диск и читается заново
        reloaded = self.main.storage_mod.Storage(
            self.data_dir).load_calendar_events()
        self.assertEqual([e["title"] for e in reloaded], ["Планёрка"])
        self.assertEqual(reloaded[0]["source"], "vk")

    def test_calendar_event_reminder_chips(self):
        """Время напоминания о встречах задаётся только в параметрах:
        строка «Напомнить:» в карточке показывает его единственной
        меткой — покомпонентного выбора больше нет."""
        app = self.app
        import widgets

        def lead_chips():
            def descendants(widget):
                out = []
                for child in widget.winfo_children():
                    out.append(child)
                    out.extend(descendants(child))
                return out
            return [chip for chip in descendants(app.panel.inner)
                    if isinstance(chip, widgets.TextChip)
                    and isinstance(chip.key, int)]

        now = time.time()
        event = {"uid": "e1", "title": "Демо для команды",
                 "start": now + 3600, "end": None, "all_day": False}
        app.update_calendar_events([event], "vk")
        app.panel.show()
        app.panel._switch_tab("calendar")
        app.root.update()

        # в карточке — ЕДИНСТВЕННАЯ метка, равная значению параметров
        chips = lead_chips()
        self.assertEqual(len(chips), 1)
        self.assertEqual(chips[0].key, app.event_lead_default())
        self.assertEqual(chips[0].text,
                         self.texts.lead_minutes_label(
                             app.event_lead_default()))
        self.assertTrue(chips[0].selected)
        self.assertIsNone(chips[0].command)

        # своё число минут (например, 18) — метка показывает его
        # честным числом; выбор «5/15/60» — знакомыми образцами
        app.settings["event_lead_min"] = 18
        app.panel.refresh()
        app.root.update()
        chips = lead_chips()
        self.assertEqual(len(chips), 1)
        self.assertEqual(chips[0].text, "18 мин")

        # старый покомпонентный выбор, доживший в calendar.json,
        # больше ни на что не влияет — действует значение параметров
        app.calendar_events[0]["lead_min"] = 30
        self.assertEqual(app.calendar_events[0]["lead_min"], 30)
        app.panel.refresh()
        app.root.update()
        chips = lead_chips()
        self.assertEqual(chips[0].text, "18 мин")

    def test_event_notification_requires_ack(self):
        """Напоминание о встрече: карточка в окне уведомлений,
        закрывается только кнопкой «Понятно»."""
        app = self.app
        now = time.time()
        # встреча через 4 минуты: напоминание за 5 минут уже «наступило»
        event = {"uid": "e1", "title": "Совещание у руководителя",
                 "start": now + 4 * 60, "end": now + 34 * 60,
                 "all_day": False}
        app.update_calendar_events([event], "vk")
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        self.assertIn("cal:uid:e1", toast.cards)
        self.assertEqual(toast._title_text,
                         self.texts.NOTIFY_TITLE_EVENTS_ONE)
        # «Понятно» гасит напоминание и закрывает окно
        stored = app.calendar_events[0]
        toast._ack_event(stored)
        self.assertTrue(stored["notified"])
        self.assertIsNone(app.notifier.toast)
        # второй цикл не поднимает окно заново
        app.notifier.check()
        self.assertIsNone(app.notifier.toast)

    def test_old_auto_event_tasks_migrated(self):
        """Задачи, когда-то созданные автоматически из встреч,
        после обновления убираются из «Активных»: события живут
        во вкладке «Календарь». Пользовательские задачи не трогаем."""
        import model
        storage = self.main.storage_mod.Storage(self.data_dir)
        # имитируем базу «до обновления»: авто-задача из встречи,
        # своя задача и завершённая авто-встреча
        store = model.TaskStore()
        auto = store.add("Планёрка из календаря", "high",
                         time.time() + 3600, ["встреча"])
        auto.log[-1]["uid"] = "cal-1@vk"
        mine = store.add("Моя собственная задача", "medium")
        done_auto = store.add("Прошлая встреча", "high")
        done_auto.log[-1]["uid"] = "cal-0@vk"
        store.complete(done_auto.id, True)
        storage.save_tasks(store)
        settings = storage.load_settings()
        settings["events_split_done"] = False
        storage.save_settings(settings)
        self.app.sync.stop()
        self.app.root.destroy()
        del self.app

        self.app = self.main.App(data_dir=self.data_dir, with_lock=False)
        active = [t.text for t in self.app.store.active()]
        self.assertIn("Моя собственная задача", active)
        self.assertNotIn("Планёрка из календаря", active)
        # завершённая история остаётся нетронутой
        completed = [t.text for t in self.app.store.completed("done")]
        self.assertIn("Прошлая встреча", completed)
        # миграция одноразовая
        self.assertTrue(self.app.settings["events_split_done"])

    def test_header_buttons_survive_repaint(self):
        """Перерисовка шапки не должна стирать кнопки панели.

        Регрессия: delete("all") удалял из canvas и окна кнопок
        («+», настройки, свернуть) — они пропадали с экрана.
        """
        app = self.app
        app.add_task("Задача", "medium")
        app.panel.show()
        app.root.update()
        for _ in range(3):
            app.panel._paint_header()
            app.root.update()
        self.assertTrue(app.panel.btn_plus.winfo_ismapped())
        self.assertTrue(app.panel.btn_gear.winfo_ismapped())
        self.assertTrue(app.panel.btn_hide.winfo_ismapped())
        # кнопка настроек работает: шестерёнка открывает окно настроек
        app.panel.open_settings()
        self.assertIsNotNone(app.settings_window)

    def test_toast_has_no_dismiss_only_reaction_closes(self):
        """У окна уведомления нет крестика «просто скрыть».

        Реакция обязательна: окно живёт, пока по каждой задаче
        не выбрано действие. Исчезает — когда последняя закрыта.
        """
        app = self.app
        task = app.add_task("Напоминание", "high", "30m")
        task.remind_at = time.time() - 1
        task.notified = False
        app.notifier.check()
        toast = app.notifier.toast
        self.assertIsNotNone(toast)
        self.assertFalse(hasattr(toast, "btn_hide"))
        app.root.update()
        for _ in range(3):
            toast._set_title()        # перерисовка шапки с новым заголовком
            toast._paint_header()
            app.root.update()
        self.assertTrue(toast.winfo_exists())
        # реакция по кнопке «опровергнуть»: два нажатия — окно закрылось
        toast._confirm(task, False)
        self.assertIn(task.id, toast._armed)
        toast._confirm(task, False)
        self.assertEqual(app.store.get(task.id).status, "cancelled")
        self.assertIsNone(app.notifier.toast)

    def test_outside_click_closes_panel_not_toast(self):
        """Щелчок вне приложения закрывает панель, но не уведомление:
        по каждой задаче требуется явная реакция."""
        app = self.app
        task = app.add_task("Напоминание", "high", "30m")
        task.remind_at = time.time() - 1
        task.notified = False
        app.notifier.check()
        app.panel.show()
        app.root.update()
        # курсор «вне» всех окон приложения
        app.root.winfo_pointerx = lambda: -100
        app.root.winfo_pointery = lambda: -100
        app.click_watcher.click_since_last_check = lambda: True
        for _ in range(3):
            app._poll()               # несколько циклов — уведомание держится
        self.assertFalse(app.panel.visible)
        self.assertIsNotNone(app.notifier.toast)
        self.assertTrue(app.notifier.toast.winfo_exists())
        # задачи остались активными
        self.assertEqual(app.store.get(task.id).status, "active")

    def test_ignore_never_hides_toast(self):
        """Простое «игнорирование» не убирает окно: ни таймера,
        ни скрытия по потере внимания — только действия пользователя."""
        app = self.app
        task = app.add_task("Терпеливое напоминание", "medium", "30m")
        task.remind_at = time.time() - 1
        task.notified = False
        app.notifier.check()
        toast = app.notifier.toast
        app.root.update()
        # имитируем десятки секунд полного бездействия вне окна
        app.last_inside = time.time() - 600
        app.root.winfo_pointerx = lambda: -100
        app.root.winfo_pointery = lambda: -100
        for _ in range(6):
            app._poll()
        self.assertTrue(toast.winfo_exists())
        self.assertEqual(list(toast.cards), [task.id])

    def test_inside_click_keeps_toast(self):
        """Щелчок внутри окна уведомления ничего не закрывает."""
        app = self.app
        task = app.add_task("Ещё напоминание", "medium", "30m")
        task.remind_at = time.time() - 1
        task.notified = False
        app.notifier.check()
        toast = app.notifier.toast
        app.root.update()
        self.assertIsNotNone(toast)
        app.root.winfo_pointerx = lambda: toast.winfo_rootx() + 20
        app.root.winfo_pointery = lambda: toast.winfo_rooty() + 20
        app.click_watcher.click_since_last_check = lambda: True
        app._poll()
        self.assertIsNotNone(app.notifier.toast)
        self.assertTrue(toast.winfo_exists())

    def test_add_and_postpone_buttons_differ(self):
        """Кнопка добавления и кнопка переноса выглядят по-разному.

        Регрессия: обе были синими шарами с часами — «выглядят одинаково,
        а делают разное». Теперь «добавить» — синий шар с плюсом,
        «перенести» — янтарный с часами.
        """
        app = self.app
        task = app.add_task("Задача с переносом", "high", "30m")
        app.panel.show()
        # орбы переноса живут в карточках задач — вкладка «Активные»
        app.panel._switch_tab("active")
        app.root.update()
        self.assertEqual(app.panel.btn_add.kind, "blue")
        self.assertEqual(app.panel.btn_add.icon, "plus")

        orbs = []
        orb_cls = self.widgets.OrbButton

        def collect(widget):
            for child in widget.winfo_children():
                if isinstance(child, orb_cls):
                    orbs.append(child)
                collect(child)

        collect(app.panel.inner)
        kinds = {(o.kind, o.icon) for o in orbs}
        self.assertIn(("amber", None), kinds)      # перенос — янтарные часы
        self.assertNotIn(("blue", None), kinds)    # синих часов больше нет

        import assets as assets_mod
        blue_plus = assets_mod.glossy_orb("blue", "normal", 22, icon="plus")
        amber_snooze = assets_mod.glossy_orb("amber", "normal", 22)
        # разные пиксели у шаров добавления и переноса
        self.assertTrue(any(blue_plus.buf[y][x] != amber_snooze.buf[y][x]
                            for y in range(22) for x in range(22)))


if __name__ == "__main__":
    unittest.main()
