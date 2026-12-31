# -*- coding: utf-8 -*-
"""Диагностика почтового ящика: полный отчёт вместо догадок.

Корпоративная VK Почта бывает устроена нестандартно: свой кластер,
свои адреса, свои порты, вход по SSO. Общие настройки «из интернета»
тут могут не работать, а служебные заголовки письма подсказывают
неверные порты (число вроде 56874 из строки Received — это исходящий
порт компьютера-отправителя, он меняется от письма к письму и портом
сервера не является). Поэтому вместо угадывания программа проводит
настоящую разведку и пишет каждый шаг в отчёт:

  ШАГ 1  порт из настроек — отвечает ли кто-нибудь по этому адресу;
  ШАГ 2  стандартные порты IMAP (993 — SSL, 143 — STARTTLS) на том же
         сервере: вдруг адрес верный, а порт — нет;
  ШАГ 3  поиск IMAP-сервера по имени домена из логина и адреса
         календаря: перебираются типовые имена imap.…, mail.…,
         webmail.…, mx.…;
  ШАГ 4  служебные записи DNS (SRV _imaps._tcp, SRV _autodiscover._tcp,
         MX) — так почтовые клиенты находят сервер сами;
  ШАГ 5  разговор с найденным сервером: приветствие (по нему видно
         ПО сервера), список возможностей (какие способы входа
         разрешены), попытка входа, список папок с точными именами,
         выбор папки приглашений и подсчёт писем-приглашений.

Отчёт показывается в окне и пишется в журнал работы; кнопка «Скопировать
отчёт» кладёт его в буфер обмена — целиком, чтобы ничего не потерять.
Пароль в отчёт не попадает никогда: он передаётся только почтовому
серверу. Все шаги подстрахованы: сбой одного не останавливает остальные.
"""
import imaplib
import socket
import ssl
import time

import mailfetch
import texts
import util

PROBE_TIMEOUT = 8              # порт из настроек ждём щедро
CANDIDATE_TIMEOUT = 3          # перебор кандидатов — пошустрее
GREETING_TIMEOUT = 6           # сколько ждать первую строку сервера
TALK_TIMEOUT = 20              # полный разговор (вход, папки)
MAX_CANDIDATES = 8             # чтобы разведка не затягивалась
DNS_COMMAND_TIMEOUT = 6        # nslookup не должен зависнуть
SAMPLE_LETTERS = 3             # сколько новейших писем разобрать в отчёте

# имена типовых почтовых серверов: сначала частые, затем редкие
PRIMARY_PREFIXES = ("imap", "mail")
EXTRA_PREFIXES = ("webmail", "mx")


class _DiagError(Exception):
    """Внутренняя ошибка шага: текст уже уйдёт в отчёт."""


def _clean_host(host):
    """Адрес без схемы и пути: «https://x.y.ru/» -> «x.y.ru»."""
    text = (host or "").strip()
    for prefix in ("https://", "http://", "imaps://", "imap://",
                   "ssl://", "webcal://"):
        if text.lower().startswith(prefix):
            text = text[len(prefix):]
    text = text.split("/")[0].strip()
    return text


def _domain_of(text):
    """Домен из «user@domen.ru» или хост-имени; '' — если не узнать.

    IP-адрес доменом не считается: выдумывать «imap.10.0.0.5» нельзя.
    """
    text = _clean_host(text)
    if not text:
        return ""
    if "@" in text:
        domain = text.rsplit("@", 1)[1]
    else:
        domain = text
    domain = domain.strip().strip(".").lower()
    if "." not in domain:
        return ""
    if all(part.isdigit() for part in domain.split(".")):
        return ""          # IPv4-адрес, а не имя
    return domain


