# -*- coding: utf-8 -*-
"""Почтовый ящик вместо календаря: приглашения по протоколу IMAP.

Когда корпоративная политика закрывает все календарные каналы — CalDAV,
«Публикацию календаря» OWA, — письма-приглашения всё равно приходят
в почтовый ящик: во «Встречи», «Входящие» или папку, куда их собирает
правило фильтрации. Почта говорит по стандартному протоколу IMAP:
сервер, логин и пароль от входа в веб-почту, никаких ссылок из
браузера и секретных адресов.

Как это работает. Раз в N минут (общий таймер синхронизации) программа
подключается к серверу, находит папку — по имени из настроек или сама
(«Встречи», «Meetings», «Приглашения») — и разбирает только новые
письма: помнит UID последнего обработанного, а UIDVALIDITY (метка
«папка та же») страхует от пересозданной папки. В каждом письме
ищутся части iCalendar — вложенные файлы .ics и text/calendar —
и из них берётся то же, что из любого .ics: название, время, повторы
(RRULE). События почты — снимок папки, как календарь — снимок
сервера: обновлённое приглашение заменяет время встречи, отменённое
(STATUS:CANCELLED) — убирает её совсем.

Свежесть минутная: новое приглашение попадает в расписание, как
только приходит письмо. Если сервер не пускает IMAP (и такое
корпоративное ограничение бывает), об этом честно скажет статус
кнопки «Проверить и синхронизировать».

Сеть работает в потоке синхронизации (vkmail); пароль передаётся
только почтовому серверу, в Windows хранится зашифрованным (DPAPI).
Имена папок IMAP записываются в модифицированном UTF-7 — читать
и писать их умеет кодек, встроенный сюда.
"""
import base64
import binascii
import email
import imaplib
import re
import ssl

import texts

SOURCE = "mail"          # метка событий почты в кэше вкладки «Календарь»
PORT_SSL = 993           # IMAP поверх SSL — стандартный порт
PORT_STARTTLS = 143      # IMAP с STARTTLS — второй порт VK Почты
TIMEOUT_SEC = 30
FIRST_SYNC_LIMIT = 400   # сколько новейших писем разобрать при первом опросе

# где вероятнее всего живут приглашения; порядок — приоритет поиска
FOLDER_HINTS = ("встречи", "meetings", "meeting", "приглашения",
                "invites", "invitations", "invite")


class MailError(Exception):
    """Понятная человеку ошибка опроса почты."""

    def __init__(self, message, fatal=False):
        super().__init__(message)
        self.fatal = fatal      # True — настройкой не поправить


# --- модифицированный UTF-7 (RFC 3501, раздел 5.1.3) ---

def _utf7_encode(name):
    """Юникодное имя папки -> «&B…-» для протокола.

    Печатные ASCII идут как есть, «&» — как «&-», остальные собираются
    в группы: UTF-16BE -> base64 без набивки «=», где «/» заменён
    запятой.
    """
    out = []
    run = []       # накапливающиеся не-ASCII символы

    def flush():
        if run:
            data = "".join(run).encode("utf-16-be")
            encoded = base64.b64encode(data).decode("ascii")
            out.append("&" + encoded.rstrip("=").replace("/", ",") + "-")
            del run[:]

    for char in name:
        code = ord(char)
        if 0x20 <= code <= 0x7e:
            flush()
            out.append("&-" if char == "&" else char)
        else:
            run.append(char)
    flush()
    return "".join(out)


def _utf7_decode(text):
    """«&B…-» -> юникодное имя; неразгаданные куски — как есть."""
    out = []
    index = 0
    total = len(text)
    while index < total:
        char = text[index]
        if char != "&":
            out.append(char)
            index += 1
            continue
        end = text.find("-", index)
        if end < 0:                      # обрыв без «-» — остаток как есть
            out.append(text[index:])
            break
        chunk = text[index + 1:end]
        if not chunk:                    # «&-» — просто амперсанд
            out.append("&")
        else:
            padded = chunk.replace(",", "/")
            padded += "=" * ((4 - len(padded) % 4) % 4)
            try:
                data = base64.b64decode(padded)
                out.append(data.decode("utf-16-be", "ignore"))
            except (binascii.Error, ValueError):
                out.append(text[index:end + 1])   # не base64 — как есть
        index = end + 1
    return "".join(out)


