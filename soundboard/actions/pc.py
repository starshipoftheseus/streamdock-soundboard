"""Actions that work the PC: keys, typing, media buttons, opening things, commands and web requests."""
import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

import aiohttp

from .. import ROOT, UserError, pcsound, windows, winput
from ..action import Action, Field

log = logging.getLogger("pc")
CATEGORY = "Keyboard and PC"
COMMAND_SECONDS = 60
WEB_SECONDS = 10
REPLY_LENGTH = 60


class Hotkey(Action):
    id, name, category = "hotkey", "Hotkey", CATEGORY
    description = "Press a key or a key combination, like ctrl+shift+m."
    icon, color = "keyboard", "#8E44AD"
    fields = (
        Field("keys", "hotkey", "Keys", required=True,
              help="Join keys with +, like ctrl+shift+m, win+d or f13. For the + key write plus."),
        Field("hold", "bool", "Hold while pressed",
              help="Keep the keys down as long as the deck key is down, like push-to-talk. In a macro they are just tapped."),
    )
    _held = None

    async def press(self):
        keys = winput.parse(self.settings["keys"])
        if not (self.settings["hold"] and self.key):
            await asyncio.to_thread(winput.tap, keys)
            return
        # Not in a thread: a quick release() must not get in before the keys are noted as held
        self._let_go()
        winput.down(keys)
        self._held = keys

    async def release(self):
        self._let_go()

    def _let_go(self):
        keys, self._held = self._held, None
        if keys:
            winput.up(keys)

    def close(self):
        try:
            self._let_go()
        except UserError as e:
            log.warning("could not let go of %s: %s", self.settings["keys"], e)
        super().close()


class TypeText(Action):
    id, name, category = "type", "Type text", CATEGORY
    description = "Type a piece of text into the window in front."
    icon, color = "text", "#5D6D7E"
    fields = (
        Field("text", "text", "Text", multiline=True, required=True,
              help="Typed as it is, also emoji. A new line presses Enter."),
        Field("enter", "bool", "Press Enter afterwards", help="Handy for sending a chat message."),
    )

    async def press(self):
        await asyncio.to_thread(winput.type_text, self.settings["text"] + ("\n" if self.settings["enter"] else ""))


class Mouse(Action):
    id, name, category = "mouse", "Mouse", CATEGORY
    description = "Click, drag, scroll or move the mouse."
    icon, color = "burst", "#5D6D7E"
    _click, _to = {"what": ["click", "double", "drag"]}, {"what": ["click", "double", "move", "drag"]}
    fields = (
        Field("what", "choice", "Do what", options=(("click", "Click"), ("double", "Double-click"), ("move", "Move"), ("drag", "Drag"),
              ("scroll", "Scroll"), ("scroll-side", "Scroll sideways"), ("place", "Show where the mouse is, on the key")),
              help="To find the numbers for a place: choose the last one, put the mouse there and press the key."),
        Field("button", "choice", "Button", only=_click, options=(("left", "Left"), ("right", "Right"), ("middle", "Middle"), ("back", "Back"), ("forward", "Forward"))),
        Field("where", "choice", "Where", only=_to, options=(("here", "Where the mouse is now"), ("at", "At a fixed place"))),
        Field("x", "number", "From the left", 0, min=-50000, max=50000, unit="px", only={"where": ["at"]}),
        Field("y", "number", "From the top", 0, min=-50000, max=50000, unit="px", only={"where": ["at"]}),
        Field("toX", "number", "Drag to: from the left", 0, min=-50000, max=50000, unit="px", only={"what": ["drag"]}),
        Field("toY", "number", "Drag to: from the top", 0, min=-50000, max=50000, unit="px", only={"what": ["drag"]}),
        Field("notches", "number", "How far", -3, min=-100, max=100, unit="notches of the wheel", only={"what": ["scroll", "scroll-side"]},
              help="Below zero is down (or left), above zero is up (or right)."),
    )

    @classmethod
    def check(cls, settings):
        if settings["what"] == "move" and settings["where"] == "here":
            raise UserError("choose a fixed place to move the mouse to.")

    async def press(self):
        s = self.settings
        if s["what"] == "place":
            x, y = winput.mouse_place()
            self.show(text=f"{x}\n{y}", note="left, top")
            return
        await asyncio.to_thread(self._do, s)

    @staticmethod
    def _do(s):
        if s["what"] in winput.WHEEL:
            winput.scroll(s["notches"], s["what"] == "scroll-side")
            return
        if s["where"] == "at":
            winput.move_mouse(s["x"], s["y"])
        if s["what"] == "drag":
            winput.drag(s["button"], s["toX"], s["toY"])
        elif s["what"] != "move":
            winput.click(s["button"], 2 if s["what"] == "double" else 1)


