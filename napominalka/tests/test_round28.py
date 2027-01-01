# -*- coding: utf-8 -*-
"""Тесты раунда 28: ответ в календарь без ошибки 412; компактные
подсказки; восстановленные кнопки «глаза» и копирования.

Пользовательские требования раунда:
  — «Реакция на событие календаря» раньше падала с ошибкой 412
    (Precondition Failed): серверы CalDAV требуют вместе с PUT
    заголовок If-Match с версией события (ETag). Теперь версия
    запоминается при каждой проверке календаря, PUT уходит
    с If-Match, а при устаревшей версии событие перечитывается
    и запись повторяется один раз;
  — всплывающие подсказки больше не тянутся одной строкой за край
    экрана: длинный текст складывается в компактный прямоугольник
    ограниченной ширины, окно целиком помещается на экране;
  — подсказка больше не ломает подсветку кнопок при наведении
    (ховер и подсказка работают вместе);
  — кнопки «глаза» (отслеживание встречи) и «два листа» (копирование
    имени комнаты) восстановлены в общем наборе виджетов.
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

import vkmail  # noqa: E402

try:
    import tkinter as tk
except ImportError:
    tk = None

HAVE_DISPLAY = bool(os.environ.get("DISPLAY"))

SAMPLE_ICS = (
    "BEGIN:VCALENDAR\r\n"
    "PRODID:-//VK//Mail Calendar//EN\r\n"
    "VERSION:2.0\r\n"
    "BEGIN:VEVENT\r\n"
    "UID:meet-28@vk\r\n"
    "SUMMARY:Планинг с заказчиком\r\n"
    "DTSTART:20261229T090000Z\r\n"
    "DTEND:20261229T100000Z\r\n"
    "ORGANIZER;CN=Руководитель:mailto:boss@vtb.ru\r\n"
    "ATTENDEE;CN=Иван Иванов;ROLE=REQ-PARTICIPANT;"
    "PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:ivanov@vtb.ru\r\n"
    "END:VEVENT\r\n"
    "END:VCALENDAR\r\n")


def _safe(action):
    """Действие, не падающее на уже закрытом окне (чистка тестов)."""
    try:
        action()
    except Exception:
        pass


def _rsvp_resource(etag='"e1"'):
    """Событие с адресом и версией — как после проверки календаря."""
    return {"href": "https://caldav/ev1.ics", "ics": SAMPLE_ICS,
            "etag": etag}


class TestRsvpIfMatch(unittest.TestCase):
    """PUT ответа уходит с If-Match — сервер не отвечает 412."""

    def test_put_carries_etag_in_if_match(self):
        seen = []

        def fake_try_request(url, login, password, **kwargs):
            seen.append(kwargs)
            return "", False

        original = vkmail._try_request
        vkmail._try_request = fake_try_request
        try:
            ok, reason = vkmail.send_rsvp(_rsvp_resource(),
                                          "ivanov@vtb.ru", "pw", "going")
        finally:
            vkmail._try_request = original
        self.assertTrue(ok, reason)
        self.assertEqual(len(seen), 1)
        headers = seen[0].get("headers", {})
        self.assertEqual(headers.get("If-Match"), '"e1"')

    def test_put_without_etag_has_no_if_match(self):
        # сервер не дал версии — PUT уходит честно, без случайного
        # заголовка; такой ответ может остаться локальным
        seen = []

        def fake_try_request(url, login, password, **kwargs):
            seen.append(kwargs)
            return "", False

        original = vkmail._try_request
        vkmail._try_request = fake_try_request
        try:
            ok, reason = vkmail.send_rsvp(_rsvp_resource(etag=None),
                                          "ivanov@vtb.ru", "pw", "going")
        finally:
            vkmail._try_request = original
        self.assertTrue(ok, reason)
        self.assertNotIn("If-Match", seen[0].get("headers", {}))


class TestRsvp412Retry(unittest.TestCase):
    """412 — событие устарело: перечитать и записать заново."""

    @staticmethod
    def _make_server(fresh_ics, second_put_result):
        """Фейковый сервер: PUT №1 — 412, GET — свежее событие
        с новой версией, PUT №2 — успех или повторный 412."""
        calls = []

        def fake_try_request(url, login, password, **kwargs):
            calls.append((kwargs.get("method", "GET"), kwargs))
            method = kwargs.get("method", "GET")
            if method == "PUT" and len([c for c in calls
                                        if c[0] == "PUT"]) == 1:
                raise vkmail.SyncError("сервер сообщил об устаревших "
                                       "данных (412)", code=412)
            if method == "PUT":
                if second_put_result == "ok":
                    return "", False
                raise vkmail.SyncError("сервер сообщил об устаревших "
                                       "данных (412)", code=412)
            # GET свежего события — вместе с заголовками
            assert kwargs.get("want_headers"), "версия нужна для If-Match"
            return ((fresh_ics, {"ETag": '"e2"'}), False)

        return calls, fake_try_request

    def test_stale_event_refetched_and_retry_succeeds(self):
        calls, fake = self._make_server(SAMPLE_ICS, "ok")
        original = vkmail._try_request
        vkmail._try_request = fake
        try:
            ok, reason = vkmail.send_rsvp(_rsvp_resource(),
                                          "ivanov@vtb.ru", "pw", "declined")
        finally:
            vkmail._try_request = original
        self.assertTrue(ok, reason)
        puts = [kwargs for method, kwargs in calls if method == "PUT"]
        gets = [kwargs for method, kwargs in calls if method != "PUT"]
        self.assertEqual(len(puts), 2, "после 412 PUT повторяется один раз")
        self.assertEqual(len(gets), 1, "событие перечитывается один раз")
        # повтор несёт свежую версию — не ту, что устарела
        self.assertEqual(puts[1].get("headers", {}).get("If-Match"), '"e2"')
        self.assertEqual(puts[0].get("headers", {}).get("If-Match"), '"e1"')
        # свежее событие легло в основу второго PUT
        body = puts[1]["data"].decode("utf-8")
        self.assertIn("PARTSTAT=DECLINED", body)
        self.assertIn("mailto:ivanov@vtb.ru", body)

    def test_double_412_reports_race_lost(self):
        # событие меняется прямо во время ответа — говорим честно
        _calls, fake = self._make_server(SAMPLE_ICS, "412")
        original = vkmail._try_request
        vkmail._try_request = fake
        try:
            ok, reason = vkmail.send_rsvp(_rsvp_resource(),
                                          "ivanov@vtb.ru", "pw", "tentative")
        finally:
            vkmail._try_request = original
        self.assertFalse(ok)
        self.assertIn("попробуйте нажать кнопку ещё раз", reason)

    def test_other_errors_are_not_retried(self):
        # 403 — не про устаревшую версию: перечитывать бессмысленно
        attempts = []

        def fake_try_request(url, login, password, **kwargs):
            attempts.append(kwargs.get("method", "GET"))
            raise vkmail.SyncError("доступ запрещён (403)", fatal=True,
                                    code=403)

        original = vkmail._try_request
        vkmail._try_request = fake_try_request
        try:
            ok, reason = vkmail.send_rsvp(_rsvp_resource(),
                                          "ivanov@vtb.ru", "pw", "going")
        finally:
            vkmail._try_request = original
        self.assertFalse(ok)
        self.assertIn("403", reason)
        self.assertEqual(attempts, ["PUT"], "повторов нет")


@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestCompactTooltip(unittest.TestCase):
    """Подсказка — компактный прямоугольник, целиком на экране."""

    def setUp(self):
        import assets as assets_mod
        self.cache_dir = tempfile.mkdtemp(prefix="napominalka_r28_gfx_")
        self.root = tk.Tk()
        self.root.geometry("100x40+40+40")
        store = assets_mod.Assets(self.root, os.path.join(APP, "assets"),
                                  os.path.join(self.cache_dir, "gfx_cache"))
        import widgets
        self.widgets = widgets
        widgets.set_assets(store)
        self.addCleanup(lambda: _safe(lambda: widgets.set_assets(None)))
        self.addCleanup(
            lambda: _safe(lambda: shutil.rmtree(self.cache_dir,
                                                 ignore_errors=True)))

    def tearDown(self):
        try:
            self.root.destroy()
        except Exception:
            pass

    def _tip_window(self, text):
        label = tk.Label(self.root, text="кнопка")
        label.pack()
        self.widgets.Tooltip.attach(label, text)
        self.widgets.Tooltip._show(label)
        win = getattr(label, "_nap_tip_win", None)
        self.assertIsNotNone(win)
        self.addCleanup(lambda: _safe(win.destroy))
        return label, win

    def test_long_text_wraps_into_compact_rectangle(self):
        long_text = ("За встречей следят: если её перенесут, сменят "
                     "комнату или удалят — придёт уведомление, "
                     "и подсказка не должна вылезать за экран")
        _label, win = self._tip_window(long_text)
        inner = win.nametowidget(win.winfo_children()[0])
        self.assertEqual(int(inner.cget("wraplength")),
                         self.widgets.Tooltip.WIDTH - 16)
        # прямоугольник компактной ширины, а не длинная строка
        self.assertLessEqual(win.winfo_reqwidth(),
                             self.widgets.Tooltip.WIDTH + 12)
        # длинный текст действительно сложился в несколько строк
        self.assertGreater(win.winfo_reqheight(), 40)

    def test_tooltip_stays_on_screen(self):
        # кнопка у правого края экрана — прямоугольник помещается
        # целиком, ничего не уезжает за границу
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        label = tk.Label(self.root, text="кнопка")
        label.place(x=max(0, screen_w - 60), y=max(0, screen_h - 200))
        self.root.update()
        self.widgets.Tooltip.attach(label, "длинная " * 20 + "подсказка")
        self.widgets.Tooltip._show(label)
        win = getattr(label, "_nap_tip_win", None)
        self.assertIsNotNone(win)
        self.addCleanup(lambda: _safe(win.destroy))
        self.root.update()
        self.assertLessEqual(win.winfo_rootx() + win.winfo_width(),
                             screen_w)
        self.assertLessEqual(win.winfo_rooty() + win.winfo_height(),
                             screen_h)

    def test_re_attach_updates_text_without_extra_bindings(self):
        # смена подсказки у кнопки копирования: текст обновился,
        # биндинги наведения не удвоились
        label = tk.Label(self.root, text="кнопка")
        label.pack()
        self.widgets.Tooltip.attach(label, "первая")
        before = self.root.tk.call("bind", label._w, "<Enter>")
        self.widgets.Tooltip.attach(label, "вторая")
        after = self.root.tk.call("bind", label._w, "<Enter>")
        self.assertEqual(before, after, "биндинги наведения плодятся")
        self.assertEqual(label._nap_tip_text, "вторая")

    def test_hover_survives_tooltip_attach(self):
        # у кнопки с подсказкой работает и подсветка наведения —
        # подсказка не затирает чужие биндинги
        btn = self.widgets.FlatButton(self.root, "gear", size=28,
                                      tooltip="что делает кнопка")
        btn.pack()
        self.root.update()
        btn.event_generate("<Enter>")
        self.root.update()
        self.assertTrue(btn.hover, "подсказка сломала подсветку кнопки")
        btn.event_generate("<Leave>")
        self.root.update()
        self.assertFalse(btn.hover)



@unittest.skipUnless(tk is not None and HAVE_DISPLAY,
                     "нет tkinter или графической среды")
class TestExitConfirmation(unittest.TestCase):
    """Кнопка выхода спрашивает ДА / НЕТ — программа не закрывается
    случайным щелчком."""

    def setUp(self):
        import main as main_mod
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r28_exit_")
        self.main_mod = main_mod
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        self.app.settings["hide_delay_sec"] = 9999
        self.app.panel.show()
        self._pump(0.2)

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

    def _pump(self, seconds, condition=None, timeout=3):
        end = time.time() + seconds
        while time.time() < end:
            if condition is not None and condition():
                return
            try:
                self.app.root.update()
            except Exception:
                return
            time.sleep(0.02)
        if condition is not None:
            deadline = time.time() + timeout
            while time.time() < deadline:
                if condition():
                    return
                try:
                    self.app.root.update()
                except Exception:
                    return
                time.sleep(0.02)

    def _ask_window(self):
        return getattr(self.app.panel, "_exit_ask", None)

    def test_click_opens_question_not_quit(self):
        import texts
        self.app.panel._exit_app()
        self._pump(0.2)
        ask = self._ask_window()
        self.assertIsNotNone(ask)
        self.assertTrue(ask.winfo_exists())
        # программа продолжает работать
        self.assertFalse(getattr(self.app, "_quitting", False))
        # в окне есть и вопрос, и обе кнопки — ДА и НЕТ
        import widgets
        buttons = [w for w in self._descendants(ask)
                   if isinstance(w, widgets.VistaButton)]
        texts_of = sorted(str(b.text) for b in buttons)
        self.assertEqual(texts_of,
                         sorted([texts.EXIT_CONFIRM_NO,
                                 texts.EXIT_CONFIRM_YES]))

    def test_second_click_does_not_duplicate(self):
        self.app.panel._exit_app()
        self._pump(0.2)
        first = self._ask_window()
        self.app.panel._exit_app()
        self._pump(0.2)
        again = self._ask_window()
        self.assertIs(first, again, "второй щелчок плодит окна")

    def test_no_keeps_app_alive(self):
        self.app.panel._exit_app()
        self._pump(0.2)
        self.app.panel._exit_no()
        self._pump(0.2)
        self.assertIsNone(self._ask_window())
        self.assertFalse(getattr(self.app, "_quitting", False))
        self.assertTrue(self.app.root.winfo_exists())

    def test_yes_quits(self):
        self.app.panel._exit_app()
        self._pump(0.2)
        self.app.panel._exit_yes()
        self._pump(0.3,
                   condition=lambda: getattr(self.app, "_quitting", False),
                   timeout=2)
        self.assertTrue(getattr(self.app, "_quitting", False))

    @staticmethod
    def _descendants(widget):
        out = []
        for child in widget.winfo_children():
            out.append(child)
            out.extend(TestExitConfirmation._descendants(child))
        return out


def _event(uid, title, start, end=None, **extra):
    record = {"uid": uid, "title": title, "start": start, "end": end,
              "all_day": False, "location": "", "room": "",
              "source": "vk", "lead_min": None, "notified": False,
              "start_notified": False}
    record.update(extra)
    return record


@unittest.skipUnless(HAVE_DISPLAY and tk is not None,
                     "нужен экран и tkinter")
class TestNewMeetingAck(unittest.TestCase):
    """«Понятно» на карточке «новая встреча»: подтвердить уведомление
    можно и не отвечая «Иду» / «Не иду» / «Может быть» — оба пути
    работают рядом."""

    def setUp(self):
        import main as main_mod
        self.data_dir = tempfile.mkdtemp(prefix="napominalka_r28_ack_")
        self.app = main_mod.App(data_dir=self.data_dir, with_lock=False)
        self.app.settings["hide_delay_sec"] = 9999
        self.app.settings["event_lead_min"] = 5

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
            except Exception:
                return
            time.sleep(0.02)

    def _news_toast(self, uid="ack-1"):
        """Синхронизация приносит новую встречу — карточка уже на экране."""
        import ical
        now = time.time()
        self.app.update_calendar_events(
            [_event("base", "Стендап", now + 3600, now + 4000)], "vk")
        self._pump(0.1)
        fresh = _event(uid, "Внеплановое демо", now + 7200, now + 8200)
        self.app.update_calendar_events(
            [dict(self.app.calendar_events[0]), fresh], "vk")
        live = next(e for e in self.app.calendar_events if e["uid"] == uid)
        self.assertIsInstance(live.get("new_flag"), dict)
        self.app.notifier.check()
        self._pump(0.2)
        toast = self.app.notifier.toast
        self.assertIsNotNone(toast, "карточка «новая встреча» не появилась")
        return toast, "new:uid:" + uid, live

    def test_card_has_both_ack_button_and_rsvp(self):
        """На карточке есть и «Понятно», и три ответа — выбор за
        пользователем."""
        import widgets
        import texts
        toast, key, _ = self._news_toast()
        self.assertIn(key, toast.cards)
        widgets_in_card = []
        stack = [toast.cards[key]]
        while stack:
            widget = stack.pop()
            for child in widget.winfo_children():
                widgets_in_card.append(child)
                stack.append(child)
        orbs = [w for w in widgets_in_card
                if isinstance(w, widgets.OrbButton) and w.kind == "green"]
        self.assertEqual(len(orbs), 1, "зелёный шар «Понятно» не один")
        self.assertEqual(orbs[0]._nap_tip_text, texts.CAL_NEW_ACK_TIP,
                         "подпись шара не про закрытие без ответа")
        chips = [w for w in widgets_in_card
                 if isinstance(w, widgets.TextChip)]
        self.assertEqual([c.text for c in chips],
                         [texts.RSVP_GOING, texts.RSVP_DECLINED,
                          texts.RSVP_TENTATIVE],
                         "кнопки «Иду»/«Не иду»/«Может быть» пропали")

    def test_ack_button_closes_card_without_rsvp(self):
        """«Понятно» гасит уведомление, ответ об участии не пишется."""
        toast, key, live = self._news_toast()
        card = toast.cards[key]
        stack = [card]
        orb = None
        while stack and orb is None:
            widget = stack.pop()
            for child in widget.winfo_children():
                if isinstance(child, _orb_class()) and child.kind == "green":
                    orb = child
                stack.append(child)
        self.assertIsNotNone(orb, "кнопка «Понятно» не найдена")
        orb.command()
        self._pump(0.2)
        self.assertNotIn(key, toast.cards, "карточка не закрылась")
        live2 = next(e for e in self.app.calendar_events
                     if e["uid"] == "ack-1")
        self.assertIsNone(live2.get("new_flag"),
                          "метка «новая» не погашена")
        import ical
        self.assertIsNone(ical.event_rsvp(live2),
                          "ответ об участии записан без согласия")
        # «скоро встреча» остаётся честным: время ещё не пришло,
        # повторного уведомления прямо сейчас быть не должно
        self.assertTrue(not live2.get("notified"))

    def test_rsvp_after_ack_still_possible(self):
        """После «Понятно» встречу видно в списке — ответить можно там."""
        import texts
        toast, key, live = self._news_toast()
        toast._ack_new(toast._event_cards[key]["record"])
        self._pump(0.2)
        panel = self.app.panel
        panel.show()
        panel._switch_tab("calendar")
        self._pump(0.3)
        labels = " ".join(str(w.cget("text")) for w in _all_labels(panel))
        self.assertIn("Внеплановое демо", labels,
                      "встреча пропала из списка после «Понятно»")
        self.assertIn(texts.RSVP_ROW_TITLE, labels,
                      "в списке нет строки «Пойдёте?»")


def _orb_class():
    import widgets
    return widgets.OrbButton


def _all_labels(widget):
    import tkinter as tk_mod
    out = []
    for child in widget.winfo_children():
        if isinstance(child, tk_mod.Label):
            out.append(child)
        out.extend(_all_labels(child))
    return out


if __name__ == "__main__":
    unittest.main()
