"""Keys that only show things: the time and how busy the PC is."""
import asyncio
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
from functools import lru_cache

import aiohttp

from .. import UserError
from ..action import Action, Field

CATEGORY = "Information"
SYSTEM_SECONDS = 2


PLACES = {  # Windows' names for time zones; it knows about summer time in each
    "Auckland": "New Zealand Standard Time", "Sydney": "AUS Eastern Standard Time", "Melbourne": "AUS Eastern Standard Time",
    "Brisbane": "E. Australia Standard Time", "Adelaide": "Cen. Australia Standard Time", "Perth": "W. Australia Standard Time",
    "Tokyo": "Tokyo Standard Time", "Seoul": "Korea Standard Time", "Beijing": "China Standard Time", "Hong Kong": "China Standard Time",
    "Singapore": "Singapore Standard Time", "Manila": "Singapore Standard Time", "Bangkok": "SE Asia Standard Time", "Jakarta": "SE Asia Standard Time",
    "Mumbai": "India Standard Time", "Karachi": "Pakistan Standard Time", "Dubai": "Arabian Standard Time", "Istanbul": "Turkey Standard Time",
    "Moscow": "Russian Standard Time", "Nairobi": "E. Africa Standard Time", "Cairo": "Egypt Standard Time", "Athens": "GTB Standard Time",
    "Helsinki": "FLE Standard Time", "Johannesburg": "South Africa Standard Time", "Lagos": "W. Central Africa Standard Time",
    "Berlin": "W. Europe Standard Time", "Paris": "Romance Standard Time", "Madrid": "Romance Standard Time", "London": "GMT Standard Time",
    "UTC": "UTC", "Sao Paulo": "E. South America Standard Time", "Buenos Aires": "Argentina Standard Time", "Halifax": "Atlantic Standard Time",
    "New York": "Eastern Standard Time", "Toronto": "Eastern Standard Time", "Chicago": "Central Standard Time",
    "Mexico City": "Central Standard Time (Mexico)", "Denver": "Mountain Standard Time", "Phoenix": "US Mountain Standard Time",
    "Los Angeles": "Pacific Standard Time", "Vancouver": "Pacific Standard Time", "Anchorage": "Alaskan Standard Time", "Honolulu": "Hawaiian Standard Time"}


class _Zone(ctypes.Structure):
    _fields_ = [("rules", ctypes.c_byte * 172), ("name", ctypes.c_wchar * 128), ("fixed", ctypes.c_byte)]


@lru_cache
def _zone(name):
    zone, n = _Zone(), 0
    while ctypes.windll.advapi32.EnumDynamicTimeZoneInformation(n, ctypes.byref(zone)) == 0:
        if zone.name == name:
            return zone
        n += 1
    raise UserError("This Windows doesn't know the time there.")


def time_in(place, now=None):
    """The time in one of PLACES, or here."""
    if place not in PLACES:
        return now.astimezone().replace(tzinfo=None) if now else datetime.now()
    now = now or datetime.now(timezone.utc)
    utc = wintypes.WORD * 8
    given, there = utc(now.year, now.month, 0, now.day, now.hour, now.minute, now.second, 0), utc()
    if not ctypes.windll.kernel32.SystemTimeToTzSpecificLocalTimeEx(ctypes.byref(_zone(PLACES[place])), ctypes.byref(given), ctypes.byref(there)):
        raise ctypes.WinError()
    return datetime(there[0], there[1], there[3], there[4], there[5], there[6], now.microsecond)


def clock_look(now, format="24", seconds=False, date=True, place="here"):
    """What the clock key says at a given moment: (text, note)."""
    hour = f"{now.hour % 12 or 12}" if format == "12" else f"{now.hour:02}"
    text = f"{hour}:{now.minute:02}" + (f":{now.second:02}" if seconds else "")
    note = [("AM" if now.hour < 12 else "PM")] if format == "12" else []
    if place != "here":
        note.append(place)
    if date:
        note.append(f"{now:%a}" if place != "here" else f"{now:%a} {now.day} {now:%b}")
    return text, " ".join(note) or None


class Clock(Action):
    id, name, category = "clock", "Clock", CATEGORY
    description = "Show the time and the date, here or somewhere else."
    icon, color = "clock", "#5DADE2"
    side, step = True, False
    fields = (
        Field("format", "choice", "Time format", "24", options=(("24", "24-hour"), ("12", "12-hour"))),
        Field("seconds", "bool", "Show seconds"),
        Field("date", "bool", "Show the date", True, help="For another place: the day of the week."),
        Field("place", "choice", "Where", options=(("here", "Here"), *((name, name) for name in sorted(PLACES)))),
    )

    async def shown(self):
        last = None
        while True:
            now = time_in(self.settings["place"])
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


SKY = {0: "Clear", 1: "Mostly clear", 2: "Some clouds", 3: "Cloudy", 45: "Fog", 48: "Fog", 51: "Drizzle", 53: "Drizzle", 55: "Drizzle",
       56: "Icy drizzle", 57: "Icy drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Icy rain", 67: "Icy rain",
       71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow", 80: "Showers", 81: "Showers", 82: "Heavy showers",
       85: "Snow showers", 86: "Snow showers", 95: "Thunder", 96: "Hail", 99: "Hail"}
WEATHER_S, AGAIN_S = 900, 60


class Weather(Action):
    id, name, category = "weather", "Weather", CATEGORY
    description = "Shows the weather somewhere. It comes from open-meteo.com, which gets to see the name of the place."
    icon, color = "sun", "#F39C12"
    side, step = True, False
    fields = (
        Field("place", "text", "Place", required=True, help='A town, like "Oslo". If there are several: with the country, like "Perth, Australia".'),
        Field("unit", "choice", "Degrees", options=(("celsius", "Celsius"), ("fahrenheit", "Fahrenheit"))),
    )

    async def shown(self):
        spot = None
        while True:
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
                    spot = spot or await self._find(session)
                    now = (await self._ask(session, "https://api.open-meteo.com/v1/forecast", latitude=spot["latitude"], longitude=spot["longitude"],
                                           current="temperature_2m,weather_code", temperature_unit=self.settings["unit"]))["current"]
                self.show(text=f"{spot['name']}\n{round(now['temperature_2m'])}°", note=SKY.get(now["weather_code"]))
                wait = WEATHER_S
            except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError):
                self.show(note="No weather now")
                wait = AGAIN_S
            await asyncio.sleep(wait)

    @staticmethod
    async def _ask(session, url, **asked):
        async with session.get(url, params=asked) as reply:
            reply.raise_for_status()
            return await reply.json()

    async def _find(self, session):
        name, _, country = (part.strip() for part in self.settings["place"].partition(","))
        country = {"uk": "gb", "usa": "us", "america": "us", "u.s.": "us", "u.k.": "gb"}.get(country.lower(), country.lower())
        found = (await self._ask(session, "https://geocoding-api.open-meteo.com/v1/search", name=name, count=10)).get("results") or []
        fits = [f for f in found if country in (str(f.get(k, "")).lower() for k in ("country", "country_code", "admin1"))] if country else found
        if not fits:
            raise UserError(f"There is no weather for {self.settings['place']}. Try the nearest bigger town.")
        return fits[0]
