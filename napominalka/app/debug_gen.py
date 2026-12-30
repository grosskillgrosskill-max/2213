# -*- coding: utf-8 -*-
"""Генератор тестовых данных для режима отладки.

Включается тумблером «Отладка» в настройках; после включения над полем
«Наименование задачи» появляется панель генерации. Здесь живёт разбор
периодов «1с / 2м / 5д»: единица — одна из трёх (с — секунда, м — минута,
д — день), число перед ней — любое (от одной секунды до одной недели),
и случайное содержимое:

  * задачи — случайный приоритет и описание из трёх случайных фраз,
    напоминание срабатывает через указанный период;
  * встречи — «несуществующие», стартуют через равные промежутки
    времени: первая через один период, вторая через два и так далее.

Сгенерированные встречи носят источник «debug», поэтому синхронизация
с VK Почтой их не трогает: живой календарь остаётся живым, а тестовые
данные живут своей жизнью — до конца дня, как и прочие встречи.
"""
import random
import re
import time

from model import PRIORITIES

PERIOD_MIN_SEC = 1
PERIOD_MAX_SEC = 7 * 24 * 60 * 60        # одна неделя

COUNT_MIN, COUNT_MAX = 1, 99

# «10с», «5м», «3д» — число любое, единица ровно одна из трёх букв:
# с — секунда, м — минута, д — день. Другие написания («2мин», «5ч»,
# «30 сек») не принимаются: паттерн один и понятен сразу
_PERIOD_RE = re.compile(r"^(\d{1,7})\s*(с|м|д)$", re.IGNORECASE)
_UNIT_SECONDS = {"с": 1, "м": 60, "д": 86400}

PHRASES = (
    "проверить почту и мессенджеры",
    "согласовать правки с руководителем",
    "обновить таблицу проекта",
    "написать заметки по встрече",
    "разобрать входящие документы",
    "запросить обратную связь у команды",
    "проверить календарь на неделю",
    "обновить план спринта",
    "снять текущие метрики",
    "подготовить короткое резюме",
    "синхронизировать заметки",
    "проверить статусы задач",
    "сверить смету с договором",
    "напомнить команде о дедлайне",
    "обновить документацию",
    "закрыть вопросы из чата",
)

MEETING_TITLES = (
    "Планинг недели",
    "Синхронизация с командой",
    "Встреча один на один",
    "Демо для заказчика",
    "Ретроспектива спринта",
    "Стендап отдела",
    "Обсуждение бюджета",
    "Защита концепции",
    "Пятиминутка",
    "Планёрка проекта",
    "Обзор воронки продаж",
    "Синхронизация с аналитиками",
)

MEETING_DURATIONS = (15, 30, 45, 60)

TAG_POOL = ("работа", "отчёт", "срочно", "проект", "проверить", "идея")


def parse_period(text):
    """«10с», «5м», «3д» -> секунды или None.

    Единицы: с — секунда, м — минута, д — день; число перед единицей —
    любое. Значение должно попадать в диапазон от 1 секунды до 7 дней.
    Другие написания («2мин», «5ч», «30 сек») не принимаются.
    """
    match = _PERIOD_RE.match(str(text or "").strip().lower())
    if not match:
        return None
    value, unit = match.groups()
    seconds = int(value) * _UNIT_SECONDS[unit]
    if not PERIOD_MIN_SEC <= seconds <= PERIOD_MAX_SEC:
        return None
    return seconds


def parse_count(text):
    """Целое количество от 1 до 99 или None."""
    try:
        count = int(str(text or "").strip())
    except ValueError:
        return None
    if COUNT_MIN <= count <= COUNT_MAX:
        return count
    return None


def human_period(seconds):
    """Период тем же форматом, что и ввод: «30с», «5м», «3д»."""
    for size, name in ((86400, "д"), (60, "м")):
        if seconds >= size and seconds % size == 0:
            return "{0}{1}".format(seconds // size, name)
    return "{0}с".format(seconds)


def random_phrases(count=3):
    return random.sample(PHRASES, min(count, len(PHRASES)))


def task_text():
    """Описание задачи: три случайные фразы одним предложением."""
    phrases = random_phrases(3)
    head = phrases[0][0].upper() + phrases[0][1:]
    middle = ", ".join(phrases[1:-1])
    tail = " и " + phrases[-1]
    if middle:
        return "{0}, {1}{2}.".format(head, middle, tail)
    return "{0}{1}.".format(head, tail)


def random_priority():
    return random.choice(PRIORITIES)


def random_tags():
    count = random.randint(0, 2)
    return random.sample(TAG_POOL, count) if count else []


def make_tasks(count, period_sec, now=None):
    """Тестовые задачи: у каждой — случайный приоритет, описание
    из трёх фраз и напоминание через указанный период."""
    now = time.time() if now is None else now
    tasks = []
    for _ in range(count):
        tasks.append({"text": task_text(),
                      "priority": random_priority(),
                      "remind_at": now + period_sec,
                      "tags": random_tags()})
    return tasks


def make_meetings(count, period_sec, now=None):
    """Тестовые встречи через равные промежутки времени.

    Первая начинается через один период от текущего момента, вторая —
    через два, и так далее: «возникают через равные промежутки».
    Время напоминания — как у обычных встреч (по умолчанию из настроек),
    поэтому при коротких периодах напоминания срабатывают сразу.
    """
    now = time.time() if now is None else now
    stamp = int(now * 1000)
    events = []
    for index in range(1, count + 1):
        start = now + period_sec * index
        duration = random.choice(MEETING_DURATIONS) * 60
        events.append({"uid": "debug-{0}-{1}".format(stamp, index),
                       "title": random.choice(MEETING_TITLES),
                       "start": start,
                       "end": start + duration,
                       "all_day": False,
                       "source": "debug",
                       "lead_min": None,
                       "notified": False})
    return events