def candidate_hosts(host, login="", calendar_url=""):
    """Адреса-кандидаты IMAP: указанный сервер плюс типовые имена
    по домену логина и соседям кластера.

    Порядок — от вероятных к редким: imap и mail по домену логина,
    затем соседи хоста и адреса календаря (calendarx.… -> imap.…,
    smtp.… -> imap.… — так адреса устроены в корпоративных
    кластерах) и лишь под конец webmail и mx. Так разведка находит
    сервер за пару шагов и не растягивается на десятки адресов.
    """
    out = []
    seen = set()

    def add(item):
        item = _clean_host(item)
        if item and item not in seen:
            seen.add(item)
            out.append(item)

    add(host)
    login_domain = _domain_of(login)
    if login_domain:
        for prefix in PRIMARY_PREFIXES:
            add("{0}.{1}".format(prefix, login_domain))
    # хост-имена отдают соседей: первая метка меняется на imap и mail
    for hostname in (host, calendar_url):
        name = _clean_host(hostname)
        if _domain_of(name):
            rest = name.split(".", 1)[1]
            for prefix in PRIMARY_PREFIXES:
                add("{0}.{1}".format(prefix, rest))
    if login_domain:
        for prefix in EXTRA_PREFIXES:
            add("{0}.{1}".format(prefix, login_domain))
    return out[:MAX_CANDIDATES]


def dns_domains(login="", calendar_url="", host=""):
    """Домены для служебных записей DNS: домен логина и родительские
    домены адреса календаря и сервера (не больше двух)."""
    out = []

    def add_domain(item):
        if item and item not in out:
            out.append(item)

    add_domain(_domain_of(login))
    for source in (calendar_url, host):
        domain = _domain_of(source)
        if not domain:
            continue
        head, _sep, tail = domain.partition(".")
        parent = tail if "." in tail else domain
        add_domain(parent)
    return out[:2]


def port_candidates(configured_port):
    """Порты для проверки: указанный первым, затем стандартные."""
    out = []
    for port in (configured_port, 993, 143):
        if port and port not in out:
            out.append(int(port))
    return out


def probe_tcp(host, port, timeout=PROBE_TIMEOUT):
    """Одно подключение. Возвращает (удалось_ли, текст_приветствия_или_ошибки)."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(GREETING_TIMEOUT)
            try:
                data = sock.recv(512)
            except socket.timeout:
                return True, ""       # порт открыт, но сервер молчит
            return True, data.decode("utf-8", "replace").strip()
    except OSError as error:
        return False, "нет связи: {0}".format(error)


def resolve_addresses(host):
    """IP-адреса имени (или пусто, если имя не разрешается)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception:
        return []
    out = []
    for info in infos:
        address = info[4][0]
        if address not in out:
            out.append(address)
    return out


def run_command(command):
    """Строки вывода системной команды; пусто — если выполнить нельзя."""
    import subprocess
    try:
        result = subprocess.run(command, capture_output=True,
                                timeout=DNS_COMMAND_TIMEOUT)
    except Exception:
        return []
    raw = result.stdout or b""
    text = raw.decode("utf-8", "replace")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _dns_queries(domain):
    """Команды nslookup: SRV-записи почты и Exchange, затем MX."""
    return (["nslookup", "-type=SRV", "_imaps._tcp." + domain],
            ["nslookup", "-type=SRV", "_autodiscover._tcp." + domain],
            ["nslookup", "-type=MX", domain])


def _connect_imap(host, port, say, timeout=TALK_TIMEOUT):
    """Соединение IMAP по найденному адресу; приветствие — в отчёт."""
    if port == 143:
        imap = imaplib.IMAP4(host, port, timeout=timeout)
        try:
            imap.starttls()
            say(texts.DIAG_STARTTLS_OK)
        except ssl.SSLCertVerificationError:
            imap.shutdown()
            imap = imaplib.IMAP4(host, port, timeout=timeout)
            imap.starttls(ssl_context=ssl._create_unverified_context())
            say(texts.DIAG_SSL_SKIP)
    else:
        try:
            imap = imaplib.IMAP4_SSL(host, port, timeout=timeout)
        except ssl.SSLCertVerificationError:
            say(texts.DIAG_SSL_SKIP)
            imap = imaplib.IMAP4_SSL(
                host, port, timeout=timeout,
                ssl_context=ssl._create_unverified_context())
    greeting = (imap.welcome or b"").decode("utf-8", "replace").strip()
    say(texts.DIAG_GREETING.format(greeting=greeting))
    return imap


