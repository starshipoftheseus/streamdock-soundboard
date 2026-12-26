"""Press keys and type text in the window in front, with Windows' SendInput."""
import ctypes
import time
from ctypes import wintypes
from typing import NamedTuple

from . import UserError

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 1, 2, 4
ULONG_PTR = ctypes.c_size_t
TAP_SECONDS = 0.03   # games look at the keyboard once per frame, so a press of no length is missed
BATCH = 32           # characters typed at a time, so slow programs can keep up
BATCH_SECONDS = 0.01


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _UNION)]


class Key(NamedTuple):
    name: str
    vk: int
    extended: bool = False   # the keys that share a scan code with another one, like the arrows and the number pad


def _table():
    keys, other_names = {}, {}

    def add(name, vk, *aliases, extended=False):
        keys[name] = Key(name, vk, extended)
        other_names.update(dict.fromkeys(aliases, name))

    add("ctrl", 0x11, "control", "strg")
    add("shift", 0x10)
    add("alt", 0x12)
    add("win", 0x5B, "windows", "cmd", "super", extended=True)
    add("lctrl", 0xA2, "leftctrl")
    add("rctrl", 0xA3, "rightctrl", extended=True)
    add("lshift", 0xA0, "leftshift")
    add("rshift", 0xA1, "rightshift")
    add("lalt", 0xA4, "leftalt")
    add("ralt", 0xA5, "rightalt", "altgr", extended=True)
    add("lwin", 0x5B, "leftwin", extended=True)
    add("rwin", 0x5C, "rightwin", extended=True)
    for c in "abcdefghijklmnopqrstuvwxyz0123456789":
        add(c, ord(c.upper()))
    for n in range(1, 25):
        add(f"f{n}", 0x6F + n)
    add("enter", 0x0D, "return")
    add("esc", 0x1B, "escape")
    add("tab", 0x09)
    add("space", 0x20, "spacebar")
    add("backspace", 0x08)
    add("delete", 0x2E, "del", extended=True)
    add("insert", 0x2D, "ins", extended=True)
    add("home", 0x24, extended=True)
    add("end", 0x23, extended=True)
    add("pageup", 0x21, "pgup", extended=True)
    add("pagedown", 0x22, "pgdn", "pgdown", extended=True)
    for name, vk in (("up", 0x26), ("down", 0x28), ("left", 0x25), ("right", 0x27)):
        add(name, vk, f"arrow{name}", f"{name}arrow", extended=True)
    add("printscreen", 0x2C, "prtsc", "prtscn", extended=True)
    add("pause", 0x13, "break")
    add("capslock", 0x14)
    add("numlock", 0x90, extended=True)
    add("scrolllock", 0x91)
    add("menu", 0x5D, "apps", "contextmenu", extended=True)
    for n in range(10):
        add(f"numpad{n}", 0x60 + n, f"num{n}")
    add("multiply", 0x6A, "numpadmultiply")
    add("add", 0x6B, "numpadadd", "numpadplus")
    add("subtract", 0x6D, "numpadsubtract", "numpadminus")
    add("decimal", 0x6E, "numpaddecimal")
    add("divide", 0x6F, "numpaddivide", extended=True)
    add("numpadenter", 0x0D, extended=True)
    add("playpause", 0xB3, "play-pause", extended=True)
    add("nexttrack", 0xB0, "next-track", extended=True)
    add("previoustrack", 0xB1, "previous-track", "prevtrack", extended=True)
    add("stopmedia", 0xB2, "stop-media", "mediastop", extended=True)
    add("mute", 0xAD, "volumemute", "volume-mute", extended=True)
    add("volumedown", 0xAE, "volume-down", extended=True)
    add("volumeup", 0xAF, "volume-up", extended=True)
    # "+" joins the keys, so that one only exists as a word
    add("plus", 0xBB, "equals", "=")
    add("minus", 0xBD, "-")
    add("comma", 0xBC, ",")
    add("period", 0xBE, ".", "dot")
    add("slash", 0xBF, "/")
    add("backslash", 0xDC, "\\")
    add("semicolon", 0xBA, ";")
    add("quote", 0xDE, "'", "apostrophe")
    add("backquote", 0xC0, "`", "grave")
    add("leftbracket", 0xDB, "[")
    add("rightbracket", 0xDD, "]")
    return keys, other_names


KEYS, ALIASES = _table()
ALLOWED = ("ctrl, shift, alt, win (or lctrl, rctrl, altgr and so on), a-z, 0-9, f1-f24, enter, esc, tab, space, "
           "backspace, delete, insert, home, end, pageup, pagedown, up, down, left, right, printscreen, pause, capslock, "
           "numpad0-numpad9, multiply, add, subtract, decimal, divide, numpadenter, playpause, nexttrack, previoustrack, "
           "stopmedia, mute, volumeup, volumedown, plus, minus, comma, period, slash, backslash, semicolon, quote, "
           "backquote, leftbracket, rightbracket")


