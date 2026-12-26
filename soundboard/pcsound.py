"""How loud this PC, its microphone and each program are: what Windows' own volume mixer changes. COM objects, used the
same way as those in media.py; the numbers come from Windows' headers (mmdeviceapi.h, endpointvolume.h, audiopolicy.h)."""
import ctypes
import os
from ctypes import byref, c_float, c_int, c_uint32, c_void_p

from . import UserError, windows
from .media import Object, check, guid, thread

ENUMERATOR, I_ENUMERATOR = "bcde0395-e52f-467c-8e3d-c4579291692e", "a95664d2-9614-4f35-a746-de8db63617e6"
I_ENDPOINT_VOLUME, I_SESSIONS = "5cdf2c82-841e-4546-9722-0cf74078229a", "77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f"
I_SESSION, I_SESSION_VOLUME = "bfb7ff88-7239-4fc9-8fa2-07c950be9c6d", "87ce5498-68d6-44e5-9215-6da47ef883d8"
NOBODY = c_void_p()  # who made the change: nobody needs to know


class _Volume:
    """Something with a volume. The two kinds have the same functions in different places."""

    def __init__(self, thing, setter, getter, mute, muted):
        self.thing, self.places = thing, (setter, getter, mute, muted)

    def get(self):
        return round(self.thing.get(self.places[1], c_float) * 100), bool(self.thing.get(self.places[3], c_int))

    def set(self, percent=None, muted=None):
        if percent is not None:
            check(self.thing._function(self.places[0], ctypes.c_long, c_float, c_void_p)(self.thing.pointer, percent / 100, NOBODY))
        if muted is not None:
            check(self.thing._function(self.places[2], ctypes.c_long, c_int, c_void_p)(self.thing.pointer, muted, NOBODY))


def _device(what, wanted):
    """The microphone, or what this PC plays on."""
    ole, pointer = ctypes.windll.ole32, c_void_p()
    ole.CoInitializeEx(None, 0)  # more than once is fine
    check(ole.CoCreateInstance(byref(guid(ENUMERATOR)), None, 23, byref(guid(I_ENUMERATOR)), byref(pointer)))
    try:
        device = Object(pointer.value).object(4, c_int(what == "microphone"), c_int(0))
    except OSError:
        raise UserError("This PC has no microphone." if what == "microphone" else "This PC has nothing to play sound on.") from None
    return device.object(3, ctypes.cast(guid(wanted), c_void_p), c_int(23), c_void_p())


def _find(what, program):
    if what != "program":
        return [_Volume(_device(what, I_ENDPOINT_VOLUME), 7, 9, 14, 15)]
    sessions, found = _device("speakers", I_SESSIONS).object(5), []
    wanted = windows.program_name(program)
    for n in range(sessions.get(3, c_int)):
        session = sessions.object(4, c_int(n))
        if windows.program_of(session.query(I_SESSION).get(14, c_uint32)) == wanted:
            found.append(_Volume(session.query(I_SESSION_VOLUME), 3, 4, 5, 6))
    return found


def _change(what, program, how, amount):
    found = _find(what, program)
    if not found:
        raise UserError(f"{program} isn't playing anything now, so Windows has no volume for it.")
    percent, muted = found[0].get()
    if how == "mute":
        muted = not muted
    elif how != "look":
        percent = min(max({"set": amount, "up": percent + amount, "down": percent - amount}[how], 0), 100)
        muted = False if how == "up" else None
    if how != "look":
        for one in found:
            one.set(None if how == "mute" else percent, muted)
    return found[0].get()


def change(what, program="", how="look", amount=0):
    """`what`: speakers, microphone or program. `how`: up, down, set, mute (on and off) or look. Returns what it is now:
    (percent, muted). Not in the event loop: it can take a moment."""
    if os.name != "nt":
        raise UserError("This only works on Windows.")
    try:
        return thread.submit(_change, what, program, how, amount).result(10)
    except (OSError, TimeoutError) as e:
        raise UserError(f"Windows didn't let us change that volume ({e}).") from None
