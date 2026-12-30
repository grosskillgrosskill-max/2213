# -*- coding: utf-8 -*-
"""Настройки приложения: значения по умолчанию и проверка значений."""

PANEL_SIDES = ("left", "right")
PANEL_WIDTH_MIN, PANEL_WIDTH_MAX = 280, 560
BROW_HEIGHT_MIN, BROW_HEIGHT_MAX = 100, 480
LAST_N_CHOICES = (0, 10, 20, 50)

# Часовой пояс показа больше не выбирается в настройках: программа
# ВСЕГДА ориентируется на установленное время компьютера (пояс
# перечитывается при каждом обновлении календаря). Прежний параметр
# tz_utc_offset из старых настроек игнорируется и исчезает из
# settings.json при первом сохранении.
MSK_UTC_OFFSET = 3

# Отслеживание изменений встреч: следить за всеми или вручную («глаза»)
TRACK_MODES = ("all", "manual")

DEFAULTS = {
    "panel_side": "right",           # где располагается панель и бровка
    "panel_width": 380,              # ширина панели, пикс.
    "brow_height": 200,              # высота бровки, пикс.
    "hide_delay_sec": 3,             # сколько секунд ждать до автоскрытия
    "notify_sound": "Windows Notify System Generic.wav",
    "show_overdue": True,            # показывать напоминания, накопившиеся за выключение
    "filter_low": True,              # показывать задачи низкого приоритета
    "filter_medium": True,
    "filter_high": True,
    "last_n": 0,                     # 0 — показывать все задачи
    "event_lead_min": 5,             # напоминать о встречах за N минут
    "track_mode": "all",             # отслеживание изменений встреч:
                                     # all — все, manual — где нажали «глаза»
    "rsvp_enabled": True,             # «Реакция на событие календаря»:
                                     # строка «Пойдёте?» с кнопками «Иду» /
                                     # «Не иду» / «Может быть» в карточках
                                     # и уведомлениях; ответ уходит в календарь
    "shortcut_done": False,          # ярлык на рабочем столе уже создан
                                     # (внутренний флаг, в настройках не виден)
    "events_split_done": False,      # авто-задачи из встреч убраны из
                                     # «Активных» (внутренний флаг)
    # синхронизация с календарём VK Почты (VK WorkSpace)
    "vk_enabled": False,             # включён ли автосбор встреч
    "vk_url": "",                    # ссылка для CalDAV из настроек календаря
    "vk_login": "",                  # доменный логин
    "vk_password": "",               # пароль для внешних приложений
                                     # (хранится только зашифрованным)
    "vk_poll_min": 5,                # интервал опроса, минут
    "debug_mode": False,             # панель генерации тестовых задач и встреч
                                     # (включается в настройках, в интерфейсе —
                                     # надстройка над наименованием задачи)
}

VK_URL_MAX = 500
VK_LOGIN_MAX = 128
VK_PASSWORD_MAX = 16384      # зашифрованная запись длиннее самого пароля
VK_POLL_MIN, VK_POLL_MAX = 1, 120


def _clamp_int(value, low, high, fallback):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, value))


def sanitize(data):
    """Приведение любых прочитанных настроек к корректному виду."""
    out = dict(DEFAULTS)
    if not isinstance(data, dict):
        return out
    data = dict(data)          # чужой словарь не портим
    for key in DEFAULTS:
        if key in data:
            out[key] = data[key]

    if out["panel_side"] not in PANEL_SIDES:
        out["panel_side"] = DEFAULTS["panel_side"]
    out["panel_side"] = str(out["panel_side"])

    out["panel_width"] = _clamp_int(out["panel_width"], PANEL_WIDTH_MIN,
                                    PANEL_WIDTH_MAX, DEFAULTS["panel_width"])
    out["brow_height"] = _clamp_int(out["brow_height"], BROW_HEIGHT_MIN,
                                    BROW_HEIGHT_MAX, DEFAULTS["brow_height"])
    out["hide_delay_sec"] = _clamp_int(out["hide_delay_sec"], 1, 15,
                                       DEFAULTS["hide_delay_sec"])
    try:
        last_n = int(out["last_n"])
    except (TypeError, ValueError):
        last_n = DEFAULTS["last_n"]
    out["last_n"] = last_n if last_n in LAST_N_CHOICES else 0

    out["event_lead_min"] = _clamp_int(out["event_lead_min"], 1, 24 * 60,
                                      DEFAULTS["event_lead_min"])
    if out["track_mode"] not in TRACK_MODES:
        out["track_mode"] = DEFAULTS["track_mode"]
    out["track_mode"] = str(out["track_mode"])

    out["vk_enabled"] = bool(out["vk_enabled"])
    out["vk_url"] = str(out["vk_url"] or "").strip()[:VK_URL_MAX]
    out["vk_login"] = str(out["vk_login"] or "").strip()[:VK_LOGIN_MAX]
    out["vk_password"] = str(out["vk_password"] or "")[:VK_PASSWORD_MAX]
    out["vk_poll_min"] = _clamp_int(out["vk_poll_min"], VK_POLL_MIN,
                                    VK_POLL_MAX, DEFAULTS["vk_poll_min"])

    for key in ("filter_low", "filter_medium", "filter_high",
                "show_overdue", "shortcut_done", "events_split_done",
                "debug_mode", "rsvp_enabled"):
        out[key] = bool(out[key])

    out["notify_sound"] = str(out["notify_sound"] or "")
    return out