def names():
    """Every key name the editor may offer."""
    return list(KEYS)


def parse(text):
    """"ctrl+shift+m" -> the list of keys, in the order to press them."""
    if not isinstance(text, str) or not text.strip():
        raise UserError("No keys given. Write something like ctrl+shift+m.")
    keys = []
    for part in text.split("+"):
        word = part.strip().lower()
        if not word:
            raise UserError(f'"{text}" has a + with no key next to it. For the + key itself write plus, like ctrl+plus.')
        key = KEYS.get(ALIASES.get(word, word))
        if not key:
            several = " Only one combination fits here; for several, use a macro." if any(c in word for c in ", ;") else ""
            raise UserError(f'There is no key called "{part.strip()}".{several} You can use: {ALLOWED}.')
        if key in keys:
            raise UserError(f'"{part.strip()}" is in "{text}" twice.')
        keys.append(key)
    return keys


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_user32.SendInput.restype = wintypes.UINT
_user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
_user32.MapVirtualKeyW.restype = wintypes.UINT


def _send(events):
    """The only place that really presses anything (tests replace it). Returns how many events Windows took."""
    return _user32.SendInput(len(events), (INPUT * len(events))(*events), ctypes.sizeof(INPUT))


def _event(vk=0, scan=0, flags=0):
    return INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags))


def _key_event(key, up=False):
    # Games ignore presses without a scan code. Windows gives the wrong one for Print Screen and none that works for Pause.
    scan = {"printscreen": 0x37, "pause": 0}.get(key.name)
    if scan is None:
        scan = _user32.MapVirtualKeyW(key.vk, 0) & 0xFF
    return _event(key.vk, scan, (KEYEVENTF_EXTENDEDKEY if key.extended else 0) | (KEYEVENTF_KEYUP if up else 0))


def _insert(events):
    if _send(events) < len(events):
        raise UserError("Windows didn't accept the key presses. The window in front may be running as administrator "
                        "(or the PC is locked).")


def down(keys):
    try:
        _insert([_key_event(k) for k in keys])
    except UserError:
        _send([_key_event(k, up=True) for k in reversed(keys)])  # some may have gone through: don't leave them stuck
        raise


def up(keys):
    _insert([_key_event(k, up=True) for k in reversed(keys)])


def tap(keys):
    down(keys)
    try:
        time.sleep(TAP_SECONDS)
    finally:
        up(keys)


def _character_events(char):
    if char in "\n\t":
        key = KEYS["enter" if char == "\n" else "tab"]
        return [_key_event(key), _key_event(key, up=True)]
    raw = char.encode("utf-16-le", "surrogatepass")   # an emoji is two units, which must stay together
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    return [_event(scan=u, flags=KEYEVENTF_UNICODE | flag) for u in units for flag in (0, KEYEVENTF_KEYUP)]


def type_text(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for start in range(0, len(text), BATCH):
        if start:
            time.sleep(BATCH_SECONDS)
        _insert([event for char in text[start:start + BATCH] for event in _character_events(char)])


# ---- the mouse
BUTTONS = {"left": (2, 4, 0), "right": (8, 16, 0), "middle": (32, 64, 0), "back": (128, 256, 1), "forward": (128, 256, 2)}  # down, up, which
WHEEL, NOTCH = {"scroll": 0x800, "scroll-side": 0x1000}, 120


def _mouse(flags, data=0):
    return INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dwFlags=flags, mouseData=data & 0xFFFFFFFF))


def mouse_place():
    point = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def move_mouse(x, y):
    if not _user32.SetCursorPos(int(x), int(y)):
        raise UserError("Windows didn't let us move the mouse.")
    time.sleep(TAP_SECONDS)


def _button(name):
    """Windows takes the real buttons here. For left-handed people, who swapped them, "left" is the right one."""
    if name in ("left", "right") and _user32.GetSystemMetrics(23):  # SM_SWAPBUTTON
        name = "right" if name == "left" else "left"
    return BUTTONS[name]


def click(button="left", times=1):
    press, release, which = _button(button)
    for _ in range(times):
        _insert([_mouse(press, which)])
        try:
            time.sleep(TAP_SECONDS)
        finally:
            _insert([_mouse(release, which)])
        time.sleep(TAP_SECONDS)


def drag(button, x, y):
    press, release, which = _button(button)
    _insert([_mouse(press, which)])
    try:
        fx, fy = mouse_place()
        for n in range(1, 11):  # in small moves: many programs don't notice a jump
            move_mouse(fx + (x - fx) * n / 10, fy + (y - fy) * n / 10)
    finally:
        _insert([_mouse(release, which)])


def scroll(notches, sideways=False):
    _insert([_mouse(WHEEL["scroll-side" if sideways else "scroll"], round(notches * NOTCH))])