# --- разбор ответов сервера ---

_LIST_LINE = re.compile(
    r'^\([^)]*\)\s+(?:"([^"]*)"|(\S+))\s+(?:"(.*)"|(.+?))\s*$')


def _parse_list_line(line):
    """(разделитель, имя папки) из строки LIST — или (None, None).

    Строки выглядят так: (\\HasNoChildren) "/" "INBOX" — имя бывает
    и в кавычках, и голым токеном; кириллица приезжает в UTF-7.
    """
    match = _LIST_LINE.match(line)
    if not match:
        return None, None
    delim = match.group(1) if match.group(1) is not None else match.group(2)
    name = match.group(3) if match.group(3) is not None else match.group(4)
    if name is None:
        return None, None
    return delim, _utf7_decode(name)


def list_folders(imap):
    """Папки почты: [(имя, разделитель)] юникодными строками."""
    try:
        typ, data = imap.list()
    except Exception as error:
        raise MailError(texts.MAIL_ERR_LIST.format(error=error))
    if typ != "OK" or not data:
        return []
    out = []
    for item in data:
        if not isinstance(item, bytes):
            item = str(item).encode("ascii", "replace")
        line = item.decode("ascii", "replace").strip()
        delim, name = _parse_list_line(line)
        if name:
            out.append((name, delim or "/"))
    return out


def pick_folder(folders, wanted):
    """Папка приглашений: указанная пользователем или найденная сама.

    wanted непусто — точное совпадение (без учёта регистра), затем
    короткое имя: «Встречи» узнает и «INBOX/Встречи»; нет такого
    имени — вернём wanted как есть: пусть сервер сам скажет,
    чего не хватает. wanted пусто — перебираем типовые имена
    по приоритету, включая вложенные («INBOX/Встречи»).
    None — подходящей папки нет.
    """
    wanted = (wanted or "").strip()
    if wanted:
        target = wanted.lower()
        for name, _delim in folders:
            if name.lower() == target:
                return name
        for name, delim in folders:
            segments = [seg.strip().lower()
                        for seg in name.split(delim)]
            if any(seg == target for seg in segments):
                return name
        return wanted
    for hint in FOLDER_HINTS:
        for name, delim in folders:
            segments = [seg.strip().lower() for seg in name.split(delim)]
            if any(seg == hint for seg in segments):
                return name
    return None


def _quote(folder):
    """Имя папки для команды: модифицированный UTF-7 в кавычках.

    imaplib пишет команды одним байтом ascii — кириллица из имени
    должна уйти до него: «Встречи» превращается в «&B…-». Кавычки
    страхуют пробелы, слэши — сам символ разделителя.
    """
    encoded = _utf7_encode(folder)
    escaped = encoded.replace("\\", "\\\\").replace('"', '\\"')
    return '"{0}"'.format(encoded)


def _uidvalidity(imap, folder):
    """Метка «папка та же самая» — UIDVALIDITY; None, если не сказали."""
    try:
        typ, data = imap.status(_quote(folder), "(UIDVALIDITY)")
    except Exception:
        return None
    if typ != "OK" or not data:
        return None
    for item in data:
        line = item.decode("ascii", "replace") \
            if isinstance(item, bytes) else str(item)
        match = re.search(r"UIDVALIDITY\s+(\d+)", line, re.I)
        if match:
            return match.group(1)
    return None


def _search_uids(imap, last_uid):
    """UID писем: все или только пришедшие после last_uid."""
    try:
        if last_uid:
            typ, data = imap.uid("SEARCH", "UID",
                                 "{0}:*".format(last_uid + 1))
        else:
            typ, data = imap.uid("SEARCH", "ALL")
    except Exception as error:
        raise MailError(texts.MAIL_ERR_SEARCH.format(error=error))
    if typ != "OK" or not data:
        raise MailError(texts.MAIL_ERR_SEARCH.format(error=typ))
    line = data[0]
    if isinstance(line, bytes):
        line = line.decode("ascii", "replace")
    return [int(token) for token in str(line).split()
            if token.isdigit()]


