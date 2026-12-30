# -*- coding: utf-8 -*-
"""Значок приложения в области уведомлений Windows (трее).

Левый щелчок по значку открывает панель задач, правый — маленькое
меню: «Открыть панель», «Настройки», «Выход» (именно так приложение
закрывается — по правой кнопке мыши).

Сделано штатными средствами Windows через ctypes и Shell_NotifyIcon:
внешних библиотек не нужно, Tkinter трей не умеет. Значок живёт
в отдельном потоке со своим окном и циклом сообщений; действия
переносятся в поток интерфейса через root.after — тот же мост,
что использует синхронизация календаря.

Если что-то не получилось (нет Windows, explorer капризничает),
программа продолжает работать как обычно: трей — удобство,
а не условие работы. На прочих системах start() просто
возвращает False — и всё.
"""
import os
import threading

import texts
import util

IS_WINDOWS = os.name == "nt"

# --- сообщения Windows, нужные значку ---
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111
WM_APP = 0x8000
WM_NULL = 0x0000
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

NIM_ADD = 0
NIM_DELETE = 2
NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04

MF_STRING = 0x0000
MF_SEPARATOR = 0x0800
TPM_RIGHTBUTTON = 0x0002
TPM_BOTTOMALIGN = 0x0020

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
IDI_APPLICATION = 32512

_TRAY_MSG = WM_APP + 1          # колбэк-сообщение от значка
_CLASS_NAME = "NapominalkaTrayWnd"

MENU_OPEN = 1
MENU_SETTINGS = 2
MENU_QUIT = 3