MEDIA = {"play-pause": "playpause", "next": "nexttrack", "previous": "previoustrack", "stop": "stopmedia",
         "mute": "mute", "volume-up": "volumeup", "volume-down": "volumedown"}


class Media(Action):
    id, name, category = "media", "Media button", CATEGORY
    description = "Play, pause, skip or change the PC's volume."
    icon, color = "music", "#27AE60"
    fields = (
        Field("button", "choice", "Button", "play-pause", help="Works like the media keys on a keyboard.",
              options=(("play-pause", "Play / pause"), ("next", "Next track"), ("previous", "Previous track"),
                       ("stop", "Stop"), ("mute", "Mute"), ("volume-up", "Volume up"), ("volume-down", "Volume down"))),
    )

    async def press(self):
        await asyncio.to_thread(winput.tap, winput.parse(MEDIA[self.settings["button"]]))


class PcVolume(Action):
    id, name, category = "pc-volume", "PC volume", CATEGORY
    description = "Change or mute the volume of this PC, its microphone or one program. The key lights up while it's muted."
    icon, color = "volume-up", "#27AE60"
    fields = (
        Field("what", "choice", "Volume of", options=(("speakers", "This PC"), ("microphone", "The microphone"), ("program", "One program"))),
        Field("program", "text", "Program", only={"what": ["program"]}, help='Its file name, like "spotify.exe". It has to be playing something.'),
        Field("change", "choice", "Do what", options=(("mute", "Mute, or not"), ("up", "Louder"), ("down", "Quieter"), ("set", "Set to"))),
        Field("amount", "number", "Volume", 10, min=0, max=100, unit="%", only={"change": ["up", "down", "set"]}),
    )

    @classmethod
    def check(cls, settings):
        if settings["what"] == "program" and not settings["program"].strip():
            raise UserError("say which program.")

    async def press(self):
        s = self.settings
        percent, muted = await asyncio.to_thread(pcsound.change, s["what"], s["program"], s["change"], s["amount"])
        self.show(text="Muted" if muted else f"{percent}%", on=muted or None)
        self.start(self._forget())

    async def _forget(self):
        await asyncio.sleep(1.5)
        self.show(text=None)

    async def shown(self):
        while True:
            try:
                muted = (await asyncio.to_thread(pcsound.change, self.settings["what"], self.settings["program"]))[1]
            except UserError:  # no microphone now, or the program is closed
                muted = False
            self.show(on=muted or None)
            await asyncio.sleep(1)


class CloseProgram(Action):
    id, name, category = "close", "Close a program", CATEGORY
    description = "Closes a program's windows, as with their X. It can still ask whether to save."
    icon, color = "stop", "#C0392B"
    fields = (Field("program", "text", "Program", help='Its file name, like "notepad.exe". Empty: the window in front.'),)

    async def press(self):
        if not await asyncio.to_thread(windows.close, self.settings["program"]):
            raise UserError(f"{self.settings['program'].strip() or 'Nothing'} has no window open.")


# Two letters or more before the colon, so that C:\ stays a path
_ADDRESS = re.compile(r"([A-Za-z][A-Za-z0-9+.-]+):")
_NOT_ADDRESSES = ("file", "javascript", "vbscript", "data")
_PROGRAMS = (".exe", ".com", ".bat", ".cmd")


