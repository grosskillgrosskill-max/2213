# -*- coding: utf-8 -*-
"""Тесты синхронизации с календарём VK Почты.

Сеть проверяется на локальном HTTP-сервере: он умеет отвечать и как
CalDAV (207 Multi-Status со ссылками на события), и простым GET файла
.ics — как настоящий сервер VK WorkSpace.
"""
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

import ical
import vkmail

ICS_ONE = ("BEGIN:VCALENDAR\r\n"
           "BEGIN:VEVENT\r\nUID:e1\r\nSUMMARY:Планёрка с коллегами\r\n"
           "DTSTART:20300915T100000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
ICS_TWO = ("BEGIN:VCALENDAR\r\n"
           "BEGIN:VEVENT\r\nUID:e2\r\nSUMMARY:Созвон по проекту\r\n"
           "DTSTART:20300916T150000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
ICS_WHOLE = ICS_ONE.replace("END:VCALENDAR\r\n", "") + \
    ICS_TWO.split("BEGIN:VCALENDAR\r\n", 1)[1]
MULTISTATUS = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<D:multistatus xmlns:D="DAV:">\n'
    '<D:response><D:href>/cal/e1.ics</D:href></D:response>\n'
    '<D:response><D:href>/cal/e2.ics</D:href></D:response>\n'
    '</D:multistatus>\n'
)


class _CalendarHandler(BaseHTTPRequestHandler):
    """Мини-сервер: mode 'caldav' — REPORT/207, 'plain' — GET целиком."""

    def _serve_body(self, body, status=200, kind="text/calendar"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_REPORT(self):
        if self.server.mode == "caldav":
            self._serve_body(MULTISTATUS, status=207,
                             kind="application/xml; charset=utf-8")
        else:
            self.send_error(501)

    def do_GET(self):
        if self.server.require_auth and \
                "Authorization" not in self.headers:
            self.send_error(401)
            return
        if self.path.endswith("e1.ics"):
            self._serve_body(ICS_ONE)
        elif self.path.endswith("e2.ics"):
            self._serve_body(ICS_TWO)
        elif self.path.endswith("cal.ics"):
            self._serve_body(ICS_WHOLE)
        else:
            self.send_error(404)

    def log_message(self, *_args):
        pass


class _Server:
    """Запуск тестового сервера на свободном порту."""

    def __init__(self, mode="caldav", require_auth=False):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _CalendarHandler)
        self.httpd.mode = mode
        self.httpd.require_auth = require_auth
        self.thread = threading.Thread(target=self.httpd.serve_forever,
                                        daemon=True)
        self.thread.start()

    @property
    def base(self):
        host, port = self.httpd.server_address
        return "http://{0}:{1}".format(host, port)

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=3)


class _StubPanel:
    """Панель-заглушка: считает полные и лёгкие обновления."""

    def __init__(self):
        self.refreshes = 0
        self.light_updates = 0

    def refresh(self):
        self.refreshes += 1

    def calendar_changed(self):
        self.refreshes += 1

    def refresh_cal_status(self):
        self.light_updates += 1


class _StubApp:
    """Минимальное приложение для проверки синхронизации."""

    def __init__(self, settings=None):
        import model
        self.store = model.TaskStore()
        self.settings = dict(settings or {})
        self.panel = _StubPanel()
        self.saves = 0
        self.calendar_events = []

    def save(self):
        self.saves += 1

    def update_calendar_events(self, events, source):
        """Кэш вкладки «Календарь» — как в приложении: вернём, изменилось ли."""
        merged = ical.merge_events(self.calendar_events, events, source)
        changed = (ical.events_signature(merged)
                   != ical.events_signature(self.calendar_events))
        self.calendar_events = merged
        return changed


class TestNormalizeUrl(unittest.TestCase):

    def test_adds_https(self):
        self.assertEqual(vkmail.normalize_url("vk-mail.vtb.ru/cal/"),
                         "https://vk-mail.vtb.ru/cal/")

    def test_webcal_to_https(self):
        self.assertEqual(vkmail.normalize_url("webcal://x.y/z.ics"),
                         "https://x.y/z.ics")

    def test_https_untouched(self):
        url = "https://vk-mail.vtb.ru/dav/ivanov/calendar.ics"
        self.assertEqual(vkmail.normalize_url("  " + url + " "), url)

    def test_empty_raises(self):
        with self.assertRaises(vkmail.SyncError) as caught:
            vkmail.normalize_url("")
        self.assertTrue(caught.exception.fatal)