class TrayIcon:
    """Значок в трее; безопасен на любой системе."""

    def __init__(self, app):
        self.app = app
        self._thread = None
        self._hwnd = None
        self._ready = threading.Event()

    # ---------- управление ----------

    def start(self):
        """Показать значок. False — не получилось или не Windows."""
        if not IS_WINDOWS:
            return False
        if self._thread is not None:
            return self._hwnd is not None
        try:
            self._ready.clear()
            thread = threading.Thread(target=self._run, daemon=True,
                                       name="tray-icon")
            self._thread = thread
            thread.start()
            self._ready.wait(timeout=5)
            return self._hwnd is not None
        except Exception:
            self._thread = None
            self._hwnd = None
            return False

    def stop(self):
        """Скрыть значок и завершить поток окна (если работали)."""
        thread = self._thread
        self._thread = None
        hwnd = self._hwnd
        if hwnd:
            try:
                import ctypes
                ctypes.windll.user32.PostMessageW(int(hwnd), WM_CLOSE, 0, 0)
            except Exception:
                pass
        if (thread is not None and thread.is_alive()
                and thread is not threading.current_thread()):
            thread.join(timeout=2)
        self._hwnd = None

    # ---------- мост в поток интерфейса ----------

    def _call_main(self, function):
        try:
            self.app.root.after(0, function)
        except Exception:
            pass                # приложение закрывается — не страшно

    # ---------- поток значка ----------

    def _run(self):
        """Окно значка и его цикл сообщений; всё внутри try, чтобы
        сбой трея никогда не рушил приложение."""
        try:
            self._run_inner()
        except Exception:
            pass
        finally:
            self._hwnd = None
            self._ready.set()

    def _run_inner(self):
        import ctypes
        from ctypes import wintypes
        from ctypes import (Structure, byref, c_byte, c_int, c_ushort,
                            sizeof)

        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        kernel32 = ctypes.windll.kernel32

        class _GUID(Structure):
            _fields_ = [("Data1", wintypes.DWORD),
                        ("Data2", c_ushort),
                        ("Data3", c_ushort),
                        ("Data4", c_byte * 8)]

        class _POINT(Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        class _MSG(Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("message", wintypes.UINT),
                        ("wParam", wintypes.WPARAM),
                        ("lParam", wintypes.LPARAM),
                        ("time", wintypes.DWORD), ("pt", _POINT)]

        WNDPROC = ctypes.WINFUNCTYPE(wintypes.LRESULT, wintypes.HWND,
                                     wintypes.UINT, wintypes.WPARAM,
                                     wintypes.LPARAM)

        class _WNDCLASSEXW(Structure):
            _fields_ = [("cbSize", wintypes.UINT),
                        ("style", wintypes.UINT),
                        ("lpfnWndProc", WNDPROC),
                        ("cbClsExtra", c_int), ("cbWndExtra", c_int),
                        ("hInstance", wintypes.HINSTANCE),
                        ("hIcon", wintypes.HANDLE),
                        ("hCursor", wintypes.HANDLE),
                        ("hbrBackground", wintypes.HANDLE),
                        ("lpszMenuName", wintypes.LPCWSTR),
                        ("lpszClassName", wintypes.LPCWSTR),
                        ("hIconSm", wintypes.HANDLE)]

        class _NOTIFYICONDATAW(Structure):
            _fields_ = [("hWnd", wintypes.HWND),
                        ("uID", wintypes.UINT),
                        ("uFlags", wintypes.UINT),
                        ("uCallbackMessage", wintypes.UINT),
                        ("hIcon", wintypes.HANDLE),
                        ("szTip", wintypes.WCHAR * 128),
                        ("dwState", wintypes.DWORD),
                        ("dwStateMask", wintypes.DWORD),
                        ("szInfo", wintypes.WCHAR * 256),
                        ("uVersion", wintypes.UINT),
                        ("szInfoTitle", wintypes.WCHAR * 64),
                        ("dwInfoFlags", wintypes.DWORD),
                        ("guidItem", _GUID),
                        ("hBalloonIcon", wintypes.HANDLE)]

        hinstance = kernel32.GetModuleHandleW(None)

        taskbar_msg = user32.RegisterWindowMessageW("TaskbarCreated")

        def notify(code, nid):
            return shell32.Shell_NotifyIconW(code, byref(nid))

        def shell_add(nid):
            if not notify(NIM_ADD, nid):
                # в трее нет места или explorer спит: без значка грустно,
                # но работоспособность это не ломает
                return False
            return True

        def load_icon():
            path = os.path.join(util.ROOT_DIR, "icon.ico")
            if os.path.isfile(path):
                for size in (16, 32, 48):
                    handle = user32.LoadImageW(
                        None, path, IMAGE_ICON, size, size, LR_LOADFROMFILE)
                    if handle:
                        return handle
            return user32.LoadIconW(None, IDI_APPLICATION)

        # nid готов до создания окна: wnd_proc может получать сообщения
        # уже внутри CreateWindowExW (WM_NCCREATE и другие) — замыкание
        # обязано находить все имена сразу
        icon = load_icon()
        nid = _NOTIFYICONDATAW()
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = _TRAY_MSG
        nid.hIcon = icon
        nid.szTip = texts.TRAY_TIP[:127]

        def wnd_proc(hwnd, message, wparam, lparam):
            try:
                if taskbar_msg and message == taskbar_msg:
                    shell_add(nid)             # explorer перезапустился
                    return 0
                if message == _TRAY_MSG:
                    mouse = int(lparam) & 0xFFFF
                    if mouse in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                        self._call_main(self.app.show_panel)
                    elif mouse in (WM_RBUTTONUP, WM_CONTEXTMENU):
                        self._show_menu(hwnd)
                    return 0
                if message == WM_COMMAND:
                    command = int(wparam) & 0xFFFF
                    if command == MENU_OPEN:
                        self._call_main(self.app.show_panel)
                    elif command == MENU_SETTINGS:
                        self._call_main(self.app.open_settings)
                    elif command == MENU_QUIT:
                        self._call_main(self.app.quit_app)
                    return 0
                if message == WM_CLOSE:
                    user32.DestroyWindow(hwnd)
                    return 0
                if message == WM_DESTROY:
                    notify(NIM_DELETE, nid)
                    user32.PostQuitMessage(0)
                    return 0
                return user32.DefWindowProcW(hwnd, message, wparam, lparam)
            except Exception:
                return 0

        self._wndproc_ref = WNDPROC(wnd_proc)   # держим ссылку живой

        wndclass = _WNDCLASSEXW()
        wndclass.cbSize = sizeof(_WNDCLASSEXW)
        wndclass.lpfnWndProc = self._wndproc_ref
        wndclass.hInstance = hinstance
        wndclass.lpszClassName = _CLASS_NAME
        if not user32.RegisterClassExW(byref(wndclass)):
            return

        hwnd = user32.CreateWindowExW(
            0, _CLASS_NAME, "Napominalka tray window", 0,
            0, 0, 0, 0, None, None, hinstance, None)
        if not hwnd:
            user32.UnregisterClassW(_CLASS_NAME, hinstance)
            return
        nid.hWnd = hwnd

        if not shell_add(nid):
            user32.DestroyWindow(hwnd)
            user32.UnregisterClassW(_CLASS_NAME, hinstance)
            return

        self._hwnd = hwnd
        self._ready.set()

        message = _MSG()
        while True:
            code = user32.GetMessageW(byref(message), None, 0, 0)
            if code in (0, -1):
                break
            user32.TranslateMessage(byref(message))
            user32.DispatchMessageW(byref(message))

        user32.UnregisterClassW(_CLASS_NAME, hinstance)

    # ---------- меню правой кнопки ----------

    def _show_menu(self, hwnd):
        """Крошечное меню: открыть, настройки, выход.

        Открывается там, где курсор; «SetForegroundWindow» и пустое
        сообщение после — стандартный рецепт Microsoft, иначе меню
        иногда не закрывается щелчком мимо.
        """
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.SetForegroundWindow(hwnd)
        menu = user32.CreatePopupMenu()
        if not menu:
            return
        user32.AppendMenuW(menu, MF_STRING, MENU_OPEN, texts.TRAY_OPEN)
        user32.AppendMenuW(menu, MF_STRING, MENU_SETTINGS, texts.TRAY_SETTINGS)
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, MENU_QUIT, texts.TRAY_QUIT)

        point = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_BOTTOMALIGN,
                              point.x, point.y, 0, hwnd, None)
        user32.DestroyMenu(menu)
        user32.PostMessageW(hwnd, WM_NULL, 0, 0)
