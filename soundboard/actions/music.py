"""Playlists from Spotify, Apple Music and YouTube.

None of them has an official way for a small program to say "play this". What works, as of December 2026:
- YouTube: an address that opens the first video of a playlist. Whether it may start with sound is up to the browser.
- Spotify: a link to its app with ?autoplay=true, which Spotify doesn't document.
- Apple Music: a link to its app only shows the playlist, so after that its Play button has to be pressed.
Everything is played by that app or the browser, on this PC."""
import asyncio
import re
import subprocess
from typing import NamedTuple
from urllib.parse import parse_qs, quote, unquote, urlsplit

import aiohttp

from .. import UserError, media, windows
from ..action import Action, Field
from .pc import open_target

HELP = 'In the app or on the website, choose "Share" and then "Copy link". Spotify, Apple Music, YouTube and YouTube Music work.'
SHORT = ("spotify.link", "spotify.app.link")
SPOTIFY = r"(playlist|album|artist|track|show|episode)"
START_S = 30  # how long an app may take to open
NOTE_S = 6


class Link(NamedTuple):
    service: str
    color: str
    web: str           # what opens in the browser
    app: str = ""      # what opens in the app, if it's there
    scheme: str = ""   # the kind of address that tells whether it is


def _spotify(kind, ident):
    return Link("Spotify", "#1DB954", f"https://open.spotify.com/{kind}/{ident}", f"spotify:{kind}:{ident}?autoplay=true", "spotify")


def _apple(path, song):
    place = f"music.apple.com{quote(unquote(path))}" + (f"?i={song}" if song else "")
    return Link("Apple Music", "#FA2D48", f"https://{place}", f"music://{place}", "music")


def _youtube(ident, video, music):
    """Playlists start at their first video, wherever the link was copied. Except for those that only their owner can see
    and mixes, which YouTube makes up on the spot: they need a video to start with."""
    name, color = ("YouTube Music", "#FF0000") if music else ("YouTube", "#FF0000")
    site = f"https://{'music' if music else 'www'}.youtube.com"
    if ident.startswith("RD") and not video and len(ident) == 13:
        video = ident[2:]
    if video and (not ident or ident in ("LL", "WL", "LM") or ident.startswith("RD")):
        return Link(name, color, f"{site}/watch?v={video}" + (f"&list={ident}" if ident else ""))
    return Link(name, color, f"{site}/watch?list={ident}" if music else f"{site}/playlist?list={ident}&playnext=1")


def read(text):
    """What a link leads to. None if that takes a look on the internet first (Spotify's short links)."""
    text = text.strip().strip("<>\"'")
    if found := re.fullmatch(rf"spotify:(?:user:[^:]+:)?{SPOTIFY}:([A-Za-z0-9]+)(?:\?.*)?", text):
        return _spotify(*found.groups())
    try:
        url = urlsplit(text if "://" in text else f"https://{text}")
        host, asked = (url.hostname or "").removeprefix("www."), {k: v[0] for k, v in parse_qs(url.query).items()}
    except ValueError:
        host, asked = "", {}
    if host and url.scheme in ("http", "https"):
        if host in SHORT:
            return None
        if host in ("open.spotify.com", "play.spotify.com") and (found := re.search(rf"/{SPOTIFY}/([A-Za-z0-9]+)/?$", url.path)):
            return _spotify(*found.groups())
        if host in ("music.apple.com", "embed.music.apple.com", "geo.music.apple.com") and re.search(
                r"/(playlist|album|song|station|library)/(.+/)?[A-Za-z0-9._-]+/?$", url.path):
            return _apple(url.path, re.sub(r"\D", "", asked.get("i", "")))
        if host in ("youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"):
            ident, video = asked.get("list", ""), url.path.strip("/") if host == "youtu.be" else asked.get("v", "")
            if found := re.fullmatch(r"/browse/VL([\w-]+)/?", url.path):
                ident = found[1]
            if (ident or video) and re.fullmatch(r"[\w-]*", ident, re.ASCII) and re.fullmatch(r"([\w-]{11})?", video, re.ASCII):
                return _youtube(ident, video, host == "music.youtube.com")
    raise UserError("This isn't a link to a playlist, album or song on Spotify, Apple Music or YouTube. " + HELP)


