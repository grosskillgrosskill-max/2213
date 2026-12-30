# -*- coding: utf-8 -*-
"""Расчёт времени напоминаний по кнопкам-меткам."""
import datetime as _dt
import time

import util

# Сутки — шаг ежедневных повторов задач-сроков («В течении», «Период»)
DAY_SEC = 24 * 60 * 60

# Быстрые метки напоминания: «30 мин», «2 часа» и «Завтра».
# «Завтра» — РОВНО 24 ЧАСА с момента нажатия (создания задачи или
# переноса напоминания): не «в девять утра», а через сутки час в час —
# перенесли в 18:10, напомним завтра в 18:10.
CHIP_DELTAS = {
    "30m": 30 * 60,
    "2h": 2 * 60 * 60,
}
TOMORROW_SEC = DAY_SEC        # «Завтра» = ровно +24 часа

# «В течении: N дней» — сколько дней можно указать
WITHIN_DAYS_MIN, WITHIN_DAYS_MAX = 1, 99


def chip_remind_at(key, now=None):
    """Момент напоминания для выбранной метки времени.

    Метки «30 мин» и «2 часа» — честный отсчёт от текущего момента.
    «Завтра» — ровно 24 часа с этого же момента (а не следующий день
    в девять утра): перенесли вечером — напомнит завтра тем же вечером.
    Числовой ключ — уже готовая метка времени: её выбрал календарь
    «Периода» или подсчитал счётчик дней «В течении».
    """
    now = time.time() if now is None else now
    if isinstance(key, (int, float)) and not isinstance(key, bool):
        return float(key)
    if key in CHIP_DELTAS:
        return now + CHIP_DELTAS[key]
    if key == "tomorrow":
        return now + TOMORROW_SEC
    raise ValueError("Неизвестная метка времени: {0}".format(key))


def _wall_now(now):
    """«Стенное» сейчас по поясу показа — datetime с зоной UTC."""
    zone = util.display_zone_min() * 60
    return _dt.datetime.fromtimestamp(now + zone, _dt.timezone.utc)


def _wall_day_end(date):
    """Конец стенного дня (23:59:59) в метке времени по поясу показа."""
    moment = _dt.datetime(date.year, date.month, date.day,
                          23, 59, 59, tzinfo=_dt.timezone.utc)
    return moment.timestamp() - util.display_zone_min() * 60


def period_remind_at(stamp, now=None):
    """Метка, выбранная в календаре «Периода»: дата и время в один момент.

    stamp — «стенное» время по поясу показа (datetime без зоны —
    как его видит сотрудник на своих часах); переводится в метку
    времени через действующий пояс. Прошедшие моменты подтягиваются
    к текущему: дата в прошлом не должна уводить напоминание «в минус».
    """
    now = time.time() if now is None else now
    zone = util.display_zone_min() * 60
    moment = _dt.datetime(stamp.year, stamp.month, stamp.day,
                          stamp.hour, stamp.minute,
                          tzinfo=_dt.timezone.utc)
    ts = moment.timestamp() - zone
    if ts < now:
        ts = now
    return ts


def period_range_remind_at(start_stamp, end_date, now=None):
    """Период «С … ПО …»: две даты календаря превращаются в метки.

    start_stamp — «стенное» дата-и-время НАЧАЛА периода (первый день
    с выбранным временем напоминания); end_date — дата КОНЦА периода
    (последний день включительно, до 23:59:59). Порядок щелчков в
    календаре не важен: началом всегда становится меньшая дата —
    панель передает сюда уже упорядоченную пару.

    Прошедшее начало больше НЕ подтягивается к «сейчас»: задача,
    заведённая «на сегодня» уже после назначенного часа, не может
    всплыть уведомлением в ту же секунду — первое упоминание
    переносится на ЗАВТРА в то же время. Пока период идёт, задача
    напоминает каждый день в выбранное время до конца периода
    включительно.
    """
    now = time.time() if now is None else now
    zone = util.display_zone_min() * 60
    moment = _dt.datetime(start_stamp.year, start_stamp.month,
                          start_stamp.day, start_stamp.hour,
                          start_stamp.minute,
                          tzinfo=_dt.timezone.utc)
    ts = moment.timestamp() - zone
    if ts < now:
        # время уже прошло: первое упоминание — завтра в то же время,
        # а не «сейчас»: день в день до конца периода включительно
        late = (now - ts) / DAY_SEC
        ts += DAY_SEC * (int(late) + 1)
    end_moment = _dt.datetime(end_date.year, end_date.month, end_date.day,
                              23, 59, 59, tzinfo=_dt.timezone.utc)
    end_ts = end_moment.timestamp() - zone
    if end_ts < ts:
        end_ts = ts
    return ts, end_ts