class TestHttpMessages(unittest.TestCase):

    def test_auth_codes_fatal(self):
        for code in (401, 403, 404):
            message, fatal = vkmail._http_message(code)
            self.assertTrue(fatal)
            self.assertIn(str(code), message)

    def test_other_codes_not_fatal(self):
        for code in (405, 500, 507):
            _message, fatal = vkmail._http_message(code)
            self.assertFalse(fatal)


class TestFetchCalendar(unittest.TestCase):

    def test_caldav_report_multistatus(self):
        server = _Server(mode="caldav")
        try:
            pieces, ssl_warn = vkmail.fetch_calendar(
                server.base + "/cal/", "ivanov", "secret")
        finally:
            server.stop()
        self.assertFalse(ssl_warn)
        self.assertEqual(len(pieces), 2)
        events = []
        for href, piece, _etag in pieces:
            # ответ об участии вернётся по адресу события — он не пуст
            self.assertTrue(href)
            events.extend(ical.parse_events(piece))
        self.assertEqual({event["title"] for event in events},
                         {"Планёрка с коллегами", "Созвон по проекту"})

    def test_plain_get_fallback(self):
        server = _Server(mode="plain")
        try:
            pieces, _warn = vkmail.fetch_calendar(
                server.base + "/cal.ics", "", "")
        finally:
            server.stop()
        self.assertEqual(len(pieces), 1)
        # готовая лента приезжает без адреса события: ответ об участии
        # по такой встрече живёт только в Напоминалке
        self.assertIsNone(pieces[0][0])
        events = ical.parse_events(pieces[0][1])
        self.assertEqual(len(events), 2)

    def test_auth_required_raises_fatal(self):
        server = _Server(mode="caldav", require_auth=True)
        try:
            with self.assertRaises(vkmail.SyncError) as caught:
                vkmail.fetch_calendar(server.base + "/cal/", "", "")
        finally:
            server.stop()
        self.assertTrue(caught.exception.fatal)
        self.assertIn("401", str(caught.exception))

    def test_not_calendar_raises(self):
        server = _Server(mode="plain")
        try:
            # по этому пути сервер вернёт 404
            with self.assertRaises(vkmail.SyncError):
                vkmail.fetch_calendar(server.base + "/nope.ics", "", "")
        finally:
            server.stop()


class TestWebCalendarUrl(unittest.TestCase):
    """Веб-адрес страницы календаря: …/week|day|month|agenda/today."""

    def test_views_recognized(self):
        for view in ("day", "week", "month", "agenda"):
            url = "https://calendarx.vk-mail.vtb.ru/{0}/today".format(view)
            self.assertEqual(vkmail.web_calendar_view(url), view)

    def test_mixed_case_and_slashes(self):
        self.assertEqual(
            vkmail.web_calendar_view("https://x.y/Week/"), "week")
        self.assertEqual(
            vkmail.web_calendar_view("https://x.y/agenda/2026-12-17"),
            "agenda")

    def test_caldav_url_is_not_web(self):
        self.assertIsNone(vkmail.web_calendar_view(
            "https://vk-mail.vtb.ru/dav/ivanov/calendar.ics"))
        self.assertIsNone(vkmail.web_calendar_view(
            "https://calendarx.vk-mail.vtb.ru/"))
        self.assertIsNone(vkmail.web_calendar_view("не-адрес"))

    def test_candidates_for_calendarx(self):
        url = "https://calendarx.vk-mail.vtb.ru/week/today"
        candidates = vkmail._caldav_candidates(url)
        self.assertIn("https://calendarx.vk-mail.vtb.ru/caldav/", candidates)
        self.assertIn("https://calendarx.vk-mail.vtb.ru/dav/", candidates)
        self.assertIn("https://calendarx.vk-mail.vtb.ru/caldav", candidates)
        self.assertIn("https://calendarx.vk-mail.vtb.ru/dav", candidates)
        self.assertIn("https://caldav.vk-mail.vtb.ru/caldav/", candidates)
        self.assertIn("https://dav.vk-mail.vtb.ru/dav/", candidates)
        self.assertEqual(len(candidates), len(set(candidates)))
        # 4 пути на своём хосте + по два на соседних caldav. и dav.
        self.assertEqual(len(candidates), 8)

    def test_candidates_plain_host_without_siblings(self):
        candidates = vkmail._caldav_candidates("https://mail.example.ru/week")
        self.assertEqual(candidates,
                         ["https://mail.example.ru/caldav/",
                          "https://mail.example.ru/dav/",
                          "https://mail.example.ru/caldav",
                          "https://mail.example.ru/dav"])


