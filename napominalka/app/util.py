# -*- coding: utf-8 -*-
"""Вспомогательные функции: пути, даты, числительные, единственный экземпляр."""
import base64
import datetime as _dt
import hashlib
import hmac
import os
import socket
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)

MONTHS_GEN = ("января", "февраля", "марта", "апреля", "мая", "июня",
              "июля", "августа", "сентября", "октября", "ноября", "декабря")

LOCK_HOST = "127.0.0.1"
LOCK_PORT = 50779


def default_data_dir():
    """Папка данных: %APPDATA%\\Napominalka (или ~/.napominalka вне Windows)."""
    if os.name == "nt" and os.environ.get("APPDATA"):
        return os.path.join(os.environ["APPDATA"], "Napominalka")
    return os.path.join(os.path.expanduser("~"), ".napominalka")


def ensure_dir(path):
    os.makedirs(path, exist_ok=True)
    return path


def open_path(path):
    """Открыть файл в программе по умолчанию (блокнот — для журнала).

    True — команда отдана системе; False — не получилось, и вызывающему
    стоит показать путь человеку, чтобы он открыл файл сам.
    """
    if not path or not os.path.exists(path):
        return False
    try:
        if os.name == "nt":
            os.startfile(path)                      # noqa: S606
            return True
        import subprocess
        subprocess.Popen(["xdg-open", path])        # noqa: S603
        return True
    except Exception:
        return False


def open_url(url):
    """Открыть веб-ссылку в браузере по умолчанию.

    True — команда отдана системе; False — не получилось: ссылка
    останется просто надписью, программа продолжает работать.
    Так открывается комната встречи Dion из карточки на вкладке
    «Календарь».
    """
    try:
        import webbrowser
        webbrowser.open(url)
        return True
    except Exception:
        return False


# --- целостность набора файлов программы ---

APP_MODULES = ("assets", "boot", "brow", "calendar_picker", "chrome",
               "debug_gen", "fade", "gfx", "ical", "journal",
               "main", "model", "notify", "panel", "scheduler",
               "settings", "settings_ui", "shortcut", "sound", "storage",
               "texts", "theme", "tray", "util", "vkmail", "widgets")


def check_app_modules(names=None):
    """Проверяет, что все модули программы доступны.

    Возвращает список пар (имя модуля, причина сбоя). Пустой список —
    набор файлов полный и согласованный. Так «полуобновлённая» папка app
    обнаруживается сразу при запуске, а не молча неработающей кнопкой.
    """
    import importlib
    problems = []
    for name in names or APP_MODULES:
        try:
            importlib.import_module(name)
        except Exception as error:
            problems.append((name, "{0}".format(error)))
    return problems


def plural(n, one, few, many):
    """Русская форма слова после числительного: plural(2, 'задача', 'задачи', 'задач')."""
    n = abs(int(n)) % 100
    digit = n % 10
    if 11 <= n <= 14:
        return many
    if digit == 1:
        return one
    if 2 <= digit <= 4:
        return few
    return many


# --- часовой пояс показа ---
# Пояс показа всегда берётся по часам САМОГО КОМПЬЮТЕРА: во сколько
# встреча по установленному на ПК времени — так её и показывает
# программа. Сотрудник в Самаре с местным временем увидит московскую
# встречу в 10:00; если же часы ПК поставлены по Москве, а сотрудник
# на Сахалине, — программа живёт по московским часам, как настроен
# компьютер. Пояс перечитывается при каждом обновлении календаря:
# сменили время или пояс на ПК — расписание перестроится само.
# Форматирование не зависит от района часового пояса: стенное время
# считается от UTC по поясу ПК.

MSK_OFFSET_MIN = 180            # Москва, UTC+3
_zone_offset_min = MSK_OFFSET_MIN


def set_display_zone(offset_min):
    """Применить пояс показа (минуты от UTC) для всего показа времени.

    Приложение вызывает с поясом компьютера при запуске и после каждой
    проверки календаря; тесты подставывают пояс напрямую. Некорректное
    значение молча превращается в московское.
    """
    global _zone_offset_min
    try:
        _zone_offset_min = int(offset_min)
    except (TypeError, ValueError):
        _zone_offset_min = MSK_OFFSET_MIN