def within_days_span(days, now=None):
    """«В течении: N дней» — (первое упоминание, конец срока).

    Первое упоминание — ЗАВТРА, час в час от момента заведения:
    в день создания задача только записана, и напоминание о ней
    в ту же секунду не нужно. Срок — это N дней упоминаний: завтра,
    послезавтра и так далее, каждый день в то же время, до последнего
    дня (сегодня + N дней) ВКЛЮЧИТЕЛЬНО. «В течении 6 дней» — шесть
    напоминаний подряд, первое — завтра, последнее — в день конца
    срока. Некорректный ввод трактуется как один день — лучше
    напомнить раньше, чем никогда.
    """
    now = time.time() if now is None else now
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 1
    days = max(WITHIN_DAYS_MIN, min(WITHIN_DAYS_MAX, days))
    first = now + TOMORROW_SEC
    end_ts = _wall_day_end(_wall_now(now).date()
                           + _dt.timedelta(days=days))
    if end_ts < first:
        end_ts = first
    return first, end_ts


def next_span_remind_at(remind_at, period_end, now=None):
    """Следующее ежедневное упоминание задачи-срока или None.

    Сработавшее упоминание переставляется на сутки вперёд — и так
    до тех пор, пока не наступит будущее (компьютер мог стоять
    выключенным несколько дней — пропущенные дни проскакиваются
    одним шагом). Вернулось время в пределах срока — упоминание
    будет; срок закончился — None: больше не напоминаем, задача
    остаётся активной и после конца срока честно считается
    просроченной.
    """
    now = time.time() if now is None else now
    if remind_at is None or period_end is None:
        return None
    nxt = float(remind_at)
    while nxt <= now:
        nxt += DAY_SEC
    return nxt if nxt <= float(period_end) else None


# --- «Периодичность»: напоминание каждую неделю или каждый месяц ---
# Якорь периодичности — выбранный в календаре первый день со своим
# временем (recur_at у задачи). Он НИКОГДА не меняется: день недели,
# время и положение в месяце всегда читаются с него, а remind_at
# задачи просто едет по расписанию — от сработавшего напоминания
# к следующему. Часовой пояс берётся действующий на момент расчёта —
# как у всего остального времени в программе

RECUR_KINDS = ("week", "month")


def _wall_moment(ts):
    """Стенный момент метки по поясу показа — datetime с зоной UTC."""
    zone = util.display_zone_min() * 60
    return _dt.datetime.fromtimestamp(float(ts) + zone, _dt.timezone.utc)


def _wall_to_ts(moment):
    """Стенный datetime (UTC-зона) — обратно в метку времени."""
    return moment.timestamp() - util.display_zone_min() * 60


def wall_to_stamp(moment):
    """Стенное время (datetime с зоной UTC) — в метку по поясу показа.

    Публичный помощник для календаря «Периодичности»: выбранный день
    и час становятся якорем расписания — без подтягивания к «сейчас».
    """
    return _wall_to_ts(moment)


def wall_day_of(ts):
    """Число месяца стенной даты метки — по поясу показа.

    Нужно предупреждению про февраль: дни 29–31 не существуют в
    каждом месяце, и пользователь обязан знать это до выбора.
    """
    return _wall_moment(ts).day


def recur_weekly_next(anchor_ts, after_ts=None):
    """Следующее недельное напоминание: тот же день недели, то же время.

    Вторник, выбранный в календаре, напоминает каждый вторник — час
    в час, неделю за неделей, без конца: «Периодичность» живёт, пока
    пользователь не завершит задачу красным кружком. Компьютер
    стоял выключенным две недели — пропущенные недели проскакиваются
    одним шагом.
    """
    after = time.time() if after_ts is None else float(after_ts)
    anchor = _wall_moment(anchor_ts)
    day = anchor.date() + _dt.timedelta(days=7)
    while True:
        moment = _dt.datetime(day.year, day.month, day.day,
                              anchor.hour, anchor.minute,
                              tzinfo=_dt.timezone.utc)
        ts = _wall_to_ts(moment)
        if ts > after:
            return ts
        day += _dt.timedelta(days=7)