class TestFetchWebUrl(unittest.TestCase):
    """Синхронизация по адресу страницы календаря."""

    def test_web_url_caldav_report(self):
        # сервер отвечает CalDAV-ответом прямо по адресу …/week/today
        server = _Server(mode="caldav")
        try:
            pieces, ssl_warn = vkmail.fetch_calendar(
                server.base + "/week/today", "ivanov", "secret")
        finally:
            server.stop()
        self.assertFalse(ssl_warn)
        self.assertEqual(len(pieces), 2)

    def test_web_url_finds_endpoint_by_candidates(self):
        # по самому адресу страницы сервер отдаёт 404, но на /dav/
        # живёт CalDAV — перебор должен его найти
        class _Routing(_CalendarHandler):
            def do_REPORT(self):
                if self.server.mode == "caldav" and \
                        self.path.startswith("/dav/"):
                    self._serve_body(MULTISTATUS, status=207,
                                     kind="application/xml; charset=utf-8")
                else:
                    self.send_error(404)

            def do_GET(self):
                if self.path.endswith("e1.ics"):
                    self._serve_body(ICS_ONE)
                elif self.path.endswith("e2.ics"):
                    self._serve_body(ICS_TWO)
                else:
                    self.send_error(404)

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Routing)
        httpd.mode = "caldav"
        httpd.require_auth = False
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            pieces, _warn = vkmail.fetch_calendar(
                "http://127.0.0.1:{0}/week/today".format(
                    httpd.server_address[1]), "", "")
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertEqual(len(pieces), 2)

    def test_web_url_all_failed_gives_hint(self):
        server = _Server(mode="plain")
        try:
            with self.assertRaises(vkmail.SyncError) as caught:
                vkmail.fetch_calendar(server.base + "/agenda/today", "", "")
        finally:
            server.stop()
        self.assertTrue(caught.exception.fatal)
        message = str(caught.exception)
        # без логина — прежде всего просим заполнить учётные данные
        self.assertIn("CalDAV", message)
        self.assertIn("логин", message)

    def test_web_url_without_caldav_tells_about_settings(self):
        # учётные данные указаны, но CalDAV-сервер по адресу не нашёлся:
        # подскажем, где именно в веб-клиенте живёт «Ссылка для CalDAV»
        server = _Server(mode="plain")
        try:
            with self.assertRaises(vkmail.SyncError) as caught:
                vkmail.fetch_calendar(server.base + "/agenda/today",
                                      "ivanov@vtb.ru", "secret")
        finally:
            server.stop()
        message = str(caught.exception)
        self.assertIn("настройках календаря", message)
        self.assertIn("Где взять ссылку", message)

    def test_web_url_auth_error_preferred(self):
        # Basic-авторизация не прошла — скажем об этом,
        # а не «не удалось угадать адрес»
        server = _Server(mode="caldav", require_auth=True)
        try:
            with self.assertRaises(vkmail.SyncError) as caught:
                vkmail.fetch_calendar(server.base + "/day/today", "", "")
        finally:
            server.stop()
        self.assertIn("401", str(caught.exception))


PRINCIPAL_XML = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<D:multistatus xmlns:D="DAV:">\n'
    '  <D:response><D:href>/.well-known/caldav/</D:href>'
    '<D:propstat><D:prop>'
    '<D:current-user-principal>'
    '<D:href>/principals/ivanov%40vtb.ru/</D:href>'
    '</D:current-user-principal></D:prop>'
    '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>\n'
    '</D:multistatus>\n')
HOMESET_XML = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<D:multistatus xmlns:D="DAV:" '
    'xmlns:C="urn:ietf:params:xml:ns:caldav">\n'
    '  <D:response><D:href>/principals/ivanov%40vtb.ru/</D:href>'
    '<D:propstat><D:prop>'
    '<C:calendar-home-set>'
    '<D:href>/calendars/ivanov%40vtb.ru/</D:href>'
    '</C:calendar-home-set></D:prop>'
    '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>\n'
    '</D:multistatus>\n')