def _fetch_raw(imap, uid):
    """Письмо целиком (RFC822) или None, если оно недоступно."""
    try:
        typ, data = imap.uid("FETCH", str(uid), "(RFC822)")
    except Exception:
        return None
    if typ != "OK" or not data:
        return None
    for item in data:
        if isinstance(item, tuple) and len(item) >= 2 \
                and isinstance(item[1], bytes):
            return item[1]
    return None


def _decode_part(payload, charset):
    """Байты письма -> текст; кодировку подбираем по подсказке MIME."""
    for encoding in (charset, "utf-8", "cp1251", "latin-1"):
        if not encoding:
            continue
        try:
            return payload.decode(encoding, "replace")
        except LookupError:
            continue                     # неизвестная кодировка — следующая
    return payload.decode("utf-8", "replace")


def extract_calendar_parts(raw):
    """Тексты iCalendar из письма: вложения .ics и части text/calendar.

    Именно так приходят приглашения: файл «Приглашение.ics» или
    встроенная часть text/calendar (порой в кодировке windows-1251).
    Остальное содержимое письма не трогается.
    """
    if not raw:
        return []
    try:
        message = email.message_from_bytes(raw)
    except Exception:
        return []
    out = []
    for part in message.walk():
        ctype = part.get_content_type().lower()
        filename = (part.get_filename() or "").lower()
        is_calendar = ctype in ("text/calendar", "application/ics",
                                "text/x-vcalendar")
        if not is_calendar and not filename.endswith(".ics"):
            continue
        payload = part.get_payload(decode=True)
        if not payload or b"BEGIN:VCALENDAR" not in payload.upper():
            continue          # это не календарь — обходим молча
        out.append(_decode_part(payload, part.get_content_charset()))
    return out


# --- соединение и опрос ---

def _split_host_port(host, default_port=PORT_SSL):
    """«imaps://mail.corp.ru:993» -> («mail.corp.ru», 993)."""
    text = (host or "").strip()
    for prefix in ("imaps://", "imap://", "ssl://"):
        if text.lower().startswith(prefix):
            text = text[len(prefix):]
    text = text.strip().rstrip("/")
    if not text:
        return "", default_port
    port = default_port
    if ":" in text:
        head, _, tail = text.rpartition(":")
        if head and tail.isdigit():
            text, port = head, int(tail)
    return text, port


def _ssl_connect(host, port, timeout):
    """IMAP поверх SSL (порт 993): проверка сертификата, при неудаче —
    одна повторная попытка без проверки (о чём скажет статус).
    """
    try:
        return imaplib.IMAP4_SSL(host, port, timeout=timeout), False
    except ssl.SSLCertVerificationError:
        context = ssl._create_unverified_context()
        imap = imaplib.IMAP4_SSL(host, port, timeout=timeout,
                                 ssl_context=context)
        return imap, True
    except (OSError, imaplib.IMAP4.error) as error:
        raise MailError(texts.MAIL_ERR_CONNECT.format(
            host=host, error=error))


def _starttls_connect(host, port, timeout):
    """IMAP с поднятием шифра STARTTLS — порт 143, второй из документации
    VK Почты. Сертификат корпоративного сервера порой не проверяется —
    тогда одна повторная попытка без проверки.
    """
    try:
        imap = imaplib.IMAP4(host, port, timeout=timeout)
    except (OSError, imaplib.IMAP4.error) as error:
        raise MailError(texts.MAIL_ERR_CONNECT.format(
            host=host, error=error))
    try:
        imap.starttls()
        return imap, False
    except ssl.SSLCertVerificationError:
        try:
            imap.shutdown()
        except Exception:
            pass
        imap = imaplib.IMAP4(host, port, timeout=timeout)
        imap.starttls(ssl_context=ssl._create_unverified_context())
        return imap, True
    except (OSError, imaplib.IMAP4.error) as error:
        raise MailError(texts.MAIL_ERR_CONNECT.format(
            host=host, error=error))


