"""The icon next to the clock: open the editor, stop all sounds, start with Windows, quit.

It lives in the process that keeps the server running (supervisor.py), in a thread of its own, and talks to Windows
directly, as a little window that is never shown."""
import contextlib
import ctypes
import logging
import os
import threading
from ctypes import wintypes
from pathlib import Path

from . import UserError, windows

ICON = Path(__file__).with_name("app.ico")
OPEN, STOP_SOUNDS, AUTOSTART, QUIT = 1, 2, 3, 4
WM_DESTROY, WM_CLOSE, WM_CONTEXTMENU, WM_NULL, WM_USER = 0x02, 0x10, 0x7B, 0x00, 0x400
WM_ICON = WM_USER + 1                             # what Windows sends us when something happens to the icon
NIN_SELECT, NIN_KEYSELECT = WM_USER, WM_USER + 1  # clicked; or chosen with the keyboard
NIM_ADD, NIM_DELETE, NIM_SETVERSION = 0, 2, 4
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_SHOWTIP = 1, 2, 4, 0x80
MF_GRAYED, MF_CHECKED, MF_SEPARATOR = 1, 8, 0x800
log = logging.getLogger("tray")
LRESULT = ctypes.c_ssize_t


class _Icon(ctypes.Structure):  # NOTIFYICONDATAW
    _fields_ = [("size", wintypes.DWORD), ("window", wintypes.HWND), ("id", wintypes.UINT), ("flags", wintypes.UINT),
                ("message", wintypes.UINT), ("icon", wintypes.HANDLE), ("tip", wintypes.WCHAR * 128), ("state", wintypes.DWORD),
                ("state_mask", wintypes.DWORD), ("info", wintypes.WCHAR * 256), ("version", wintypes.UINT),
                ("title", wintypes.WCHAR * 64), ("info_flags", wintypes.DWORD), ("guid", ctypes.c_byte * 16), ("balloon", wintypes.HANDLE)]