CALENDARS_XML = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<D:multistatus xmlns:D="DAV:" '
    'xmlns:C="urn:ietf:params:xml:ns:caldav">\n'
    '  <D:response><D:href>/calendars/ivanov%40vtb.ru/work/</D:href>'
    '<D:propstat><D:prop><D:resourcetype>'
    '<D:collection/><C:calendar/></D:resourcetype>'
    '<D:displayname>Рабочий</D:displayname></D:prop>'
    '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>\n'
    '  <D:response><D:href>/calendars/ivanov%40vtb.ru/inbox/</D:href>'
    '<D:propstat><D:prop><D:resourcetype><D:collection/>'
    '</D:resourcetype></D:prop>'
    '<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>\n'
    '</D:multistatus>\n')
MULTISTATUS_DISCOVERY = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<D:multistatus xmlns:D="DAV:">\n'
    '<D:response><D:href>/calendars/ivanov%40vtb.ru/work/e1.ics</D:href>'
    '</D:response>\n'
    '<D:response><D:href>/calendars/ivanov%40vtb.ru/work/e2.ics</D:href>'
    '</D:response>\n'
    '</D:multistatus>\n')
MULTISTATUS_EMPTY = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<D:multistatus xmlns:D="DAV:">\n'
    '</D:multistatus>\n')


class _DiscoveryHandler(_CalendarHandler):
    """RFC 6764: well-known -> principal -> home set -> calendars."""

    def _xml(self, body, status=207):
        self._serve_body(body, status=status,
                         kind="application/xml; charset=utf-8")

    def do_PROPFIND(self):
        if getattr(self.server, "no_wellknown", False) and \
                self.path.startswith("/.well-known/caldav"):
            self.send_error(404)
            return
        if getattr(self.server, "auth_wellknown", False) and \
                self.path.startswith("/.well-known/caldav"):
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if getattr(self.server, "redirect_wellknown", False) and \
                self.path.startswith("/.well-known/caldav"):
            self.send_response(301)
            self.send_header("Location", "/dav/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        serving = {
            "/.well-known/caldav": PRINCIPAL_XML,
            "/.well-known/caldav/": PRINCIPAL_XML,
            "/dav/": PRINCIPAL_XML,
            "/": PRINCIPAL_XML,
            "/principals/ivanov%40vtb.ru/": HOMESET_XML,
            "/dav/u/": HOMESET_XML,
            "/calendars/ivanov%40vtb.ru/": CALENDARS_XML,
            "/dav/u/cal/": CALENDARS_XML,
        }
        body = serving.get(self.path)
        if body is None:
            self.send_error(404)
            return
        self._xml(body)

    def do_REPORT(self):
        if self.path in ("/calendars/ivanov%40vtb.ru/work/",
                         "/dav/u/cal/work/"):
            if getattr(self.server, "empty_week", False):
                self._xml(MULTISTATUS_EMPTY)
            else:
                self._xml(MULTISTATUS_DISCOVERY)
        else:
            self.send_error(501)

    def do_GET(self):
        if self.path.endswith("e1.ics"):
            self._serve_body(ICS_ONE)
        elif self.path.endswith("e2.ics"):
            self._serve_body(ICS_TWO)
        else:
            self.send_error(404)


