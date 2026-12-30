# -*- coding: utf-8 -*-
"""Появление и закрытие окон — как в Windows: мягкая прозрачность.

Окно открывается коротким плавным проявлением и растворяется при
закрытии. Прозрачность целого окна считает системный композитор
(в Windows — DWM), поэтому движение получается идеально ровным —
без пошаговых подгонок размера и без рывков, в точности как у
обычных окон.

Внутри же окон (смена вкладок, фильтров, списков) анимации нет
вовсе: содержимое обменивается одним кадром — так ведут себя и
штатные программы Windows.

Если платформа прозрачность не поддерживает (или нет композитора),
окно просто показывается и закрывается мгновенно — эффект строго
необязательный и никогда не мешает работе.
"""
import tkinter as tk

IN_TICK_MS = 16   # шаг проявления — около 60 кадров в секунду
IN_STEPS = 9      # около 150 мс: как открытие окна в Windows
OUT_TICK_MS = 14
OUT_STEPS = 7     # около 100 мс: короткое растворение при закрытии


class Fader:
    """Плавное появление/скрытие одного окна.

    Владеет своими задачами after() и не оставляет их после себя:
    cancel() сбрасывает незавершённое затухание, snap() одним махом
    возвращает окну полную непрозрачность. Все шаги готовы к тому,
    что окно исчезнет посреди анимации.
    """

    def __init__(self, window):
        self.window = window
        self._job = None      # запланированный шаг
        self._state = None    # {"mode": "in"|"out", "from": альфа, "step": N}
        self._alpha = 1.0     # внутренний учёт: где окно «находится»
        self._supported = None

    # ---------- прозрачность ----------

    def supported(self):
        """Прозрачность целого окна доступна (Windows/DWM и композитные
        среды). Проверяется один раз; при отказе всё мгновенно."""
        if self._supported is None:
            try:
                value = float(self.window.attributes("-alpha"))
                self._supported = 0.0 <= value <= 1.0
            except Exception:
                self._supported = False
        return self._supported

    def _set(self, alpha):
        alpha = max(0.0, min(1.0, alpha))
        self._alpha = alpha
        try:
            self.window.attributes("-alpha", alpha)
        except tk.TclError:
            pass

    # ---------- управление ----------

    def cancel(self):
        """Сбросить незавершённое затухание (например, панель снова
        открывают в момент, когда она растворяется)."""
        if self._job is not None:
            try:
                self.window.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self._state = None

    def prepare(self):
        """Спрятать окно в нулевую прозрачность ДО показа на экран:
        проявление начнётся уже с невидимого состояния, без кадра
        полной непрозрачности."""
        if self.supported():
            self._set(0.0)

    def snap(self):
        """Мгновенно вернуть полную непрозрачность — окно уже показано
        или уже спрятано."""
        self.cancel()
        self._set(1.0)

    def fade_in(self):
        """Мягкое проявление открытия — как у окон Windows."""
        self.cancel()
        if not self.supported():
            self._alpha = 1.0
            return
        self._state = {"mode": "in", "from": self._alpha, "step": 0}
        self._step()

    def fade_out(self, on_done):
        """Растворение перед закрытием: по завершении вызывается
        on_done (withdraw или destroy). Если прозрачность недоступна
        или окно уже невидимо — on_done вызывается сразу."""
        self.cancel()
        if not self.supported() or self._alpha <= 0.02:
            self._alpha = 1.0
            try:
                on_done()
            except tk.TclError:
                pass
            return
        self._state = {"mode": "out", "from": self._alpha, "step": 0,
                       "done": on_done}
        self._step()

    # ---------- шаги ----------

    def _step(self):
        state = self._state
        if state is None:
            return
        try:
            if not self.window.winfo_exists():
                self._state = None
                self._job = None
                return
            state["step"] += 1
            if state["mode"] == "in":
                total = IN_STEPS
                t = min(1.0, state["step"] / float(total))
                # быстрый разгон и мягкий доезд — окно «проявляется»
                eased = 1.0 - (1.0 - t) ** 3
                self._set(state["from"] + (1.0 - state["from"]) * eased)
                if t >= 1.0:
                    self._state = None
                    self._job = None
                    return
                self._job = self.window.after(IN_TICK_MS, self._step)
            else:
                total = OUT_STEPS
                t = min(1.0, state["step"] / float(total))
                # уход с разгоном: растворяется всё быстрее
                eased = (1.0 - t) ** 2
                self._set(state["from"] * eased)
                if t >= 1.0:
                    self._state = None
                    self._job = None
                    self._set(0.0)
                    try:
                        state["done"]()
                    except tk.TclError:
                        pass
                    return
                self._job = self.window.after(OUT_TICK_MS, self._step)
        except tk.TclError:
            # окно исчезло посреди анимации — незачем продолжать
            self._state = None
            self._job = None