async def follow(short):
    """Where a short link leads."""
    url = short.strip() if "://" in short else f"https://{short.strip()}"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            for _ in range(4):
                async with session.get(url, allow_redirects=False) as reply:  # only the address is wanted, not the page
                    url = reply.headers.get("Location", "")
                if link := read(url):
                    return link
    except (aiohttp.ClientError, TimeoutError, ValueError, UserError):
        pass
    raise UserError("This short link couldn't be followed. Open it, and copy the playlist's own link from there.")


# Apple Music's window is worked the way a screen reader does it. The button of the page that was open before is still
# there for a moment, so a button with the same id only counts after a while.
PRESS_PLAY = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$ae = [System.Windows.Automation.AutomationElement]
function Find-Button {
  $app = Get-Process AppleMusic -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
  if (-not $app) { return }
  foreach ($id in 'PlayButtonElement', 'PlayButton') {
    $is = New-Object System.Windows.Automation.PropertyCondition($ae::AutomationIdProperty, $id)
    $button = $ae::FromHandle($app.MainWindowHandle).FindFirst([System.Windows.Automation.TreeScope]::Descendants, $is)
    if ($button -and $button.Current.IsEnabled) { return $button }
  }
}
$old = Find-Button
$before = if ($old) { $old.GetRuntimeId() -join '.' } else { '' }
Start-Process $env:SOUNDBOARD_LINK
$began = Get-Date
while (((Get-Date) - $began).TotalSeconds -lt [int]$env:SOUNDBOARD_SECONDS) {
  Start-Sleep -Milliseconds 300
  try {
    $button = Find-Button
    if ($button -and (($button.GetRuntimeId() -join '.') -ne $before -or ((Get-Date) - $began).TotalSeconds -gt 4)) {
      $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
      exit 0
    }
  } catch { }
}
exit 3
"""


def open_and_press_play(address):
    """Show something in Apple Music and press its Play button. True if there was one."""
    try:
        return windows.powershell(PRESS_PLAY, START_S + 15, SOUNDBOARD_LINK=address, SOUNDBOARD_SECONDS=str(START_S)) == 0
    except (OSError, subprocess.SubprocessError):
        return False


class Playlist(Action):
    id, name, category, icon, color = "playlist", "Play a playlist", "Sound", "list", "#1DB954"
    description = "Start a playlist, album or song on Spotify, Apple Music or YouTube. It plays on this PC, in that app or your browser."
    fields = [Field("link", "text", "Link", required=True, help=HELP)]
    _working = None

    @classmethod
    def check(cls, settings):
        read(settings["link"])

    def _look(self, _page, _busy):
        link = read(self.settings["link"])
        return {"label": link.service, "color": link.color} if link else {"label": "Spotify"}

    async def press(self):
        if not self.key:  # a macro waits for it, and whoever tries it out hears what goes wrong
            await self._play()
            return
        if self._working:
            self._working.cancel()
        self._working = self.start(self._play())

    async def _play(self):
        link = read(self.settings["link"]) or await follow(self.settings["link"])
        if not link.app:
            await asyncio.to_thread(open_target, link.web)
        elif not await asyncio.to_thread(windows.opens, link.scheme):
            await asyncio.to_thread(open_target, link.web)
            await self._say("Press play", "in the browser")
        elif link.scheme == "music":
            self.show(on=True)
            try:
                pressed = await asyncio.to_thread(open_and_press_play, link.app)
            finally:
                self.show(on=None)
            if not pressed:
                await self._say("Press play", "in Apple Music")
        else:
            was_open = any(name.lower() == "spotify.exe" for name in await asyncio.to_thread(windows.programs))
            await asyncio.to_thread(open_target, link.app)
            if not was_open:
                await self._nudge()

    async def _nudge(self):
        """Spotify, when it had to be opened first, sometimes shows the playlist but doesn't start it. Only then: when it
        was open already, this could start whatever played before instead."""
        paused = 0
        for _ in range(START_S):
            await asyncio.sleep(1)
            states = [p["state"] for p in await asyncio.to_thread(media.playing) if "spotify" in p["app"].lower()]
            if "playing" in states:
                return
            paused = paused + 1 if "paused" in states else 0
            if paused == 5:
                await asyncio.to_thread(media.play, "spotify")
                return

    async def _say(self, text, note):
        if not self.key:
            return
        self.show(text=text, note=note)
        try:
            await asyncio.sleep(NOTE_S)
        finally:
            self.show(text=None, note=None)