class TestWebUrlDiscovery(unittest.TestCase):
    """Обнаружение CalDAV по адресу страницы (RFC 6764)."""

    def _server(self, **flags):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _DiscoveryHandler)
        httpd.mode = "discovery"
        httpd.require_auth = False
        for key, value in flags.items():
            setattr(httpd, key, value)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        return httpd

    def _stop(self, httpd):
        httpd.shutdown()
        httpd.server_close()
        httpd.serve_thread and None

    def test_wellknown_chain_finds_calendars(self):
        httpd = self._server()
        try:
            pieces, ssl_warn = vkmail.fetch_calendar(
                "http://127.0.0.1:{0}/week/today".format(
                    httpd.server_address[1]), "ivanov@vtb.ru", "secret")
        finally:
            httpd.shutdown(); httpd.server_close()
        self.assertFalse(ssl_warn)
        self.assertEqual(len(pieces), 2)
        titles = {e["title"] for _href, p, _etag in pieces
                  for e in ical.parse_events(p)}
        self.assertEqual(titles, {"Планёрка с коллегами",
                                  "Созвон по проекту"})

    def test_wellknown_redirect_is_followed(self):
        # /.well-known/caldav чаще всего отвечает переносом 301
        httpd = self._server(redirect_wellknown=True)
        try:
            pieces, _warn = vkmail.fetch_calendar(
                "http://127.0.0.1:{0}/week/today".format(
                    httpd.server_address[1]), "ivanov@vtb.ru", "secret")
        finally:
            httpd.shutdown(); httpd.server_close()
        self.assertEqual(len(pieces), 2)

    def test_root_discovery_without_wellknown(self):
        # /.well-known/caldav на сервере нет, зато корень хоста сам
        # отвечает PROPFIND'ом — как calendar.mail.ru
        httpd = self._server(no_wellknown=True)
        try:
            pieces, _warn = vkmail.fetch_calendar(
                "http://127.0.0.1:{0}/week/today".format(
                    httpd.server_address[1]), "ivanov@vtb.ru", "secret")
        finally:
            httpd.shutdown(); httpd.server_close()
        self.assertEqual(len(pieces), 2)

    def test_wellknown_auth_error_surfaces(self):
        # сервер потребовал вход и не пустил: важнее «не угадали адрес»
        # сказать про логин и «пароль для внешних приложений»
        httpd = self._server(auth_wellknown=True)
        try:
            with self.assertRaises(vkmail.SyncError) as caught:
                vkmail.fetch_calendar(
                    "http://127.0.0.1:{0}/week/today".format(
                        httpd.server_address[1]), "ivanov@vtb.ru", "secret")
        finally:
            httpd.shutdown(); httpd.server_close()
        self.assertIn("401", str(caught.exception))

    def test_empty_week_is_not_error(self):
        # календарь без встреч на срок — честный пустой результат,
        # а не «сервер не вернул календарь»
        httpd = self._server(empty_week=True)
        try:
            pieces, _warn = vkmail.fetch_calendar(
                "http://127.0.0.1:{0}/week/today".format(
                    httpd.server_address[1]), "ivanov@vtb.ru", "secret")
        finally:
            httpd.shutdown(); httpd.server_close()
        self.assertEqual(pieces, [])

    def test_direct_caldav_empty_report_is_not_error(self):
        # то же — для прямой ссылки CalDAV
        httpd = self._server(empty_week=True)
        try:
            pieces, _warn = vkmail.fetch_calendar(
                "http://127.0.0.1:{0}/dav/u/cal/work/".format(
                    httpd.server_address[1]), "ivanov@vtb.ru", "secret")
        finally:
            httpd.shutdown(); httpd.server_close()
        self.assertEqual(pieces, [])


class TestFinishCycle(unittest.TestCase):
    """Итог фоновой проверки: кэш, статус и бережливая панель."""

    @staticmethod
    def _wired_app(settings):
        # как в живом приложении: панель слушает итоги проверки —
        # полный кадр при изменениях, лёгкая строка состояния без них
        app = _StubApp(settings)
        sync = vkmail.VkMailSync(app)

        def on_status(_ok, _message, _count, changed):
            if changed:
                app.panel.calendar_changed()
            else:
                app.panel.refresh_cal_status()

        sync.on_status(on_status)
        return app, sync

    def _events_future(self, minutes_ahead=120):
        import time as _time
        import datetime as _dt
        start = _dt.datetime.fromtimestamp(
            _time.time() + minutes_ahead * 60).strftime("%Y%m%dT%H%M%S")
        text = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:t1\r\n"
                "SUMMARY:Встреча с командой\r\nDTSTART:{0}\r\n"
                "END:VEVENT\r\nEND:VCALENDAR\r\n").format(start)
        return ical.parse_events(text)

    def test_events_fill_calendar_not_tasks(self):
        app, sync = self._wired_app({"event_lead_min": 5})
        sync._finish_cycle(self._events_future(), "", False)
        self.assertGreater(app.panel.refreshes, 0)
        # события не становятся задачами: «Активные» — только про дела
        self.assertEqual(len(app.store), 0)
        # встреча попадает в расписание вкладки «Календарь»
        self.assertEqual(len(app.calendar_events), 1)
        event = app.calendar_events[0]
        self.assertEqual(event["title"], "Встреча с командой")
        self.assertEqual(event["source"], "vk")
        self.assertFalse(event["notified"])
        self.assertEqual(sync.last_error, "")
        self.assertIsNotNone(sync.last_sync_at)

    def test_second_run_no_duplicates_and_no_rebuild(self):
        app, sync = self._wired_app({"event_lead_min": 5})
        events = self._events_future()
        sync._finish_cycle(events, "", False)
        built = app.panel.refreshes
        # повторный снимок без изменений: панель не перестраивается —
        # только лёгкое обновление строки состояния
        sync._finish_cycle(events, "", False)
        self.assertEqual(len(app.calendar_events), 1)
        self.assertEqual(app.panel.refreshes, built)
        self.assertGreaterEqual(app.panel.light_updates, 1)

    def test_removed_event_rebuilds(self):
        # встреча исчезла с сервера — расписание стало другим,
        # панель обязана обновиться, пусть новых встреч и нет
        app, sync = self._wired_app({"event_lead_min": 5})
        events = self._events_future()
        sync._finish_cycle(events, "", False)
        self.assertEqual(app.panel.refreshes, 1)
        sync._finish_cycle([], "", False)
        self.assertEqual(app.calendar_events, [])
        self.assertEqual(app.panel.refreshes, 2)

    def test_ignored_events_skipped(self):
        app, sync = self._wired_app({"event_lead_min": 5})
        past = ical.parse_events(
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:p1\r\n"
            "SUMMARY:Уже прошло\r\nDTSTART:20200101T100000\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n")
        sync._finish_cycle(past, "", False)
        self.assertEqual(len(app.store), 0)
        # давние прошедшие встречи в расписание не попадают
        self.assertEqual(app.calendar_events, [])

    def test_error_keeps_cache_and_status(self):
        app, sync = self._wired_app({"event_lead_min": 5})
        sync._finish_cycle(self._events_future(), "", False)
        built = app.panel.refreshes
        # сбой проверки не рушит расписание и не считается обновлением
        sync._finish_cycle([], "сервер молчит", False)
        self.assertEqual(len(app.calendar_events), 1)
        self.assertEqual(app.panel.refreshes, built)
        self.assertEqual(sync.last_error, "сервер молчит")