def pc_zone_offset_min():
    """Пояс, установленный на компьютере, минут от UTC.

    Читается по системным часам с учётом действующего перехода
    на летнее время (для России его нет, но пояс остаётся честным
    и на любой другой системе). Сбой чтения — московское время.
    """
    try:
        offset = _dt.datetime.now().astimezone().utcoffset()
        if offset is not None:
            return int(offset.total_seconds() // 60)
    except Exception:
        pass
    return MSK_OFFSET_MIN


def display_zone_min():
    """Действующий пояс показа, минут от UTC (180 — Москва)."""
    return _zone_offset_min


def pc_zone_label():
    """Подпись действующего пояса показа для настроек: «UTC+4, МСК+1».

    В приложении это пояс компьютера (он применяется при запуске
    и после каждой проверки календаря). Москва подписана просто
    «МСК»: относительно неё назначают встречи.
    """
    offset_min = _zone_offset_min
    hours = offset_min // 60
    minutes = abs(offset_min % 60)
    utc = "UTC+{0}".format(hours) if minutes == 0 else \
        "UTC+{0}:{1:02d}".format(hours, minutes)
    msk = offset_min // 60 - MSK_OFFSET_MIN // 60
    if msk == 0:
        tag = "МСК"
    elif msk > 0:
        tag = "МСК+{0}".format(msk)
    else:
        tag = "МСК{0}".format(msk)
    return "{0}, {1}".format(utc, tag)


def _pseudo(ts):
    """«Псевдовремя»: метка, прочитанная как UTC, даёт стенное время
    выбранного пояса — все форматы ниже работают только с ним."""
    return ts + _zone_offset_min * 60


def zone_stamp(fmt, ts=None):
    """strftime по выбранному поясу — для статусов и журналов.

    Аналог time.strftime(fmt, time.localtime(ts)), только стенное
    время берётся по поясу из настроек, а не по часам компьютера.
    """
    ts = time.time() if ts is None else ts
    return time.strftime(fmt, time.gmtime(_pseudo(ts)))


def _hm(ts):
    return time.strftime("%H:%M", time.gmtime(_pseudo(ts)))


def _zdate(ts):
    """Календарная дата метки по выбранному поясу."""
    return _dt.datetime.fromtimestamp(_pseudo(ts),
                                      _dt.timezone.utc).date()


def human_day_time(ts, now=None):
    """«сегодня в 14:32» / «вчера в 09:00» / «5 декабря, 14:32»."""
    now = time.time() if now is None else now
    day = _zdate(ts)
    today = _zdate(now)
    if day == today:
        return "сегодня в " + _hm(ts)
    if day == today - _dt.timedelta(days=1):
        return "вчера в " + _hm(ts)
    if day.year == today.year:
        return "{0} {1}, {2}".format(day.day, MONTHS_GEN[day.month - 1], _hm(ts))
    return "{0} {1} {2} г., {3}".format(day.day, MONTHS_GEN[day.month - 1],
                                        day.year, _hm(ts))


def remind_when(ts, now=None):
    """«в 14:32» / «завтра в 09:00» / «5 декабря, 14:32»."""
    now = time.time() if now is None else now
    day = _zdate(ts)
    today = _zdate(now)
    if day == today:
        return "в " + _hm(ts)
    if day == today + _dt.timedelta(days=1):
        return "завтра в " + _hm(ts)
    if day.year == today.year:
        return "{0} {1}, {2}".format(day.day, MONTHS_GEN[day.month - 1], _hm(ts))
    return "{0} {1} {2} г., {3}".format(day.day, MONTHS_GEN[day.month - 1],
                                        day.year, _hm(ts))


def day_key(ts):
    """Ключ дня для группировки: у всех событий одного дня он одинаков.

    День считается по выбранному в настройках поясу."""
    return _zdate(ts).toordinal()


def human_day(ts, now=None):
    """«Сегодня» / «Завтра» / «5 декабря» / «5 декабря 2027 г.»."""
    now = time.time() if now is None else now
    day = _zdate(ts)
    today = _zdate(now)
    if day == today:
        return "Сегодня"
    if day == today + _dt.timedelta(days=1):
        return "Завтра"
    if day.year == today.year:
        return "{0} {1}".format(day.day, MONTHS_GEN[day.month - 1])
    return "{0} {1} {2} г.".format(day.day, MONTHS_GEN[day.month - 1], day.year)


def time_range(start, end=None):
    """«10:00–11:30»; если время конца неизвестно — просто «10:00»."""
    if not end or end <= start:
        return _hm(start)
    return "{0}–{1}".format(_hm(start), _hm(end))


class SingleInstance:
    """Мягкая блокировка второго экземпляра через локальный сокет."""

    def __init__(self, host=LOCK_HOST, port=LOCK_PORT):
        self._sock = None
        self.ok = False
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind((host, port))
            sock.listen(1)
            self._sock = sock
            self.ok = True
        except OSError:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    def release(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
            self.ok = False


def set_dpi_awareness():
    """Чёткость интерфейса на экранах с масштабированием (только Windows)."""
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class ClickWatcher:
    """Замечает щелчок левой кнопкой мыши в любой точке экрана (Windows).

    Tkinter видит события только внутри собственных окон, а щелчок
    по чужой программе — нет. Поэтому опрашиваем состояние кнопки
    через GetAsyncKeyState: старший бит — кнопка зажата прямо сейчас,
    младший — между вызовами был щелчок. Вызывающий код сам решает,
    попал ли щелчок в пределы приложения.
    """

    VK_LBUTTON = 0x01

    def __init__(self):
        self._api = None
        if os.name == "nt":
            try:
                import ctypes
                self._api = ctypes.windll.user32
                self._api.GetAsyncKeyState.restype = ctypes.c_short
                self._api.GetAsyncKeyState.argtypes = [ctypes.c_int]
            except Exception:
                self._api = None

    def click_since_last_check(self):
        """True, если со времени прошлого вызова мышь щёлкала (или зажата)."""
        if self._api is None:
            return False
        try:
            state = self._api.GetAsyncKeyState(self.VK_LBUTTON)
            return bool(state & 1) or state < 0
        except Exception:
            return False


# --- защищённое хранение секретов: DPAPI в Windows, иначе шифрование ключом ---

# Запись о пароле в settings.json всегда имеет метку способа шифрования.
# Метка «plain:» и пароль вовсе без метки — это старые версии: такие
# записи по-прежнему ЧИТАЮТСЯ (чтобы переехать на шифрование без
# повторного ввода пароля), но новые записи открытого текста больше
# не создаются ни при каких условиях.

_PLAIN_MARK = "plain:"
_DPAPI_MARK = "dpapi:"
_KEY_MARK = "key:v1:"

_KEY_FILE_NAME = ".napominalka.key"
_key_dir = None
_key_cache = {}


def set_secret_key_dir(directory):
    """Папка, где лежит файл ключа шифрования.

    Приложение указывает сюда папку своих настроек при запуске
    (%APPDATA%\\Napominalka): ключ живёт рядом с settings.json.
    Тесты подставляют свою временную папку. Смена папки сбрасывает
    кэш — каждая папка шифрует своим ключом.
    """
    global _key_dir
    _key_dir = directory or None
    _key_cache.clear()


def _secret_key():
    """32 случайных байта из файла ключа; создаётся при первом обращении.

    None — ключ недоступен (не удалось создать файл): тогда шифрование
    невозможно, и вызвать нельзя — лучше потерять пароль, чем хранить
    его открытым текстом.
    """
    if not _key_dir:
        set_secret_key_dir(default_data_dir())
    directory = _key_dir
    key = _key_cache.get(directory)
    if key is not None:
        return key
    path = os.path.join(directory, _KEY_FILE_NAME)
    try:
        with open(path, "rb") as handle:
            key = base64.b64decode(handle.read().strip())
        if len(key) == 32:
            _key_cache[directory] = key
            return key
    except FileNotFoundError:
        pass
    except Exception:
        pass                  # ключ повреждён — пересоздаём заново
    key = os.urandom(32)
    try:
        os.makedirs(directory, exist_ok=True)
        if os.name == "posix":
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(base64.b64encode(key))
        else:
            tmp = path + ".tmp"
            with open(tmp, "wb") as handle:
                handle.write(base64.b64encode(key))
            os.replace(tmp, path)
        _key_cache[directory] = key
        return key
    except Exception:
        return None


def _keystream(key, nonce, length):
    """Поток шифрования: SHA-256 в режиме счётчика (аналог режима CTR)."""
    out = bytearray()
    counter = 0
    while len(out) < length:
        out += hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        counter += 1
    return bytes(out[:length])


def _key_protect(text):
    """Шифрование ключом из файла: nonce + подпись HMAC + поток SHA-256.

    Возвращается запись 'key:v1:…' либо None, если ключ недоступен.
    """
    key = _secret_key()
    if key is None:
        return None
    nonce = os.urandom(16)
    data = text.encode("utf-8")
    cipher = bytes(a ^ b for a, b in zip(data, _keystream(key, nonce, len(data))))
    tag = hmac.new(key, nonce + cipher, hashlib.sha256).digest()[:16]
    return _KEY_MARK + base64.b64encode(nonce + tag + cipher).decode("ascii")


def _key_unprotect(value):
    """Расшифровка записи 'key:v1:…'; сбой ключа или подписи — пустая строка."""
    try:
        blob = base64.b64decode(value[len(_KEY_MARK):])
    except Exception:
        return ""
    if len(blob) <= 32:
        return ""
    nonce, tag, cipher = blob[:16], blob[16:32], blob[32:]
    key = _secret_key()
    if key is None:
        return ""
    expected = hmac.new(key, nonce + cipher, hashlib.sha256).digest()[:16]
    if not hmac.compare_digest(tag, expected):
        return ""
    data = bytes(a ^ b for a, b in zip(cipher,
                                        _keystream(key, nonce, len(cipher))))
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return ""


def secret_is_protected(value):
    """True — запись уже зашифрована (dpapi: или key:), пароля в ней не видно."""
    return bool(value) and (value.startswith(_DPAPI_MARK)
                            or value.startswith(_KEY_MARK))


def protect_secret(text):
    """Спрятать строку: в Windows — шифрование системы (DPAPI),
    во всех остальных случаях и при сбое DPAPI — шифрование
    ключом из файла .napominalka.key рядом с настройками.

    Открытый текст не возвращается никогда: либо 'dpapi:…',
    либо 'key:v1:…'; пустой пароль остаётся пустой строкой.
    """
    text = text or ""
    if not text:
        return ""
    if os.name == "nt":
        protected = _dpapi_protect(text)
        if protected is not None:
            return protected
    protected = _key_protect(text)
    return protected if protected is not None else ""


def _dpapi_protect(text):
    """Шифрование системы Windows (DPAPI); None — не сработало."""
    try:
        import ctypes
        from ctypes import wintypes

        class _Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_byte))]

        raw = text.encode("utf-16-le") + b"\x00\x00"
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = _Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
        blob_out = _Blob()
        crypt32 = ctypes.windll.crypt32
        crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.c_void_p,
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(_Blob)]
        crypt32.CryptProtectData.restype = wintypes.BOOL
        if not crypt32.CryptProtectData(ctypes.byref(blob_in), "Napominalka",
                                        None, None, None, 0,
                                        ctypes.byref(blob_out)):
            raise OSError("CryptProtectData вернула ошибку")
        data = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(blob_out.pbData))
        return _DPAPI_MARK + base64.b64encode(data).decode("ascii")
    except Exception:
        return None


