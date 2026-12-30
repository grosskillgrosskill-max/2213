# -*- coding: utf-8 -*-
"""Бровка: узкая стеклянная полоска у края экрана, открывающая панель.

Открывается ТОЛЬКО ЩЕЛЧКОМ: наведение курсора лишь подсвечивает
полоску — случайный проезд мыши не распахивает панель, пользователь
сам решает, когда заглянуть в задачи."""
import os
import tkinter as tk

import assets as assets_mod
import chrome
import texts
import theme
from widgets import Tooltip

MAGENTA = assets_mod.MAGENTA


class Brow(tk.Toplevel):
    WIDTH = 16

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.transparent = chrome.glassify(self)
        bg = MAGENTA if self.transparent else theme.COLORS["border"]
        self.configure(bg=bg, cursor="hand2")
        self.canvas = tk.Canvas(self, width=self.WIDTH, highlightthickness=0,
                                bg=assets_mod.outside_color())
        self.canvas.pack(fill="both", expand=True)
        self._img = None
        self.bind("<Enter>", lambda e: self._on_enter())
        self.bind("<Leave>", lambda e: self._paint("normal"))
        self.bind("<Button-1>", lambda e: self.app.show_panel())
        Tooltip.attach(self, texts.BROW_HINT)
        self.apply_settings()

    def apply_settings(self):
        self._layout()
        self._paint("normal")

    def _layout(self):
        height = int(self.app.settings["brow_height"])
        side = self.app.settings["panel_side"]
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        x = screen_w - self.WIDTH if side == "right" else 0
        y = (screen_h - height) // 2
        self.geometry("{0}x{1}+{2}+{3}".format(self.WIDTH, height, x, y))

    def _on_enter(self):
        # наведение только подсвечивает полоску: панель открывается
        # явным щелчком — случайный проезд мыши ничего не распахивает
        self._paint("hover")

    def _paint(self, state):
        height = int(self.app.settings["brow_height"])
        key = "brow_{0}_{1}".format(state, height)
        from widgets import _image
        self._img = _image(
            key, lambda: assets_mod.brow_strip(self.WIDTH, height, state))
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._img)
