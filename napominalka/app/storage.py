# -*- coding: utf-8 -*-
"""Сохранение задач и настроек в JSON-файлах."""
import json
import os
import time

import model


class Storage:
    """Чтение и запись данных с защитой от повреждённых файлов."""

    def __init__(self, base_dir):
        self.base_dir = base_dir
        os.makedirs(base_dir, exist_ok=True)
        self.tasks_path = os.path.join(base_dir, "tasks.json")
        self.settings_path = os.path.join(base_dir, "settings.json")
        self.calendar_path = os.path.join(base_dir, "calendar.json")

    # --- низкий уровень ---
    def _read(self, path):
        try:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
        except FileNotFoundError:
            return {}
        except Exception:
            try:
                os.replace(path, path + ".bak")
            except OSError:
                pass
            return {}

    def _write(self, path, data):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
        os.replace(tmp, path)

    # --- задачи ---
    def load_tasks(self):
        data = self._read(self.tasks_path)
        items = data.get("tasks", []) if isinstance(data, dict) else []
        tasks = []
        for item in items:
            if isinstance(item, dict) and (item.get("text") or "").strip():
                tasks.append(model.Task.from_dict(item))
        return model.TaskStore(tasks)

    def save_tasks(self, store):
        data = {"version": 1, "saved_at": time.time(),
                "tasks": [task.to_dict() for task in store.tasks.values()]}
        self._write(self.tasks_path, data)

    # --- встречи календаря (вкладка «Календарь») ---
    def load_calendar_events(self):
        """Кэш встреч: uid, title, start, end, location, room, lead_min,
        notified, source, tracked, start_notified, change.

        lead_min — время напоминания, выбранное в карточке встречи
        (минуты до начала; None — использовать значение по умолчанию),
        notified — было ли уведомление уже показано, location — место
        встречи, room — ссылка на комнату Dion (в календаре VK она
        живёт в поле «Видеосвязь»): обе живут и после перезапуска.
        tracked — «глаза» (None — как в настройках, True/False — выбор
        пользователя), start_notified — было ли уведомление «встреча
        началась», change — непогашенная запись «встреча изменена»,
        rsvp — ответ об участии (None / 'going' / 'declined' /
        'tentative'; прежний 'no_want' читается как 'declined'),
        new_flag — живая метка «новая встреча», rsvp_send и rsvp_error —
        судьба отправки ответа в календарь ('sent' / 'fail' / 'local').
        """
        data = self._read(self.calendar_path)
        items = data.get("events", []) if isinstance(data, dict) else []
        events = []
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                start = float(item.get("start") or 0)
            except (TypeError, ValueError):
                continue
            title = str(item.get("title") or "").strip()[:200]
            if not title or start <= 0:
                continue
            try:
                end = float(item.get("end")) if item.get("end") else None
            except (TypeError, ValueError):
                end = None
            try:
                lead = int(item.get("lead_min"))
                lead = max(0, lead)
            except (TypeError, ValueError):
                lead = None
            tracked_raw = item.get("tracked")
            change = item.get("change")
            new_flag = item.get("new_flag")
            rsvp = item.get("rsvp")
            if rsvp == "no_want":
                rsvp = "declined"     # прежний «не хочу» = «не иду»
            rsvp_send = item.get("rsvp_send")
            events.append({"uid": str(item.get("uid") or "")[:120],
                           "title": title, "start": start, "end": end,
                           "all_day": bool(item.get("all_day")),
                           "location": str(item.get("location") or "")[:500],
                           "room": str(item.get("room") or "")[:500],
                           "lead_min": lead,
                           "notified": bool(item.get("notified")),
                           "source": str(item.get("source") or ""),
                           "tracked": (None if tracked_raw is None
                                       else bool(tracked_raw)),
                           "start_notified": bool(item.get("start_notified")),
                           "change": change if isinstance(change, dict)
                                   else None,
                           "rsvp": rsvp if rsvp in ("going", "declined",
                                                  "tentative") else None,
                           "rsvp_send": (rsvp_send
                                         if rsvp_send in ("sent", "fail",
                                                          "local") else None),
                           "rsvp_error": (str(item.get("rsvp_error") or "")
                                          [:300] or None),
                           "new_flag": (new_flag if isinstance(new_flag, dict)
                                        else None)})
        return events

    def save_calendar_events(self, events, changes=None):
        self._write(self.calendar_path,
                    {"version": 1, "saved_at": time.time(),
                     "events": list(events or []),
                     "changes": list(changes or [])})

    def load_calendar_changes(self):
        """Записи об удалённых отслеживаемых встречах («призраки»).

        Показываются 15 минут — до реакции пользователя или истечения
        срока; устаревшие записи убираются при первом же обращении.
        """
        data = self._read(self.calendar_path)
        items = data.get("changes", []) if isinstance(data, dict) else []
        out = []
        for item in items:
            if not isinstance(item, dict) or \
                    str(item.get("kind") or "") != "deleted":
                continue
            try:
                start = float(item.get("start") or 0)
                at = float(item.get("at") or 0)
            except (TypeError, ValueError):
                continue
            title = str(item.get("title") or "").strip()[:200]
            if not title or not at:
                continue
            out.append({"kind": "deleted", "title": title,
                        "start": start, "at": at,
                        "room": str(item.get("room") or "")[:500],
                        "location": str(item.get("location") or "")[:500],
                        "event_key": str(item.get("event_key") or "")[:160],
                        "tracked": bool(item.get("tracked"))})
        return out

    # --- настройки ---
    def load_settings(self):
        data = self._read(self.settings_path)
        return data if isinstance(data, dict) else {}

    def save_settings(self, settings):
        self._write(self.settings_path, dict(settings))
