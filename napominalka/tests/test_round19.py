# -*- coding: utf-8 -*-
"""Раунд 19: значок копирования имени комнаты рядом со ссылкой.

Просьба пользователя: рядом с именем комнаты Dion добавить кнопку
копирования — «два листа бумаги, наложенные друг на друга со
смещением», как значки копирования кода на форумах. Один щелчок
кладёт имя комнаты в буфер обмена целиком: вставить его в приложение
Дионы руками — секунда дела, переписывать посимвольно не нужно.

Проверяется всё по цепочке: сам значок рисуется двумя листами,
кнопка кладёт текст в буфер и на миг становится галочкой, кнопка
стоит рядом с именем комнаты в уведомлении и в карточке календаря,
а у встреч без комнаты кнопки нет.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))

import assets as assets_mod  # noqa: E402
import ical                  # noqa: E402
import texts                 # noqa: E402
import widgets               # noqa: E402


def _room_event(uid="copy-1", location="", title="тест2"):
    """Встреча с комнатой Dion в поле «Видеосвязь», как на фото пользователя."""
    return {"uid": uid, "title": title,
            "start": time.time() + 25 * 60, "end": None,
            "all_day": False, "location": location,
            "room": "https://dion.vc/event/marakushin"}


def _all_descendants(widget):
    """Все виджеты поддерева, включая вложенные строки-рамки."""
    out = []
    for child in widget.winfo_children():
        out.append(child)
        out.extend(_all_descendants(child))
    return out


class TestCopyIconRaster(unittest.TestCase):
    """Значок «copy» — два листа со смещением, как на форумах с кодом."""

    @staticmethod
    def _filled(raster, x, y):
        return raster.buf[y][x][3] > 0

    def test_two_offset_sheets_at_24px(self):
        r = assets_mod.draw_icon("copy", 24, "#2E77BB")
        # задний лист — сверху-справа, передний — снизу-слева:
        # именно «наложенные со смещением», а не рядом и не вросли
        back = any(self._filled(r, x, y)
                   for y in range(3, 9) for x in range(16, 22))
        front = any(self._filled(r, x, y)
                    for y in range(16, 22) for x in range(3, 9))
        self.assertTrue(back, "заднего листа сверху-справа нет")
        self.assertTrue(front, "переднего листа снизу-слева нет")
        # пустые углы подтверждают смещение: листы не квадрат целиком
        top_left = any(self._filled(r, x, y)
                       for y in range(3, 8) for x in range(3, 8))
        bottom_right = any(self._filled(r, x, y)
                           for y in range(16, 21) for x in range(16, 21))
        self.assertFalse(top_left, "верхний-левый угол должен быть пуст")
        self.assertFalse(bottom_right, "нижний-правый угол должен быть пуст")

    def test_visible_at_12px(self):
        r = assets_mod.draw_icon("copy", 12, "#2E77BB")
        filled = sum(1 for row in r.buf for px in row if px[3] > 0)
        self.assertGreater(filled, 30,
                           "значок в 12px пустой — не разглядеть")
        back = any(self._filled(r, x, y) for y in range(2, 5) for x in range(8, 12))
        front = any(self._filled(r, x, y) for y in range(8, 11) for x in range(2, 6))
        self.assertTrue(back and front,
                        "оба листа должны быть видны в 12px")


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestCopyButtonWidget(unittest.TestCase):
    """Кнопка-«два листа»: щелчок — текст в буфере, значок — галочка."""

    def setUp(self):
        self.cache_dir = tempfile.mkdtemp(prefix="napominalka_r19_gfx_")
        self.root = tk.Tk()
        self.root.geometry("+20+20")
        store = assets_mod.Assets(self.root, os.path.join(APP, "assets"),
                                 os.path.join(self.cache_dir, "gfx_cache"))
        widgets.set_assets(store)

    def tearDown(self):
        try:
            self.root.destroy()
        except Exception:
            pass
        widgets.set_assets(None)
        shutil.rmtree(self.cache_dir, ignore_errors=True)

    def _button(self, text="marakushin"):
        btn = widgets.CopyButton(self.root, text,
                                 tooltip=texts.CAL_ROOM_COPY_TIP,
                                 copied_tip=texts.CAL_ROOM_COPIED_TIP,
                                 size=20, icon_size=12)
        btn.pack()
        self.root.update()
        return btn

    def test_click_puts_text_into_clipboard(self):
        btn = self._button("marakushin")
        self.assertEqual(btn.copy_text(), "marakushin")
        btn.command()  # тот же путь, что и щелчок мышью
        self.root.update()
        self.assertEqual(self.root.clipboard_get(), "marakushin")

    def test_icon_becomes_check_and_reverts(self):
        btn = self._button()
        self.assertEqual(btn.icon, "copy")
        btn.command()
        self.root.update()
        self.assertEqual(btn.icon, "check",
                         "после щелчка значок — галочка «скопировано»")
        self.assertEqual(btn._nap_tip_text, texts.CAL_ROOM_COPIED_TIP)
        btn._revert()
        self.root.update()
        self.assertEqual(btn.icon, "copy", "значок возвращается сам")
        self.assertEqual(btn._nap_tip_text, texts.CAL_ROOM_COPY_TIP)

    def test_revert_is_safe_after_destroy(self):
        btn = self._button()
        btn.command()
        btn.destroy()
        btn._revert()  # не должен падать по уничтоженной кнопке

    def test_second_click_reschedules_revert(self):
        btn = self._button()
        btn.command()
        first_job = btn._revert_job
        self.assertIsNotNone(first_job)
        btn.command()
        self.assertIsNotNone(btn._revert_job)
        self.assertNotEqual(btn._revert_job, first_job)
        btn._cancel_revert()
        self.assertIsNone(btn._revert_job)


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestCopyRoomButtonInToast(unittest.TestCase):
    """«Комната: marakushin [два листа]» — прямо в окне уведомления."""

    @staticmethod
    def _descendants(widget):
        return _all_descendants(widget)

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r19_ui_")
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

    def _toast_with(self, event):
        app = self.app
        app.update_calendar_events([event], "vk")
        app.settings["event_lead_min"] = 30
        app.notifier.check()
        app.root.update()
        self.assertIsNotNone(app.notifier.toast)
        return app.notifier.toast

    def _copy_buttons(self, root):
        return [item for item in self._descendants(root)
                if isinstance(item, widgets.CopyButton)]

    def test_copy_button_next_to_room_link(self):
        toast = self._toast_with(_room_event("copy-toast-1"))
        links = [item for item in self._descendants(toast.inner)
                 if isinstance(item, widgets.LinkLabel)]
        self.assertTrue(any(str(item.cget("text")) == "marakushin"
                            for item in links),
                        "ссылка-имя комнаты пропала из уведомления")
        buttons = self._copy_buttons(toast.inner)
        self.assertEqual(len(buttons), 1,
                         "у комнаты должна быть ровно одна кнопка копирования")
        btn = buttons[0]
        self.assertEqual(btn.copy_text(), "marakushin")
        # ссылка открывается, как раньше, — кнопка её не сломала
        with mock.patch("util.open_url") as opener:
            link = next(item for item in links
                        if str(item.cget("text")) == "marakushin")
            link.command()
        opener.assert_called_once_with("https://dion.vc/event/marakushin")

    def test_click_in_notification_fills_clipboard(self):
        toast = self._toast_with(_room_event("copy-toast-2"))
        btn = self._copy_buttons(toast.inner)[0]
        btn.command()
        self.app.root.update()
        self.assertEqual(self.app.root.clipboard_get(), "marakushin",
                         "щелчок по кнопке не положил имя в буфер")

    def test_no_room_no_copy_button(self):
        event = {"uid": "copy-toast-3", "title": "тест",
                 "start": time.time() + 25 * 60, "end": None,
                 "all_day": False, "location": "", "room": ""}
        toast = self._toast_with(event)
        self.assertEqual(len(self._copy_buttons(toast.inner)), 0,
                         "без комнаты кнопки копирования быть не должно")

    def test_place_and_room_still_one_button(self):
        toast = self._toast_with(_room_event("copy-toast-4",
                                             location="Переговорная 3-12"))
        self.assertEqual(len(self._copy_buttons(toast.inner)), 1)
        labels = [str(item.cget("text"))
                  for item in self._descendants(toast.inner)
                  if isinstance(item, tk.Label)]
        self.assertTrue(any("Переговорная 3-12" in text for text in labels))


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestCopyRoomButtonInCard(unittest.TestCase):
    """Тот же значок в карточке встречи на вкладке «Календарь»."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r19_card_")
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

    def test_copy_button_in_calendar_card(self):
        holder = tk.Frame(self.app.panel.inner)
        self.app.panel._cal_place_row(_room_event("copy-card-1"), holder,
                                      "#FFFFFF")
        buttons = [item for item in _all_descendants(holder)
                   if isinstance(item, widgets.CopyButton)]
        self.assertEqual(len(buttons), 1,
                         "в карточке нет кнопки копирования имени")
        btn = buttons[0]
        self.assertEqual(btn.copy_text(), "marakushin")
        btn.command()
        self.app.root.update()
        self.assertEqual(self.app.root.clipboard_get(), "marakushin")


if __name__ == "__main__":
    unittest.main()