def _say_capabilities(imap, say):
    try:
        _typ, data = imap.capability()
    except Exception as error:
        say("Список возможностей не получен: {0}".format(error))
        return
    text = b" ".join(item for item in data
                     if isinstance(item, bytes)).decode("utf-8", "replace")
    say("Возможности сервера: {0}".format(text.strip()))
    lowered = text.lower()
    if "logindisabled" in lowered:
        say(texts.DIAG_LOGIN_DISABLED)
    if "auth=xoauth2" in lowered or "auth=oauthbearer" in lowered:
        say(texts.DIAG_OAUTH_ONLY)


def _say_login(imap, login, password, say):
    """Попытка входа; True — сервер принял логин и пароль."""
    try:
        imap.login(login, password)
    except Exception as error:
        say(texts.DIAG_LOGIN_FAIL.format(error=error))
        return False
    say(texts.DIAG_LOGIN_OK)
    return True


def _say_folders(imap, folder, say):
    """Папки с точными именами и выбор папки приглашений."""
    try:
        folders = mailfetch.list_folders(imap)
    except Exception as error:
        say("Список папок не получен: {0}".format(error))
        return None
    names = [name for name, _delim in folders]
    if not names:
        say("Сервер не показал ни одной папки.")
        return None
    say(texts.DIAG_FOLDERS.format(
        count=len(names),
        names=", ".join(names[:20]) + ("…" if len(names) > 20 else "")))
    picked = mailfetch.pick_folder(folders, folder)
    if picked is None:
        say(texts.DIAG_NO_FOLDER_PICKED)
        return None
    say(texts.DIAG_FOLDER_PICKED.format(folder=picked))
    try:
        _typ, data = imap.select(mailfetch._quote(picked))
        count = data[0].decode("ascii", "replace") if data and \
            isinstance(data[0], bytes) else "?"
        say(texts.DIAG_FOLDER_COUNT.format(folder=picked, count=count))
    except Exception as error:
        say("Папку «{0}» открыть не удалось: {1}".format(picked, error))
    return picked


def _say_sample(imap, say):
    """Новейшие письма: сколько из них содержат приглашения-календари."""
    try:
        _typ, data = imap.uid("SEARCH", "ALL")
        line = data[0] if data else b""
        if isinstance(line, bytes):
            line = line.decode("ascii", "replace")
        uids = [int(token) for token in str(line).split() if token.isdigit()]
    except Exception as error:
        say("Поиск писем не удался: {0}".format(error))
        return
    if not uids:
        say("Папка приглашений пуста — писем нет.")
        return
    newest = uids[-SAMPLE_LETTERS:]
    invitations = 0
    for uid in newest:
        raw = mailfetch._fetch_raw(imap, uid)
        if raw and mailfetch.extract_calendar_parts(raw):
            invitations += 1
    say(texts.DIAG_SAMPLE.format(
        count=len(newest), invitations=invitations))