class TestThreadLifecycle(unittest.TestCase):

    def test_start_stop_clean(self):
        app = _StubApp({"vk_enabled": False, "vk_url": ""})
        sync = vkmail.VkMailSync(app)
        sync.start()
        self.assertTrue(sync._thread.is_alive())
        sync.stop()
        self.assertFalse(sync._thread is not None
                         and sync._thread.is_alive())
        joined = sync._thread
        if joined is not None:
            joined.join(timeout=2)
            self.assertFalse(joined.is_alive())

    def test_restart_replaces_thread(self):
        app = _StubApp({"vk_enabled": False, "vk_url": ""})
        sync = vkmail.VkMailSync(app)
        sync.start()
        first = sync._thread
        sync.restart()
        second = sync._thread
        self.assertIsNot(first, second)
        first.join(timeout=2)
        second.join(timeout=2)
        self.assertFalse(first.is_alive())
        sync.stop()


OWA_LOGIN_HTML = ("<!DOCTYPE html><html><head><title>Вход</title></head>"
                  "<body>Войдите в свою учётную запись</body></html>")


class _OwaHandler(_CalendarHandler):
    """Мини-сервер OWA: страница входа на /owa, лента .ics по ссылке.

    REPORT считает вызовы: для страниц и лент Outlook программа
    должна обходиться одним GET (CalDAV в Exchange нет).
    """

    def do_REPORT(self):
        self.server.report_count = getattr(
            self.server, "report_count", 0) + 1
        self.send_error(501)

    def do_GET(self):
        if self.path.endswith("calendar.ics") or \
                self.path.endswith("cal.ics"):
            self._serve_body(ICS_ONE)
        elif self.path.startswith("/owa") or self.path.startswith("/page"):
            self._serve_body(OWA_LOGIN_HTML,
                             kind="text/html; charset=utf-8")
        else:
            self.send_error(404)

    def log_message(self, *_args):
        pass


