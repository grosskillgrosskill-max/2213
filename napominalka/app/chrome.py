# -*- coding: utf-8 -*-
"""Хром окон: рамка Aero и скруглённые углы через transparentcolor.

Под Windows «лишние» пиксели за пределами скруглённого прямоугольника
окрашиваются специальным цветом и объявляются прозрачными — окно получает
настоящие скруглённые углы. В других системах уголки просто светлые.
"""
import os
import tkinter as tk

import assets as assets_mod
import widgets

MAGENTA = assets_mod.MAGENTA
CORNER = 9


def _outside():
    return assets_mod.outside_color()


def glassify(win):
    """Включить прозрачность магенты для окна (только Windows)."""
    if os.name == "nt":
        try:
            win.attributes("-transparentcolor", MAGENTA)
            return True
        except tk.TclError:
            pass
    return False


class Chrome:
    """Рамка окна 1px + четыре скруглённых уголка-картинки."""

    def __init__(self, win, border, top_color, bottom_color):
        self.win = win
        self.transparent = glassify(win)
        bg = MAGENTA if self.transparent else border
        win.configure(bg=bg)
        self.border_color = border
        self.top_color = top_color
        self.bottom_color = bottom_color
        self.corners = {}
        for where in ("tl", "tr", "bl", "br"):
            canvas = tk.Canvas(win, width=CORNER, height=CORNER,
                               highlightthickness=0, bg=_outside())
            canvas.place(x=0, y=0)
            self.corners[where] = canvas
        win.bind("<Configure>", self._on_configure, add="+")
        self._draw()

    def set_border_color(self, color):
        """Перекрасить рамку окна (мигание «встреча началась»)."""
        if self.border_color == color:
            return
        self.border_color = color
        if not self.transparent:
            try:
                self.win.configure(bg=color)
            except tk.TclError:
                pass
        self._draw()

    def _on_configure(self, _event):
        if not self.win.winfo_exists() or not self.corners["tl"].winfo_exists():
            return
        self._place()
        self._draw()

    def _place(self):
        width = self.win.winfo_width()
        height = self.win.winfo_height()
        self.corners["tl"].place(x=0, y=0)
        self.corners["tr"].place(x=max(0, width - CORNER), y=0)
        self.corners["bl"].place(x=0, y=max(0, height - CORNER))
        self.corners["br"].place(x=max(0, width - CORNER),
                                 y=max(0, height - CORNER))

    def _draw(self):
        for where, canvas in self.corners.items():
            inner = self.top_color if where in ("tl", "tr") \
                else self.bottom_color
            key = "corner_{0}_{1}_{2}".format(where, self.border_color,
                                              inner).replace("#", "")
            img = widgets._image(
                key, lambda w=where, i=inner: assets_mod.corner(
                    CORNER, w, self.border_color, i))
            canvas.delete("all")
            canvas.create_image(0, 0, anchor="nw", image=img)
            canvas._nap_keep = img
