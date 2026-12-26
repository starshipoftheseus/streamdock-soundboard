"""Keys that only show things: the time and how busy the PC is."""
import asyncio
import ctypes
from ctypes import wintypes
from datetime import datetime

from ..action import Action, Field

CATEGORY = "Information"
SYSTEM_SECONDS = 2


def clock_look(now, format="24", seconds=False, date=True):
    """What the clock key says at a given moment: (text, note)."""
    hour = f"{now.hour % 12 or 12}" if format == "12" else f"{now.hour:02}"
    text = f"{hour}:{now.minute:02}" + (f":{now.second:02}" if seconds else "")
    note = [("AM" if now.hour < 12 else "PM")] if format == "12" else []
    if date:
        note.append(f"{now:%a} {now.day} {now:%b}")
    return text, " ".join(note) or None


class Clock(Action):
    id, name, category = "clock", "Clock", CATEGORY
    description = "Show the time and the date."
    icon, color = "clock", "#5DADE2"
    side, step = True, False
    fields = (
        Field("format", "choice", "Time format", "24", options=(("24", "24-hour"), ("12", "12-hour"))),
        Field("seconds", "bool", "Show seconds"),
        Field("date", "bool", "Show the date", True),
    )

    async def shown(self):
        last = None
        while True:
            now = datetime.now()
            look = clock_look(now, **self.settings)
            if look != last:
                last = look
                self.show(text=look[0], note=look[1])
            # wake just after the next second; never longer, so a changed clock or a PC back from sleep is right at once
            await asyncio.sleep(1.01 - now.microsecond / 1e6)


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                *((name, ctypes.c_ulonglong) for name in (
                    "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                    "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual"))]


def cpu_times():
    """(idle, total) processor time since Windows started."""
    idle, kernel, user = (wintypes.FILETIME() for _ in range(3))
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        raise ctypes.WinError()
    idle, kernel, user = ((t.dwHighDateTime << 32) | t.dwLowDateTime for t in (idle, kernel, user))
    return idle, kernel + user  # Windows counts idle time as part of kernel time


def cpu_percent(before, now):
    idle, total = now[0] - before[0], now[1] - before[1]
    return round(min(max(1 - idle / total, 0), 1) * 100) if total > 0 else 0


def memory_percent():
    status = _MemoryStatus(dwLength=ctypes.sizeof(_MemoryStatus))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError()
    return status.dwMemoryLoad


class System(Action):
    id, name, category = "system", "PC load", CATEGORY
    description = "Show how busy the processor and the memory are."
    icon, color = "gauge", "#5DADE2"
    side, step = True, False
    fields = (
        Field("what", "choice", "Show", "both", help="CPU is the processor, RAM is the memory.",
              options=(("cpu", "CPU"), ("memory", "Memory"), ("both", "Both"))),
    )

    async def shown(self):
        what, before = self.settings["what"], cpu_times()
        await asyncio.sleep(0.5)  # processor load is measured between two moments
        while True:
            now = cpu_times()
            cpu, memory = f"CPU {cpu_percent(before, now)}%", f"RAM {memory_percent()}%"
            before = now
            if what == "both":
                self.show(text=cpu, note=memory)
            else:
                self.show(text=cpu if what == "cpu" else memory, note=None)
            await asyncio.sleep(SYSTEM_SECONDS)
