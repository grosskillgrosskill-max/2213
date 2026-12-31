# -*- coding: utf-8 -*-
"""Задачи: данные, статусы, журнал событий, выборки."""
import time
import uuid
from dataclasses import MISSING, dataclass, field, fields, asdict

PRIORITIES = ("low", "medium", "high")
STATUS_ACTIVE = "active"
STATUS_DONE = "done"
STATUS_CANCELLED = "cancelled"

# Льготное окно просрочки: напоминание, сработавшее в его пределах,
# — обычное («напомнить сейчас»). Красная пометка «просрочено»
# появляется только у задач, о которых пора было напомнить заметно
# раньше: например, пока компьютер был выключен.
OVERDUE_GRACE_SEC = 120

# Порядок показа активных задач: сначала более важные.
_PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}

TAGS_MAX = 8
TAGS_LEN_MAX = 24


def normalize_tags(value):
    """Приведение списка тегов к чистому виду: без «#», в нижнем регистре."""
    if not value:
        return []
    if isinstance(value, str):
        value = value.replace(",", " ").replace("#", " ").split()
    else:
        pieces = []
        for item in value:
            if not isinstance(item, str):
                continue
            pieces.extend(item.replace(",", " ").replace("#", " ").split())
        value = pieces
    seen = {}
    for piece in value:
        piece = piece.strip().strip("#-_/,.:").lower()[:TAGS_LEN_MAX]
        if piece and piece not in seen:
            seen[piece] = piece
    return list(seen.values())[:TAGS_MAX]


def _new_id():
    return uuid.uuid4().hex[:12]


@dataclass
class Task:
    id: str
    text: str
    priority: str = "medium"
    initial_priority: str = "medium"
    created_at: float = field(default_factory=time.time)
    remind_at: float | None = None
    # конец периода «С … ПО …» и «В течении N дн.»: задача-срок живёт
    # до конца срока, и лишь потом становится по-настоящему просроченной
    period_end: float | None = None
    # чем заведён срок: "" — обычная задача, "within" — «В течении: N дн.»,
    # "period" — «Период: С … ПО …». Карточки показывают это в подписи
    span_kind: str = ""
    # «Периодичность» — повторяющееся напоминание: "week" — каждую
    # неделю в выбранный день недели, "month" — каждый месяц в тот же
    # день недели той же недели месяца. recur_at — НЕИЗМЕННЫЙ якорь:
    # выбранный в календаре первый день со своим временем; от него
    # считается каждое следующее напоминание
    recur_kind: str = ""
    recur_at: float | None = None
    notified: bool = False
    status: str = STATUS_ACTIVE
    completed_at: float | None = None
    comment: str = ""
    postpones: int = 0
    tags: list = field(default_factory=list)
    log: list = field(default_factory=list)

    @classmethod
    def create(cls, text, priority="medium", remind_at=None, tags=None,
               period_end=None, span_kind="", recur_kind="", recur_at=None):
        task = cls(id=_new_id(), text=text, priority=priority,
                   initial_priority=priority, remind_at=remind_at,
                   period_end=period_end, span_kind=span_kind,
                   recur_kind=recur_kind, recur_at=recur_at,
                   tags=normalize_tags(tags))
        return task

    @classmethod
    def from_dict(cls, data):
        """Восстановление задачи из словаря с терпимостью к пропущенным полям."""
        task = cls(id=str(data.get("id") or _new_id()),
                   text=str(data.get("text") or "").strip())
        for spec in fields(cls):
            if spec.name in ("id", "text"):
                continue
            if spec.default_factory is not MISSING:
                default = spec.default_factory()
            else:
                default = spec.default
            value = data.get(spec.name, default)
            if spec.name == "log" and not isinstance(value, list):
                value = []
            if spec.name == "tags":
                value = normalize_tags(value)
            if spec.name in ("remind_at", "completed_at", "period_end",
                             "recur_at") \
                    and value is not None:
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    value = None
            setattr(task, spec.name, value)
        if task.priority not in PRIORITIES:
            task.priority = "medium"
        if task.initial_priority not in PRIORITIES:
            task.initial_priority = task.priority
        if task.span_kind not in ("", "within", "period"):
            task.span_kind = ""
        if task.recur_kind not in ("", "week", "month"):
            task.recur_kind = ""
        if task.recur_kind == "" or task.recur_at is None:
            # периодичность без якоря не существует
            task.recur_kind = ""
            task.recur_at = None
        if task.status not in (STATUS_ACTIVE, STATUS_DONE, STATUS_CANCELLED):
            task.status = STATUS_ACTIVE
        return task

    def to_dict(self):
        return asdict(self)