class TestOutlookWebUrl(unittest.TestCase):
    """Распознавание адресов веб-Outlook и готовых лент .ics."""

    def test_outlook_hosts_recognized(self):
        self.assertTrue(vkmail.outlook_web_url(
            "https://outlook.vtb.ru/owa/#path=/calendar"))
        self.assertTrue(vkmail.outlook_web_url(
            "https://outlook.office365.com/owa/"))
        self.assertTrue(vkmail.outlook_web_url("https://outlook.live.com/"))

    def test_owa_path_recognized(self):
        # хост не «outlook», но путь /owa — тоже веб-Outlook
        self.assertTrue(vkmail.outlook_web_url(
            "https://mail.corp.ru/owa/#path=/calendar"))
        # и опубликованная лента живёт на том же хосте OWA
        self.assertTrue(vkmail.outlook_web_url(
            "https://outlook.vtb.ru/owa/calendar/abc/calendar.ics"))

    def test_non_outlook_urls_not_recognized(self):
        self.assertFalse(vkmail.outlook_web_url(
            "https://calendarx.vk-mail.vtb.ru/week/today"))
        self.assertFalse(vkmail.outlook_web_url(
            "https://vk-mail.vtb.ru/dav/ivanov/calendar.ics"))
        self.assertFalse(vkmail.outlook_web_url("не-адрес"))

    def test_ics_feed_urls(self):
        self.assertTrue(vkmail.ics_feed_url(
            "https://outlook.vtb.ru/owa/calendar/abc/calendar.ics"))
        self.assertTrue(vkmail.ics_feed_url(
            "https://x.y/cal.ics?download=1"))     # ?параметры не мешают
        self.assertTrue(vkmail.ics_feed_url(
            "https://x.y/basic.ics/"))             # хвостовой слеш не мешает
        self.assertFalse(vkmail.ics_feed_url("https://x.y/dav/cal/"))
        self.assertFalse(vkmail.ics_feed_url(
            "https://calendarx.vk-mail.vtb.ru/week/today"))
        self.assertFalse(vkmail.ics_feed_url("https://x.y/owa/"))


class TestOutlookWebFlow(unittest.TestCase):
    """Веб-Outlook: страница подсказывает публикацию, лента скачивается."""

    def _server(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _OwaHandler)
        httpd.mode = "owa"
        httpd.require_auth = False
        httpd.report_count = 0
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        return httpd

    def _stop(self, httpd):
        httpd.shutdown()
        httpd.server_close()

    def _base(self, httpd):
        return "http://{0}:{1}".format(*httpd.server_address)

    def test_owa_page_gives_publish_hint(self):
        # страница из браузера отвечает окном входа: программа должна
        # подсказать про «Публикацию календаря» — и без CalDAV-запросов
        httpd = self._server()
        try:
            with self.assertRaises(vkmail.SyncError) as caught:
                vkmail.fetch_calendar(
                    self._base(httpd) + "/owa/#path=/calendar", "", "")
        finally:
            self._stop(httpd)
        message = str(caught.exception)
        self.assertTrue(caught.exception.fatal)
        self.assertIn("веб-Outlook", message)
        self.assertIn("Публикация календаря", message)
        self.assertIn(".ics", message)
        # раунд 13: «#»-ссылки объявлены внутренними адресами страницы
        self.assertIn("#…", message)
        self.assertIn("инкогнито", message)
        self.assertEqual(httpd.report_count, 0)   # REPORT не посылали

    def test_owa_published_ics_downloaded(self):
        # опубликованная ICS-ссылка работает без логина и пароля
        httpd = self._server()
        try:
            pieces, _warn = vkmail.fetch_calendar(
                self._base(httpd) + "/owa/calendar/abc/calendar.ics",
                "", "")
        finally:
            self._stop(httpd)
        self.assertEqual(len(pieces), 1)
        self.assertIsNone(pieces[0][0])
        events = ical.parse_events(pieces[0][1])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["title"], "Планёрка с коллегами")
        self.assertEqual(httpd.report_count, 0)   # ленту просто скачали

    def test_any_ics_feed_skips_caldav_talk(self):
        # обычная лента .ics (Google и другие) — тоже один GET
        httpd = self._server()
        try:
            pieces, _warn = vkmail.fetch_calendar(
                self._base(httpd) + "/cal.ics", "", "")
        finally:
            self._stop(httpd)
        self.assertEqual(len(pieces), 1)
        self.assertEqual(httpd.report_count, 0)

    def test_generic_page_keeps_caldav_hint(self):
        # страница на постороннем сервере — прежний совет про CalDAV
        httpd = self._server()
        try:
            with self.assertRaises(vkmail.SyncError) as caught:
                vkmail.fetch_calendar(self._base(httpd) + "/page", "", "")
        finally:
            self._stop(httpd)
        message = str(caught.exception)
        self.assertTrue(caught.exception.fatal)
        self.assertIn("CalDAV", message)
        self.assertNotIn("Публикация календаря", message)


if __name__ == "__main__":
    unittest.main()
