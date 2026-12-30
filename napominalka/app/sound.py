# -*- coding: utf-8 -*-
"""Звук уведомления: системные звуки Windows и выбор в настройках."""
import os
import sys

IS_WINDOWS = sys.platform.startswith("win")

try:
    import winsound
except ImportError:
    winsound = None

MEDIA_DIR = os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Media")

# (имя файла в C:\\Windows\\Media, подпись в интерфейсе, запасной псевдоним)
CURATED = (
    ("", "Без звука", None),
    ("Windows Notify System Generic.wav", "Уведомление системы", "SystemAsterisk"),
    ("Windows Notify Calendar.wav", "Календарь", "SystemAsterisk"),
    ("Windows Notify Email.wav", "Почта", "SystemAsterisk"),
    ("Windows Notify Messaging.wav", "Сообщения", "SystemAsterisk"),
    ("Windows Exclamation.wav", "Восклицание", "SystemExclamation"),
    ("Windows Critical Stop.wav", "Критическая остановка", "SystemHand"),
    ("Windows Question.wav", "Вопрос", "SystemQuestion"),
    ("Windows Ding.wav", "Звуковой сигнал", "SystemDefault"),
    ("Windows Error.wav", "Ошибка", "SystemHand"),
    ("tada.wav", "Фанфары", "SystemAsterisk"),
    ("chimes.wav", "Колокольчики", "SystemAsterisk"),
    ("notify.wav", "Почтовый сигнал", "SystemAsterisk"),
)

_DEFAULT_PREFS = ("Windows Notify System Generic.wav", "Windows Notify.wav",
                  "notify.wav", "chimes.wav", "tada.wav")


def media_file(name):
    return os.path.join(MEDIA_DIR, name) if name else None


def file_exists(name):
    path = media_file(name)
    return bool(path) and os.path.isfile(path)


def default_sound_name():
    """Первый существующий системный звук из предпочтительного списка."""
    for name in _DEFAULT_PREFS:
        if file_exists(name):
            return name
    return "Windows Notify System Generic.wav"


def available_sounds():
    """Список (имя файла, подпись) для окна настроек."""
    items = [("", "Без звука")]
    known = set()
    for name, label, _alias in CURATED[1:]:
        known.add(name)
        items.append((name, label))
    if IS_WINDOWS and os.path.isdir(MEDIA_DIR):
        try:
            extra = sorted(f for f in os.listdir(MEDIA_DIR)
                           if f.lower().endswith(".wav") and f not in known)
            items.extend((f, f[:-4]) for f in extra)
        except OSError:
            pass
    return items


def display_label(name):
    for file_name, label in available_sounds():
        if file_name == name:
            return label
    return name[:-4] if name.lower().endswith(".wav") else name


def play(name):
    """Воспроизвести выбранный звук; безопасно на любой платформе."""
    if not name or not IS_WINDOWS or winsound is None:
        return False
    try:
        path = media_file(name)
        if path and os.path.isfile(path):
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return True
        alias = next((a for (n, _l, a) in CURATED if n == name and a), None)
        if alias is None:
            alias = "SystemAsterisk"
        winsound.PlaySound(alias, winsound.SND_ALIAS | winsound.SND_ASYNC)
        return True
    except Exception:
        try:
            winsound.MessageBeep()
        except Exception:
            pass
        return False