def _expand(text):
    # not os.path.expandvars: it would also change $ in names like \\pc\c$
    return re.sub(r"%([^%]+)%", lambda m: os.environ.get(m[1], m[0]), text)


def open_target(target, arguments=""):
    """Open a program, file, folder or address the way a double click would."""
    arguments = arguments.strip()
    if address := _ADDRESS.match(target):
        if address[1].lower() in _NOT_ADDRESSES:
            raise UserError(f'"{address[1]}:" addresses can\'t be opened. For a file, write its path instead.')
        if arguments:
            raise UserError("Arguments only work with programs, not with web addresses.")
        _start(target)
        return
    path = _expand(target)
    bare = not any(c in path for c in "\\/:")
    if not os.path.isabs(path) and os.path.exists(ROOT / path):
        path = str(ROOT / path)
    elif not os.path.exists(path):
        found = shutil.which(path)
        if not found:
            # Windows also knows some programs by name only ("chrome"), which only opening them can tell
            if bare and not arguments and os.path.splitext(path)[1].lower() in ("", ".exe"):
                _start(path)
                return
            raise UserError(f"There is no file, folder or program called {target}.")
        path = found
    ending = os.path.splitext(path)[1].lower()
    folder = os.path.dirname(os.path.abspath(path))
    if not arguments:
        _start(path, cwd=folder)
    elif os.path.isfile(path) and ending in _PROGRAMS:
        try:
            # a new console so that text programs are visible; other programs ignore it
            subprocess.Popen(f'"{path}" {arguments}', cwd=folder, creationflags=subprocess.CREATE_NEW_CONSOLE)
        except OSError as e:
            raise UserError(f"{target} could not be started: {e.strerror or e}") from None
    elif ending == ".lnk":
        _start(path, arguments=arguments)
    else:
        raise UserError(f"Arguments only work with programs, and {target} isn't one.")


def _start(what, **options):
    try:
        os.startfile(what, **options)
    except FileNotFoundError:
        raise UserError(f"There is no file, folder or program called {what}.") from None
    except OSError as e:
        raise UserError(f"{what} could not be opened: {e.strerror or e}") from None


class Open(Action):
    id, name, category = "open", "Open", CATEGORY
    description = "Open a program, file, folder or web address."
    icon, color = "window", "#2980B9"
    fields = (
        Field("target", "path", "What to open", required=True,
              help="A program, file or folder (%USERPROFILE% and the like work), a web address, or an app link like spotify:"),
        Field("arguments", "text", "Arguments", help="Only for programs: what to pass to it when it starts."),
    )

    async def press(self):
        await asyncio.to_thread(open_target, self.settings["target"], self.settings["arguments"])