def recur_monthly_next(anchor_ts, after_ts=None):
    """Следующее месячное напоминание: тот же день недели той же недели.

    Правило — «вторник второй недели»: выбранные 14-е, выпавшие на
    второй вторник, напоминают каждый ВТОРОЙ ВТОРНИК месяца. Дни
    1–28 образуют порядковый номер 1–4, который есть в любом месяце,
    — расписание никогда не сбивается.

    Дни 29–31 выбиваются из этого правила: порядкового номера «5»
    нет в каждом месяце. Для них честное обещание из предупреждения:
    то же ЧИСЛО месяца, прижатое к его длине — 31-е в феврале
    превращается в 28-е (29-е в високосный год), в 30-дневных месяцах —
    в 30-е.
    """
    after = time.time() if after_ts is None else float(after_ts)
    anchor = _wall_moment(anchor_ts)
    if anchor.day <= 28:
        nth = (anchor.day - 1) // 7 + 1        # 1..4 — есть всегда
        target_wd = anchor.weekday()           # Mon=0 .. Sun=6
        clamp_day = None
    else:
        nth = None
        target_wd = None
        clamp_day = anchor.day                 # 29..31
    year, month = anchor.year, anchor.month
    while True:
        if nth is not None:
            first_wd = _dt.date(year, month, 1).weekday()
            day = 1 + (target_wd - first_wd) % 7 + 7 * (nth - 1)
        else:
            day = min(clamp_day, _cal_monthrange(year, month))
        moment = _dt.datetime(year, month, day, anchor.hour, anchor.minute,
                              tzinfo=_dt.timezone.utc)
        ts = _wall_to_ts(moment)
        if ts > after:
            return ts
        month += 1
        if month > 12:
            month = 1
            year += 1


def _cal_monthrange(year, month):
    """Число дней месяца — без зависимости от модуля calendar."""
    if month == 12:
        return (_dt.date(year + 1, 1, 1) - _dt.date(year, 12, 1)).days
    return (_dt.date(year, month + 1, 1) - _dt.date(year, month, 1)).days


def next_recur_remind_at(kind, anchor_ts, after_ts=None):
    """Следующее напоминание по периодичности (week | month)."""
    if kind == "week":
        return recur_weekly_next(anchor_ts, after_ts)
    if kind == "month":
        return recur_monthly_next(anchor_ts, after_ts)
    raise ValueError("Неизвестная периодичность: {0}".format(kind))


def recur_first_remind_at(kind, anchor_ts, now=None):
    """Первое напоминание периодичности: выбранный день и час.

    День выбран в будущем — напоминание придёт ровно в него. Выбранное
    время уже прошло — напоминание уходит на следующий срок: задача,
    заведённая во вторник на вторник 10:00 после полудня, напомнит
    в СЛЕДУЮЩИЙ вторник, не молча и не «сейчас».
    """
    now = time.time() if now is None else now
    ts = float(anchor_ts)
    if ts > now:
        return ts
    return next_recur_remind_at(kind, anchor_ts, now)


def recur_when_label(kind, anchor_ts):
    """Человекочитаемое расписание: «вторник, 14:30» или «среда 2-й
    недели, 14:30» / «31-е число, 14:30».

    Неделя говорит днём недели и временем. Месяц честно показывает
    правило повтора: «тот же день недели той же недели» («среда 2-й
    недели») для дней 1–28 или прижатое число для дней 29–31 — то
    самое, о котором предупреждает окно про февраль.
    """
    import texts
    anchor = _wall_moment(anchor_ts)
    hm = "{0:02d}:{1:02d}".format(anchor.hour, anchor.minute)
    weekday = texts.WEEKDAYS_FULL[anchor.weekday()]
    if kind == "week":
        return "{0}, {1}".format(weekday, hm)
    if anchor.day <= 28:
        ordinal = texts.RECUR_ORDINALS[(anchor.day - 1) // 7]
        return texts.RECUR_MONTH_NTH_LABEL.format(weekday=weekday,
                                                  ordinal=ordinal, hm=hm)
    return texts.RECUR_MONTH_DAY_LABEL.format(day=anchor.day, hm=hm)