if os.name == "nt":
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class _Class(ctypes.Structure):  # WNDCLASSW
        _fields_ = [("style", wintypes.UINT), ("procedure", WNDPROC), ("extra", ctypes.c_int), ("window_extra", ctypes.c_int),
                    ("instance", wintypes.HANDLE), ("icon", wintypes.HANDLE), ("cursor", wintypes.HANDLE), ("brush", wintypes.HANDLE),
                    ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]

    user, shell = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("shell32")
    for _function, _result, _arguments in (
            (user.RegisterClassW, wintypes.ATOM, [ctypes.POINTER(_Class)]),
            (user.CreateWindowExW, wintypes.HWND, [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4,
                                                   wintypes.HWND, wintypes.HANDLE, wintypes.HANDLE, wintypes.LPVOID]),
            (user.DefWindowProcW, LRESULT, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
            (user.DestroyWindow, wintypes.BOOL, [wintypes.HWND]),
            (user.PostMessageW, wintypes.BOOL, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
            (user.GetMessageW, wintypes.BOOL, [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]),
            (user.DispatchMessageW, LRESULT, [ctypes.POINTER(wintypes.MSG)]),
            (user.RegisterWindowMessageW, wintypes.UINT, [wintypes.LPCWSTR]),
            (user.LoadImageW, wintypes.HANDLE, [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]),
            (user.CreatePopupMenu, wintypes.HANDLE, []),
            (user.AppendMenuW, wintypes.BOOL, [wintypes.HANDLE, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]),
            (user.SetMenuDefaultItem, wintypes.BOOL, [wintypes.HANDLE, wintypes.UINT, wintypes.UINT]),
            (user.TrackPopupMenu, wintypes.BOOL, [wintypes.HANDLE, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.LPVOID]),
            (user.DestroyMenu, wintypes.BOOL, [wintypes.HANDLE]),
            (user.SetForegroundWindow, wintypes.BOOL, [wintypes.HWND]),
            (user.MessageBoxW, ctypes.c_int, [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]),
            (shell.Shell_NotifyIconW, wintypes.BOOL, [wintypes.DWORD, ctypes.POINTER(_Icon)])):
        _function.restype, _function.argtypes = _result, _arguments


def _say(text):
    user.MessageBoxW(None, text, windows.NAME, 0x10030)  # a warning, in front of the other windows


class Tray:
    """client: the supervisor module, whose functions talk to the server. cfg: what the running server was started
    with, which is not always what config.json says by now."""

    def __init__(self, client, cfg):
        self.client, self.cfg, self.window, self.icon = client, cfg, None, None
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, name="tray", daemon=True)

    def start(self):
        """Show the icon, if it isn't there."""
        if os.name == "nt" and not os.environ.get("SOUNDBOARD_NO_TRAY") and self.thread.ident is None:
            self.thread.start()
            self.ready.wait(5)

    def close(self):
        if self.window:
            user.PostMessageW(self.window, WM_CLOSE, 0, 0)
            self.thread.join(3)

    # -- what the menu does
    def menu(self):
        """[(number, text, flags)]; number 0 only tells something."""
        try:
            state = self.client.call(self.cfg, "GET", "/api/state", timeout=1)
        except UserError:
            state = None
        deck = "The soundboard doesn't answer" if state is None else \
            "Deck connected" if (state.get("deck") or {}).get("connected") else "No deck connected"
        return [(0, deck, MF_GRAYED), (0, None, MF_SEPARATOR), (OPEN, "&Open the editor", 0), (STOP_SOUNDS, "&Stop all sounds", 0),
                (0, None, MF_SEPARATOR), (AUTOSTART, "Start with &Windows", MF_CHECKED if windows.autostart() else 0), (QUIT, "&Quit", 0)]

    def do(self, number):
        if number == OPEN:
            self.client.open_editor(self.cfg)
        elif number == STOP_SOUNDS:
            self.client.request(self.cfg, "POST", "/api/stop", {})
        elif number == AUTOSTART:
            windows.set_autostart(not windows.autostart())
        elif number == QUIT:
            self.client.quit_here(self.cfg)

    def _choose(self, number):
        """In a thread of its own, so that the icon keeps reacting."""
        def work():
            try:
                self.do(number)
            except UserError as e:
                _say(str(e))
            except Exception:
                log.exception("the menu")
                _say("That didn't work. The reason is in logs\\supervisor.log.")
        threading.Thread(target=work, name="tray menu", daemon=True).start()

    # -- Windows
    def _run(self):
        try:
            self._show()
            message = wintypes.MSG()
            while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                user.DispatchMessageW(ctypes.byref(message))
        except Exception:  # the soundboard works without an icon too
            log.exception("no icon next to the clock")
        finally:
            self.window = None
            self.ready.set()

    def _show(self):
        with contextlib.suppress(AttributeError):  # older than Windows 10 1703
            user.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            user.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
            user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # a sharp menu, in the right place
        self.procedure = WNDPROC(self._message)  # kept, because Windows goes on calling it
        name = f"streamdock-soundboard-{os.getpid()}"
        if not user.RegisterClassW(ctypes.byref(_Class(procedure=self.procedure, name=name))):
            raise ctypes.WinError(ctypes.get_last_error())
        # sent to every window when the taskbar starts (again): at sign-in it may come after us, and it can crash
        self.taskbar_created = user.RegisterWindowMessageW("TaskbarCreated")
        window = user.CreateWindowExW(0, name, windows.NAME, 0, 0, 0, 0, 0, None, None, None, None)
        if not window:
            raise ctypes.WinError(ctypes.get_last_error())
        small = user.GetSystemMetrics(49)
        image = user.LoadImageW(None, str(ICON), 1, small, small, 0x10)  # an icon, from a file
        self.icon = _Icon(size=ctypes.sizeof(_Icon), window=window, id=1, flags=NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP,
                          message=WM_ICON, icon=image, tip=windows.NAME, version=4)
        self.window = window
        self._add()
        self.ready.set()

    def _add(self):
        if shell.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self.icon)):
            shell.Shell_NotifyIconW(NIM_SETVERSION, ctypes.byref(self.icon))

    def _message(self, window, message, wide, long):
        try:
            if message == WM_ICON:
                event = long & 0xFFFF
                if event in (NIN_SELECT, NIN_KEYSELECT):
                    self._choose(OPEN)
                elif event == WM_CONTEXTMENU:
                    self._show_menu(window, ctypes.c_short(wide & 0xFFFF).value, ctypes.c_short(wide >> 16 & 0xFFFF).value)
                return 0
            if message == self.taskbar_created:
                self._add()
                return 0
            if message == WM_CLOSE:
                user.DestroyWindow(window)
                return 0
            if message == WM_DESTROY:
                shell.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.icon))
                user.PostQuitMessage(0)
                return 0
        except Exception:
            log.exception("the icon next to the clock")
        return user.DefWindowProcW(window, message, wide, long)

    def _show_menu(self, window, x, y):
        menu = user.CreatePopupMenu()
        for number, text, flags in self.menu():
            user.AppendMenuW(menu, flags, number, text)
        user.SetMenuDefaultItem(menu, OPEN, 0)
        user.SetForegroundWindow(window)  # without this, the menu doesn't go away when you click next to it
        chosen = user.TrackPopupMenu(menu, 0x0180, x, y, 0, window, None)  # give back what was chosen
        user.PostMessageW(window, WM_NULL, 0, 0)
        user.DestroyMenu(menu)
        if chosen:
            self._choose(chosen)