def decode(data):
    """Text from a program: most write UTF-8, the old Windows commands the console's own code page."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("oem", "replace")
    return text.replace("\0", "")


def _lines(out, from_end=False):
    size = out.seek(0, os.SEEK_END)
    out.seek(max(0, size - 4096) if from_end else 0)
    return [line.strip() for line in decode(out.read(4096)).splitlines() if line.strip()]


def _kill(process):
    # /t: what cmd started has to go too
    subprocess.run(["taskkill", "/f", "/t", "/pid", str(process.pid)], capture_output=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)


class Command(Action):
    id, name, category = "command", "Run a command", CATEGORY
    description = "Run a command, as in the Command Prompt."
    icon, color = "terminal", "#7F8C8D"
    fields = (
        Field("command", "text", "Command", required=True,
              help='Runs in cmd. A macro waits until it is done; use "start" to open something and go on.'),
        Field("show", "choice", "Show", "nothing", help="Output: the first lines appear on the key (60 seconds at most).",
              options=(("nothing", "Nothing"), ("window", "A window"), ("output", "Output on the key"))),
    )

    async def press(self):
        show = self.settings["show"]
        shell = os.environ.get("COMSPEC", "cmd.exe")
        keep = "/k" if show == "window" else "/c"
        line = f'"{shell}" /d /s {keep} "{self.settings["command"]}"'
        if show == "window":
            await asyncio.to_thread(subprocess.Popen, line, creationflags=subprocess.CREATE_NEW_CONSOLE)
            return
        # A file, not a pipe: a program the command leaves running would keep a pipe open and we'd wait for it
        with tempfile.TemporaryFile() as out:
            process = await asyncio.to_thread(subprocess.Popen, line, stdin=subprocess.DEVNULL, stdout=out,
                                              stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                async with asyncio.timeout(COMMAND_SECONDS if show == "output" else None):
                    while process.poll() is None:
                        await asyncio.sleep(0.05)
            except TimeoutError:
                await asyncio.to_thread(_kill, process)
                raise UserError(f"The command took more than {COMMAND_SECONDS} seconds and was stopped.") from None
            except asyncio.CancelledError:
                if show == "output":
                    _kill(process)  # nobody is left to read it
                raise
            if process.returncode:
                last = _lines(out, from_end=True)
                reason = last[-1][:200] if last else f"it ended with code {process.returncode}."
                raise UserError(f"The command failed: {reason}")
            if show == "output":
                self.show(text="\n".join(_lines(out)[:3])[:REPLY_LENGTH] or "Done")


def _headers(text):
    headers = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        name, colon, value = line.partition(":")
        if not colon or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name.strip()):
            raise UserError('Every header line must look like "Name: value".')
        headers[name.strip()] = value.strip()
    return headers


class WebRequest(Action):
    id, name, category = "web-request", "Web request", CATEGORY
    description = "Send a request to a web address, for example to a smart home."
    icon, color = "globe", "#16A085"
    fields = (
        Field("method", "choice", "Method", "GET", options=("GET", "POST", "PUT", "DELETE"),
              help="GET asks for something; POST and PUT send something."),
        Field("url", "text", "Address", required=True, help="Starts with http:// or https://"),
        Field("headers", "text", "Headers", multiline=True, help='One per line, like "Authorization: Bearer abc".'),
        Field("body", "text", "Body", multiline=True, help="What to send, often JSON."),
        Field("show", "choice", "Show", "nothing", help="Reply: a short answer appears on the key.",
              options=(("nothing", "Nothing"), ("reply", "The reply on the key"))),
    )

    @classmethod
    def check(cls, settings):
        try:
            url = urlsplit(settings["url"].strip())
            good = url.scheme.lower() in ("http", "https") and bool(url.hostname)
        except ValueError:
            good = False
        if not good:
            raise UserError("The address must be a full web address starting with http:// or https://")
        _headers(settings["headers"])

    async def press(self):
        url, body = self.settings["url"].strip(), self.settings["body"]
        headers = _headers(self.settings["headers"])
        if body and not any(name.lower() == "content-type" for name in headers):
            try:
                json.loads(body)
                headers["Content-Type"] = "application/json"
            except ValueError:
                pass
        host = urlsplit(url).hostname  # not the whole address in messages: it may hold a password or key
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=WEB_SECONDS)) as session:
                async with session.request(self.settings["method"], url, headers=headers,
                                           data=body.encode() if body else None) as reply:
                    if reply.status >= 400:
                        raise UserError(f"{host} answered with error {reply.status} ({reply.reason}).")
                    if self.settings["show"] == "reply":
                        self.show(text=await _short(reply))
        except TimeoutError:
            raise UserError(f"{host} didn't answer within {WEB_SECONDS} seconds.") from None
        except (aiohttp.ClientError, ValueError) as e:
            raise UserError(f"Could not reach {host} ({type(e).__name__}).") from None


async def _short(reply):
    data = b""
    while len(data) < 2048 and (chunk := await reply.content.read(2048 - len(data))):
        data += chunk
    try:
        text = data.decode(reply.charset or "utf-8", "replace")
    except LookupError:
        text = data.decode("utf-8", "replace")
    return " ".join(text.split())[:REPLY_LENGTH] or f"OK {reply.status}"