def connect(host, login, password, timeout=TIMEOUT_SEC):
    """Соединение IMAP с входом. Возвращает (imap, предупреждение_сертификата).

    Порт 993 (по умолчанию) говорит по SSL, явно указанный 143 —
    по STARTTLS, как предписывает документация VK Почты. Сертификат
    корпоративного сервера порой не проверяется — тогда одна
    повторная попытка без проверки (о чём честно сказано в статусе).
    """
    clean_host, port = _split_host_port(host)
    if not clean_host:
        raise MailError(texts.MAIL_ERR_NO_HOST, fatal=True)
    if not (login or "").strip():
        raise MailError(texts.MAIL_ERR_NO_LOGIN, fatal=True)
    if port == PORT_STARTTLS:
        imap, ssl_warn = _starttls_connect(clean_host, port, timeout)
    else:
        imap, ssl_warn = _ssl_connect(clean_host, port, timeout)
    try:
        imap.login(login, password)
    except imaplib.IMAP4.error as error:
        raise MailError(texts.MAIL_ERR_LOGIN.format(error=error), fatal=True)
    except Exception as error:
        raise MailError(texts.MAIL_ERR_CONNECT.format(
            host=clean_host, error=error))
    return imap, ssl_warn


def fetch_via(imap, folder_wanted, last_uid=0, uidvalidity="",
             limit=FIRST_SYNC_LIMIT):
    """Опрос через готовое соединение. Результат — словарь:

    ics — тексты iCalendar из новых писем; last_uid и uidvalidity —
    где остановились (сохранить в настройках для следующих проверок);
    folder — выбранная папка (для статуса); messages — сколько писем
    разобрано. Первое знакомство с папкой ограничено новейшими
    limit письмами, чтобы многолетний ящик не задерживал старт.
    """
    folders = list_folders(imap)
    picked = pick_folder(folders, folder_wanted)
    if picked is None:
        names = ", ".join(name for name, _d in folders[:12]) or "—"
        raise MailError(texts.MAIL_ERR_NO_FOLDER.format(names=names),
                        fatal=True)
    fresh_validity = _uidvalidity(imap, picked)
    if fresh_validity is not None and \
            str(fresh_validity) != str(uidvalidity or ""):
        last_uid = 0                 # папку пересоздали — начинаем сначала
    try:
        typ, _count = imap.select(_quote(picked))
    except Exception as error:
        raise MailError(texts.MAIL_ERR_SELECT.format(
            folder=picked, error=error), fatal=True)
    if typ != "OK":
        raise MailError(texts.MAIL_ERR_SELECT.format(
            folder=picked, error=typ), fatal=True)
    uids = [uid for uid in _search_uids(imap, last_uid) if uid > last_uid]
    if not last_uid and len(uids) > limit:
        uids = uids[-limit:]
    ics_texts = []
    for uid in uids:
        raw = _fetch_raw(imap, uid)
        if raw is None:
            continue      # недоступное письмо не срывает остальные
        ics_texts.extend(extract_calendar_parts(raw))
    return {"ics": ics_texts,
            "last_uid": max(uids) if uids else last_uid,
            "uidvalidity": (fresh_validity if fresh_validity is not None
                            else str(uidvalidity or "")),
            "folder": picked,
            "messages": len(uids)}


def fetch_meetings(host, login, password, folder="", last_uid=0,
                   uidvalidity="", timeout=TIMEOUT_SEC):
    """Одна вылазка в почту: соединение и опрос. См. fetch_via."""
    imap, ssl_warn = connect(host, login, password, timeout=timeout)
    try:
        result = fetch_via(imap, folder, last_uid, uidvalidity)
    finally:
        try:
            imap.logout()
        except Exception:
            pass
    result["ssl_warn"] = ssl_warn
    return result