def task_state(task, now=None):
    """Состояние напоминания задачи: None / 'future' / 'now' / 'overdue'.

    'now' — время напоминания наступило только что, в пределах льготного
    окна OVERDUE_GRACE_SEC: сработавшее вовремя напоминание просроченным
    не считается. 'overdue' — окно истекло, задача опоздала по-настоящему
    (например, напоминание копилось, пока компьютер был выключен).

    Задача-период живёт до конца периода: пока period_end не прошёл,
    состояние остаётся 'now' — напоминание в начале периода сработало,
    но период ещё идёт и просрочки нет. Красная пометка появляется
    только после того, как закончился весь период.
    """
    if task.remind_at is None:
        return None
    now = time.time() if now is None else now
    if task.remind_at > now:
        return "future"
    period_end = getattr(task, "period_end", None)
    if period_end is not None and period_end >= now:
        return "now"
    if task.remind_at >= now - OVERDUE_GRACE_SEC:
        return "now"
    return "overdue"


def task_overdue(task, now=None):
    """True только для по-настоящему просроченных задач — за пределами
    льготного окна. Напоминание, сработавшее вовремя (даже на секунду-две
    позже назначенного из-за цикла проверки), остаётся обычным."""
    return task_state(task, now) == "overdue"


class TaskStore:
    """Коллекция задач с операциями, необходимыми интерфейсу."""

    def __init__(self, tasks=None):
        self.tasks = {}
        for task in tasks or []:
            self.tasks[task.id] = task

    def __len__(self):
        return len(self.tasks)

    def add(self, text, priority="medium", remind_at=None, tags=None,
            period_end=None, span_kind="", recur_kind="", recur_at=None):
        text = (text or "").strip()
        if not text:
            raise ValueError("Текст задачи не может быть пустым")
        if priority not in PRIORITIES:
            priority = "medium"
        task = Task.create(text, priority, remind_at, tags, period_end,
                           span_kind, recur_kind, recur_at)
        task.log.append({"event": "created", "ts": task.created_at,
                         "priority": priority, "remind_at": remind_at,
                         "period_end": period_end, "span_kind": span_kind,
                         "recur_kind": recur_kind, "recur_at": recur_at,
                         "tags": list(task.tags)})
        self.tasks[task.id] = task
        return task

    def get(self, task_id):
        return self.tasks[task_id]

    def active(self):
        """Активные задачи: важные раньше, внутри — по времени напоминания."""
        items = [t for t in self.tasks.values() if t.status == STATUS_ACTIVE]
        items.sort(key=lambda t: (_PRIORITY_ORDER[t.priority],
                                 t.remind_at if t.remind_at is not None else float("inf"),
                                 -t.created_at))
        return items

    def completed(self, kind=None):
        """Завершённые задачи, свежие раньше; kind: 'done' | 'cancelled' | None."""
        items = [t for t in self.tasks.values()
                 if t.status in (STATUS_DONE, STATUS_CANCELLED)]
        if kind is not None:
            wanted = STATUS_DONE if kind == "done" else STATUS_CANCELLED
            items = [t for t in items if t.status == wanted]
        items.sort(key=lambda t: t.completed_at or 0, reverse=True)
        return items

    def due_unnotified(self, now=None):
        """Активные задачи, пора напомнить о которых уже наступило."""
        now = time.time() if now is None else now
        items = [t for t in self.tasks.values()
                 if t.status == STATUS_ACTIVE and t.remind_at is not None
                 and t.remind_at <= now and not t.notified]
        items.sort(key=lambda t: t.remind_at)
        return items

    def complete(self, task_id, done=True, comment=""):
        task = self.get(task_id)
        task.status = STATUS_DONE if done else STATUS_CANCELLED
        task.completed_at = time.time()
        task.notified = True
        task.comment = (comment or "").strip()
        task.log.append({"event": "completed", "ts": task.completed_at,
                         "kind": task.status,
                         "priority": task.initial_priority,
                         "comment": task.comment})
        return task

    def postpone(self, task_id, remind_at, priority=None, period_end=None,
                 span_kind=""):
        """Перенос напоминания; при смене приоритета в журнал пишется новый.

        period_end — конец срока «С … ПО …» или «В течении N дн.»
        (None — обычное напоминание без срока); span_kind — чем срок
        заведён ("within" | "period" | ""). Перенос быстрой меткой
        снимает срок — пользователь явно выбрал другое время.
        """
        task = self.get(task_id)
        task.remind_at = remind_at
        task.period_end = period_end
        task.span_kind = span_kind
        task.notified = False
        task.postpones += 1
        if priority in PRIORITIES:
            task.priority = priority
        task.log.append({"event": "postponed", "ts": time.time(),
                         "priority": task.priority, "remind_at": remind_at,
                         "period_end": period_end, "span_kind": span_kind})
        return task

    def restore(self, task_id, now=None):
        """Вернуть завершённую задачу в активные (отмена завершения).

        Задаче с «Периодичностью» возврат возвращает и расписание:
        следующее напоминание считается от якоря — как если бы
        повторы всё это время шли своим чередом.
        """
        task = self.get(task_id)
        now = time.time() if now is None else now
        task.status = STATUS_ACTIVE
        task.completed_at = None
        task.comment = ""
        if task.recur_kind:
            import scheduler
            task.remind_at = scheduler.next_recur_remind_at(
                task.recur_kind, task.recur_at, now)
        task.notified = task.remind_at is None or task.remind_at <= now
        task.log.append({"event": "restored", "ts": now,
                         "priority": task.priority})
        return task

    def recur_next(self, task_id, now=None):
        """Зелёный кружок задачи с «Периодичностью» — напомним ещё раз.

        Расписание едет на следующий срок, задача остаётся АКТИВНОЙ:
        повторяющаяся работа выполненной не считается, пока её не
        завершат красным кружком. Компьютер стоял выключенным —
        пропущенные сроки проскакиваются одним шагом.
        """
        task = self.get(task_id)
        now = time.time() if now is None else now
        import scheduler
        task.remind_at = scheduler.next_recur_remind_at(
            task.recur_kind, task.recur_at, now)
        task.notified = False
        task.log.append({"event": "recurring", "ts": now,
                         "remind_at": task.remind_at})
        return task

    # --- теги ---
    def tag_counts(self):
        """Словарь тег -> [активные, завершённые]."""
        counts = {}
        for task in self.tasks.values():
            for tag in task.tags:
                row = counts.setdefault(tag, [0, 0])
                if task.status == STATUS_ACTIVE:
                    row[0] += 1
                else:
                    row[1] += 1
        return counts

    def all_tags(self):
        """Список тегов, отсортированный по частоте и алфавиту."""
        counts = self.tag_counts()
        items = list(counts.items())
        items.sort(key=lambda kv: (-(kv[1][0] + kv[1][1]), kv[0].lower()))
        return [tag for tag, _row in items]

    def remove_tag(self, tag):
        """Удалить тег из всех задач; возвращает число затронутых задач."""
        low = tag.lower()
        touched = 0
        for task in self.tasks.values():
            new_tags = [t for t in task.tags if t.lower() != low]
            if len(new_tags) != len(task.tags):
                task.tags = new_tags
                task.log.append({"event": "tag_removed", "ts": time.time(),
                                 "tag": tag})
                touched += 1
        return touched

    def matches(self, task, query):
        """Поиск по тексту задачи и тегам (без учёта регистра)."""
        query = (query or "").strip().lower().lstrip("#")
        if not query:
            return True
        if query in task.text.lower():
            return True
        return any(query in tag.lower() for tag in task.tags)

    def mark_notified(self, task_id):
        task = self.get(task_id)
        task.notified = True
        return task
