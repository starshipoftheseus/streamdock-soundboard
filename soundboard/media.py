"""What other programs on this PC are playing, and how to tell them to play: Windows' own media controls, the ones behind
the media keys and the little player in the volume pop-up.

They are WinRT objects. Those can be used with ctypes alone: a pointer to a table of functions, called by their number
in it. The numbers and ids come from Windows' own description of them (Windows.Media.Control)."""
import ctypes
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from ctypes import POINTER, byref, c_int32, c_ubyte, c_uint32, c_void_p

STATES = ("closed", "opened", "changing", "stopped", "playing", "paused")
MANAGER = "Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager"
MANAGER_FACTORY, ASYNC_INFO = "2050c4ee-11a0-57de-aed7-c97c70338245", "00000036-0000-0000-c000-000000000046"
WAIT_S = 5
log = logging.getLogger("media")
thread = ThreadPoolExecutor(1, thread_name_prefix="media")  # WinRT wants to be set up in each thread that uses it


def check(result):
    if result < 0:
        raise OSError(f"Windows' media controls answered with error {result & 0xFFFFFFFF:08X}")


def guid(text):
    return (c_ubyte * 16)(*uuid.UUID(text).bytes_le)


class Object:
    """A WinRT object. Lets go of it when it's no longer used."""

    def __init__(self, pointer):
        self.pointer = pointer

    def __del__(self):
        if self.pointer:
            self._function(2, ctypes.c_ulong)(self.pointer)

    def _function(self, number, result, *kinds):
        table = ctypes.cast(self.pointer, POINTER(POINTER(c_void_p))).contents
        return ctypes.WINFUNCTYPE(result, c_void_p, *kinds)(table[number])

    def get(self, number, kind=c_void_p, *given):
        """Call function `number`, which writes its answer in the last place it's given."""
        answer = kind()
        check(self._function(number, ctypes.c_long, *(type(g) for g in given), POINTER(kind))(self.pointer, *given, byref(answer)))
        return answer.value

    def object(self, number, *given):
        pointer = self.get(number, c_void_p, *given)
        return Object(pointer) if pointer else None

    def query(self, wanted):
        """The same thing with another table of functions."""
        pointer = c_void_p()
        check(self._function(0, ctypes.c_long, c_void_p, c_void_p)(self.pointer, byref(guid(wanted)), byref(pointer)))
        return Object(pointer.value)

    def text(self, number):
        strings, handle, length = ctypes.windll.combase, c_void_p(self.get(number)), c_uint32()
        strings.WindowsGetStringRawBuffer.restype = c_void_p
        try:
            start = strings.WindowsGetStringRawBuffer(handle, byref(length))
            return ctypes.wstring_at(start, length.value) if start else ""
        finally:
            strings.WindowsDeleteString(handle)

    def wait(self, kind=None):
        """This is something that takes a while: wait for it. Returns an object, or a value of this kind."""
        progress, end = self.query(ASYNC_INFO), time.monotonic() + WAIT_S
        while (state := progress.get(7, c_int32)) == 0:
            if time.monotonic() > end:
                raise OSError("Windows' media controls don't answer")
            time.sleep(0.005)
        if state != 1:
            raise OSError("Windows' media controls gave up")
        return self.get(8, kind) if kind else self.object(8)


def _players():
    combase = ctypes.windll.combase
    combase.RoInitialize(1)  # more than once is fine
    name, factory, wanted = c_void_p(), c_void_p(), guid(MANAGER_FACTORY)
    check(combase.WindowsCreateString(ctypes.c_wchar_p(MANAGER), len(MANAGER), byref(name)))
    try:
        check(combase.RoGetActivationFactory(name, byref(wanted), byref(factory)))
    finally:
        combase.WindowsDeleteString(name)
    found = Object(factory.value).object(6).wait().object(7)
    return [found.object(6, c_uint32(n)) for n in range(found.get(7, c_uint32))]


def _look():
    seen = []
    for player in _players():
        try:
            state, about = player.object(9).get(7, c_int32), player.object(7).wait()
            seen.append({"app": player.text(6), "state": STATES[state] if state < len(STATES) else "?",
                         "title": about.text(6) if about else "", "artist": about.text(9) if about else ""})
        except OSError as e:  # it was closed just now
            log.debug("%s", e)
    return seen


def _press_play(app):
    for player in _players():
        if app in player.text(6).lower():
            return bool(player.object(10).wait(c_ubyte))
    return False


def playing():
    """[{"app", "state", "title", "artist"}] of every program that plays something or could. Not in the event loop:
    it can take a moment."""
    try:
        return thread.submit(_look).result(WAIT_S * 2)
    except (OSError, TimeoutError, AttributeError) as e:  # AttributeError: this Windows doesn't have it
        log.info("can't see what's playing: %s", e)
        return []


def play(app):
    """Tell the program with this in its id to play on. True if it said yes, which doesn't mean that it does it."""
    try:
        return thread.submit(_press_play, app).result(WAIT_S * 2)
    except (OSError, TimeoutError, AttributeError) as e:
        log.info("can't press play in %s: %s", app, e)
        return False