def run(host, login, password, folder, emit=None, calendar_url="",
        probe=None, resolver=None, sheller=None, connect=None):
    """Полная разведка. emit получает строки по мере появления;
    возвращается список строк отчёта целиком.

    probe, resolver, sheller и connect заменяются в тестах; в бою это
    настоящий сокет, DNS, nslookup и imaplib.
    """
    probe = probe or probe_tcp
    resolver = resolver or resolve_addresses
    sheller = sheller or run_command
    connect = connect or _connect_imap
    lines = []

    def say(line=""):
        lines.append(line)
        if emit is not None:
            try:
                emit(line)
            except Exception:
                pass

    host = _clean_host(host)
    clean_host, configured_port = mailfetch._split_host_port(host or "")
    login = (login or "").strip()
    folder = (folder or "").strip()
    say(texts.DIAG_HEADER.format(when=util.zone_stamp("%d.%m.%Y %H:%M"),
                                 build=texts.APP_BUILD))
    say(texts.DIAG_INPUT.format(
        host="{0}:{1}".format(clean_host, configured_port) if clean_host
        else "—",
        login=login or "—", folder=folder or "«Встречи», поиск сам"))
    say(texts.DIAG_PASSWORD_HIDDEN)

    imap_endpoint = None        # (host, port) с доказанным IMAP-ответом

    # --- ШАГ 1-2: указанный сервер и стандартные порты ---
    if clean_host:
        say("")
        say(texts.DIAG_STEP_HOST)
        addresses = resolver(clean_host)
        if addresses:
            say(texts.DIAG_RESOLVED.format(host=clean_host,
                                           addresses=", ".join(addresses)))
        else:
            say(texts.DIAG_NOT_RESOLVED.format(host=clean_host))
        for port in port_candidates(configured_port):
            ok, text = probe(clean_host, port, PROBE_TIMEOUT)
            label = "{0}:{1}".format(clean_host, port)
            if ok and text.upper().startswith("* OK"):
                say(texts.DIAG_PORT_IMAP.format(point=label, greeting=text))
                if imap_endpoint is None:
                    imap_endpoint = (clean_host, port)
            elif ok:
                say(texts.DIAG_PORT_OPEN.format(
                    point=label, answer=text or "порт открыт, ответа нет"))
            else:
                say(texts.DIAG_PORT_CLOSED.format(point=label, error=text))
            if port == configured_port and not ok and \
                    configured_port not in (993, 143):
                say(texts.DIAG_PORT_ADVICE)
    else:
        say("")
        say(texts.DIAG_NO_HOST)

    # --- ШАГ 3: кандидаты по доменам ---
    candidates = [item for item in
                  candidate_hosts(host, login, calendar_url)
                  if item != clean_host]
    if candidates:
        say("")
        say(texts.DIAG_STEP_CANDIDATES)
        for candidate in candidates:
            if imap_endpoint is not None:
                break           # сервер уже найден — дальше не нужно
            for port in (993, 143):
                ok, text = probe(candidate, port, CANDIDATE_TIMEOUT)
                label = "{0}:{1}".format(candidate, port)
                if ok and text.upper().startswith("* OK"):
                    say(texts.DIAG_PORT_IMAP.format(point=label,
                                                    greeting=text))
                    imap_endpoint = (candidate, port)
                    break
                elif ok:
                    say(texts.DIAG_PORT_OPEN.format(
                        point=label,
                        answer=text or "порт открыт, ответа нет"))
                # молчащий закрытый порт кандидата не засоряет отчёт:
                # важны только живые ответы

    # --- ШАГ 4: служебные записи DNS ---
    domains = dns_domains(login, calendar_url, host)
    if domains:
        say("")
        say(texts.DIAG_STEP_DNS)
        for domain in domains[:2]:
            say(texts.DIAG_DNS_DOMAIN.format(domain=domain))
            answered = 0
            for command in _dns_queries(domain):
                for line in sheller(command)[:8]:
                    answered += 1
                    say("  {0}".format(line))
            if not answered:
                say("  {0}".format(texts.DIAG_DNS_EMPTY))

    # --- ШАГ 5: разговор с сервером ---
    say("")
    if imap_endpoint is None:
        say(texts.DIAG_STEP_TALK)
        say(texts.DIAG_NO_IMAP)
        say(texts.DIAG_NO_IMAP_HELP)
    else:
        say(texts.DIAG_STEP_TALK_AT.format(
            point="{0}:{1}".format(*imap_endpoint)))
        logged = False
        try:
            imap = connect(imap_endpoint[0], imap_endpoint[1], say)
        except Exception:
            imap = None
        if imap is not None:
            try:
                _say_capabilities(imap, say)
                if login:
                    logged = _say_login(imap, login, password, say)
                else:
                    say(texts.DIAG_NO_LOGIN)
                if logged:
                    picked = _say_folders(imap, folder, say)
                    if picked is not None:
                        _say_sample(imap, say)
            finally:
                try:
                    imap.logout()
                except Exception:
                    pass

    # --- итог ---
    say("")
    say(texts.DIAG_SUMMARY_TITLE)
    if imap_endpoint is None:
        say(texts.DIAG_TOTAL_NO_SERVER)
    elif not login:
        say(texts.DIAG_TOTAL_NO_LOGIN)
    elif not logged:
        say(texts.DIAG_TOTAL_BAD_LOGIN)
    else:
        say(texts.DIAG_TOTAL_OK)
    say(texts.DIAG_TOTAL_COPY)
    return lines