def _dpapi_unprotect(value):
    """Расшифровка записи DPAPI (Windows); None — не сработало."""
    try:
        import ctypes
        from ctypes import wintypes

        class _Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_byte))]

        raw = base64.b64decode(value[len(_DPAPI_MARK):])
        buf = ctypes.create_string_buffer(raw, len(raw))
        blob_in = _Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
        blob_out = _Blob()
        desc = wintypes.LPWSTR()
        crypt32 = ctypes.windll.crypt32
        crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_Blob), ctypes.POINTER(wintypes.LPWSTR),
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(_Blob)]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL
        if not crypt32.CryptUnprotectData(ctypes.byref(blob_in), ctypes.byref(desc),
                                          None, None, None, 0,
                                          ctypes.byref(blob_out)):
            raise OSError("CryptUnprotectData вернула ошибку")
        out = ctypes.wstring_at(blob_out.pbData, blob_out.cbData // 2)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(blob_out.pbData))
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(desc))
        return out.rstrip("\x00")
    except Exception:
        return None


def unprotect_secret(value):
    """Восстановить строку, спрятанную protect_secret.

    Старые записи — «plain:…» и пароль вовсе без метки — читаются
    как есть: так перенос старых настроек на шифрование проходит
    без повторного ввода пароля. Зашифрованную запись без ключа
    (или с испорченной подписью) расшифровать нельзя — возвращается
    пустая строка.
    """
    if not value:
        return ""
    if value.startswith(_DPAPI_MARK):
        if os.name != "nt":
            return ""
        out = _dpapi_unprotect(value)
        return out if out is not None else ""
    if value.startswith(_KEY_MARK):
        return _key_unprotect(value)
    if value.startswith(_PLAIN_MARK):
        return value[len(_PLAIN_MARK):]
    return value
