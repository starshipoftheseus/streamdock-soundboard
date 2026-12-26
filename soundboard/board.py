"""The heart of the program: which page is showing, what each key looks like, and what happens when it's pressed.

Actions get this object as `self.app`. Everything here runs in the server's event loop; only the deck driver and the
drawing of pictures use other threads."""
import asyncio
import ctypes
import hashlib
import logging
import os
import sys
import time
from collections import deque
from pathlib import Path

from . import UserError, config, images, layout, plugins, windows
from .deck import POSITIONS, Deck

TICK_S = 0.2
ERROR_SHOWN_S = 4
FADE_MS = 300
log = logging.getLogger("board")


def program_in_front():
    """The file name of the program whose window is in front, like "spotify.exe"."""
    if sys.platform != "win32":
        return ""
    user32, pid = ctypes.windll.user32, ctypes.c_ulong()
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId(ctypes.c_void_p(user32.GetForegroundWindow()), ctypes.byref(pid))
    return windows.program_of(pid.value)


def face(data, kind, action=None, page=None, busy=()):
    """What a key looks like before its action shows anything on it: from the layout, or else from the action."""
    given = {name: str(data[name]) for name in ("label", "icon", "color", *layout.LABEL_STYLE) if data.get(name) is not None and (data[name] or name != "color")}
    own = action._look(page, busy) if action else {}
    return {"label": "", "icon": getattr(kind, "icon", ""), "color": getattr(kind, "color", "#7F8C8D"), **own, **given}


def owner_prefix(board, page):
    """How the owners of everything on this page start. A page's name can't have a line break in it."""
    return f"{board.layout_name}\n{page or ''}\n"


class Key:
    """One key. Its page is None on the side display, and layout.EVERY if it's on every page."""

    def __init__(self, board, page, position, data, context):
        self.board, self.page, self.position, self.data = board, page, position, data
        self.owner = f"{owner_prefix(board, page)}{position}"
        self.look, self.action, self.problem = {}, None, None
        self.error_until, self._shown = 0, None
        self.kind = kind = board.actions.get(data["action"])
        try:
            kind, settings = layout.check_key(data, context, side=page is None)
            self.action = kind(settings, board, self.owner, self)
        except Exception as e:  # a mistake in the layout, or a plug-in that fails while starting
            self.problem = str(e) if isinstance(e, UserError) else f"{type(e).__name__}: {e}"

    @property
    def base(self):
        return face(self.data, self.kind, self.action, self.board.page)

    def show(self, **look):
        for name, value in look.items():
            if value is None:
                self.look.pop(name, None)
            else:
                self.look[name] = value
        self.board.redraw()

    def current_look(self, busy=()):
        look = {**face(self.data, self.kind, self.action, self.board.page, busy), **self.look}
        look["on"] = look.get("on") or self.owner in busy or any(owner.startswith(self.owner + "/") for owner in busy)
        look["bad"] = bool(self.problem) or time.monotonic() < self.error_until
        return look

    def set_visible(self, visible):
        if visible and not self._shown and self.action and not self.problem:
            try:
                self._shown = self.action.start(self.action.shown())
            except Exception as e:  # a plug-in whose shown() isn't async
                self.problem = f"{type(e).__name__}: {e}"
                log.exception("key %s of %s can't be shown", self.position, self.page)
        elif not visible and self._shown:
            self._shown.cancel()
            self._shown = None

    def close(self):
        self.set_visible(False)
        if self.action:
            try:
                self.action.close()
            except Exception:  # a plug-in's mistake must not stop the other keys
                log.exception("key %s of %s didn't close", self.position, self.page)


class Board:
    def __init__(self, cfg, player, deck=None):
        self.cfg, self.player = cfg, player
        self.loop = asyncio.get_running_loop()
        self.deck = deck or Deck(brightness=cfg["brightness"])
        self.deck.on_key = lambda position, down: self.loop.call_soon_threadsafe(self.key_event, position, down)
        self.deck.on_change = lambda: self.loop.call_soon_threadsafe(self.redraw)
        self.tasks = set()       # keeps background work from being thrown away while it runs
        self.errors = deque(maxlen=20)
        self.actions, self.plugin_problems = plugins.load()
        self.layout_name, self.data, self.rev, self.layout_problem, self._stamp = layout.spelled(cfg["layout"]), layout.empty(), "", None, None
        self.keys, self.maps, self.page, self.history = {}, {}, "", []
        self.pictures, self.revs = {}, dict.fromkeys(POSITIONS, 0)
        self._looks, self._dirty, self._held, self._woke = {}, asyncio.Event(), {}, None
        self._last_touch, self._front, self._came_from = time.monotonic(), "", None
        self.load_layout(cfg["layout"])

    # -- layouts
    def load_layout(self, name):
        """Show a layout. If it can't be read, what was showing stays."""
        name = layout.spelled(name)
        stamp = self._file_stamp(name)  # taken first: if the file changes while it's read, it's read again
        try:
            path = layout.path_for(name)
            text = path.read_bytes() if path.is_file() else b""
            data = layout.load(name)
        except (UserError, OSError) as e:
            problem = str(e) if isinstance(e, UserError) else f"layouts/{name}.json can't be read now ({e.strerror})."
            if problem != self.layout_problem:
                log.warning("%s", problem)
            # Another program may have the file for a moment, so then _tick tries again
            self.layout_problem, self._stamp = problem, stamp if isinstance(e, UserError) else None
            if not self.keys:
                self._use(name, self.data, "")
            return
        self.layout_problem, self._stamp = None, stamp
        self._use(name, data, revision(text))

    @staticmethod
    def _file_stamp(name):
        try:
            st = layout.path_for(name).stat()
            return st.st_mtime_ns, st.st_size
        except (OSError, UserError):
            return None

    def _use(self, name, data, rev, afresh=False):
        same = name == self.layout_name
        old = self.keys if same and not afresh else {}
        if not old:
            for key in self.keys.values():
                key.close()
        if not same:
            self.history.clear()
        self.layout_name, self.data, self.rev = name, data, rev
        context = layout.context_for(data, self.actions, self.speaker_names())
        self.keys, self.maps = {}, {page["name"]: layout.on_page(data, page) for page in data["pages"]}
        places = {(page, position): key for page, position, key in layout.places(data)}
        places |= {(place, position): key for on_page in self.maps.values() for position, (place, key) in on_page.items()}  # with the Back keys
        for (page, position), key_data in places.items():
            before = old.pop((page, position), None)
            # A key that didn't change keeps its state, so editing one key doesn't reset a timer on another
            if before and before.data == key_data and not before.problem and self._still_right(before, context):
                self.keys[page, position] = before
            else:
                if before:
                    before.close()
                self.keys[page, position] = Key(self, page, position, key_data, context)
        for key in old.values():
            key.close()
        pages = self.page_names()
        self.history = [p for p in self.history if p in pages]
        if self.page not in pages or not same:
            self.page = layout.main_pages(data)[0]
        self._update_visible()

    @staticmethod
    def _still_right(key, context):
        """Whether a key's settings still mean the same: a page or speaker it uses may be gone."""
        try:
            kind, settings = layout.check_key(key.data, context, side=key.page is None)
            return type(key.action) is kind and key.action.settings == settings
        except UserError:
            return False

    def reload_plugins(self):
        self.actions, self.plugin_problems = plugins.load()
        self._use(self.layout_name, self.data, self.rev)

    def retry(self):
        """Look again at keys that didn't work: a missing sound or icon may be there now."""
        if any(key.problem and not key.action for key in self.keys.values()):
            self._use(self.layout_name, self.data, self.rev)

    def problems(self):
        return layout.trapped(self.data) + [{"page": k.page, "key": k.position, "label": k.base["label"], "message": k.problem}
                                            for k in self.keys.values() if k.problem]

    def speaker_names(self):
        return [n for n in self.player.speakers if n != "local"]

    def use_layout(self, name):
        """Put another layout on the deck, and remember that."""
        name = layout.spelled(name)
        layout.load(name)  # raises if it can't be used
        self.load_layout(name)
        self.save_config(layout=name)

    # -- pages
    def page_names(self):
        """All pages, also the folders."""
        return [page["name"] for page in self.data["pages"]]

    def key_at(self, page, position):
        """The key that is there on that page, which can be one from every page."""
        place = self.maps.get(page, {}).get(position)
        return self.keys[place[0], position] if place else None

    def where(self, target, page=None):
        """The page that "next", "previous", "back" or a name leads to from this page (or the one on the deck)."""
        page, main = page or self.page, layout.main_pages(self.data)
        if target == "back":
            if self.history and page == self.page:
                return self.history[-1]
            opens = (place for place, _p, key in layout.places(self.data) if place in self.maps and place != page
                     and key["action"] == "folder" and (key.get("settings") or {}).get("page") == page)
            return next(opens, main[0])
        if target in ("next", "previous"):
            here = next((p for p in (page, *reversed(self.history)) if p in main), main[0])  # from a folder: the page it's on
            return main[(main.index(here) + (1 if target == "next" else -1)) % len(main)]
        return target

    def go_to(self, target):
        """Show a page: its name, "next", "previous" or "back"."""
        page = self.where(target)
        if page not in self.page_names():
            raise UserError(f'There is no page called "{page}". There are: {", ".join(self.page_names())}.')
        if target == "back":
            self.history = self.history[:-1]
        elif page != self.page:
            self.history = [*self.history[-20:], self.page]
        self.page = page
        self._update_visible()

    def busy_in(self, page, busy):
        """Whether something on this page is playing."""
        return any(owner.startswith(owner_prefix(self, page)) for owner in busy)

    def inside(self, folder):
        """The keys of a folder, as small pictures for the key that opens it: [(icon, colour)]"""
        faces = [face(key.data, key.kind) for p in layout.KEYS if (key := self.keys.get((folder, p))) and layout.goes_to(key.data) != "back"]
        return [(look["icon"], look["color"] if layout.is_color(look["color"]) else "#7F8C8D") for look in faces]

    def _update_visible(self):
        on_deck = [self.key_at(self.page, position) for position in layout.KEYS]
        for key in self.keys.values():
            key.set_visible(key.page is None or key in on_deck)
        self.redraw()

    def _follow_front_program(self):
        """Switch to the page that belongs to the program in front, and back when it no longer is."""
        wanted = {app.strip().lower(): page["name"] for page in self.data["pages"] for app in page.get("apps", [])}
        if not wanted:
            return
        front = program_in_front()
        if front == self._front:
            return
        self._front = front
        page = wanted.get(front)
        if page and page != self.page:
            self._came_from = self._came_from or self.page
            self.page = page
            self._update_visible()
        elif not page and self._came_from:
            back, self._came_from = self._came_from, None
            if self.page in wanted.values() and back in self.page_names():
                self.page = back
                self._update_visible()

    # -- presses
    def key_event(self, position, down):
        """A real key on the deck."""
        self._last_touch = time.monotonic()
        if down and self.deck.off:
            self.deck.set_off(False)  # the first press only wakes it up
            self._woke = position
        elif not down and self._woke == position:
            self._woke = None
        else:
            self.press(position, down)

    def press(self, position, down, page=None):
        """Press or release a key. Returns the task that does the work, or None if there is nothing to do."""
        held = self._held.setdefault(position, [])  # so that the same key is released, even if the page changed in between
        if down:
            key = self.key_at(page or self.page, position)
            held.append(key)
        else:
            key = held.pop() if held else None
        if not key:
            return None
        if key.action:
            return self.spawn(self.do(key.action, key.action.press if down else key.action.release))
        return self.spawn(self._explain(key)) if down else None

    async def _explain(self, key):
        self.error(f"{key.base['label'] or 'Key ' + key.position}: {key.problem}")
        return key.problem

    async def do(self, action, work):
        """Run one press or release. Returns what went wrong, or None."""
        try:
            await work()
        except Exception as e:
            return self.failed(action, e)

    def failed(self, action, e):
        """Tell people that an action went wrong: on its key, in the editor and in the log. Returns the text."""
        text = str(e) if isinstance(e, UserError) else f"{type(e).__name__}: {e}"
        name = (action.key.base["label"] if action.key else "") or action.name
        if not isinstance(e, UserError):
            log.error("%s failed", name, exc_info=e)
        self.error(f"{name}: {text}")
        if action.key:
            action.key.error_until = time.monotonic() + ERROR_SHOWN_S
            self.loop.call_later(ERROR_SHOWN_S + 0.05, self.redraw)
            self.redraw()
        return text

    def error(self, text):
        log.warning("%s", text)
        self.errors.append({"time": time.strftime("%H:%M:%S"), "text": text})

    def spawn(self, work):
        task = asyncio.ensure_future(work)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    # -- for actions and plug-ins
    def make(self, steps, owner):
        """Turn a list of steps into actions that can be run again and again."""
        context = layout.context_for(self.data, self.actions, self.speaker_names())
        made = []
        for n, step in enumerate(steps):
            kind, settings = context.check(step)
            made.append(kind(settings, self, f"{owner}/{n}"))
        return made

    async def run(self, steps, owner="run"):
        """Run steps one after another: [{"action": "sound", "settings": {...}}, ...]"""
        for action in self.make(steps, owner):
            await action.press()

    async def play(self, files, speaker="default", volume=80, mode="shot", owner="play"):
        """Play a sound (or a random one from a list). Modes as in the "sound" action."""
        files = [files] if isinstance(files, str) else files
        await self.run([{"action": "sound", "settings": {"files": files, "speaker": speaker, "volume": volume, "mode": mode}}], owner)

    def stop_sounds(self, fade_ms=800):
        self.player.stop_all(fade_ms)

    # -- settings
    def configure(self, cfg):
        signs = {name: s["mark"] for name, s in self.cfg["speakers"].items()}
        self.cfg = cfg
        self.player.configure(cfg)
        self.deck.set_brightness(cfg["brightness"])
        if signs != {name: s["mark"] for name, s in cfg["speakers"].items()}:  # keys show these, or miss a speaker
            self._use(self.layout_name, self.data, self.rev, afresh=True)
        self.redraw()

    def save_config(self, **changes):
        cfg = config.check({**self.cfg, **changes})
        config.save(cfg)
        self.configure(cfg)

    # -- drawing
    def redraw(self):
        self._dirty.set()

    def _look_of(self, position, busy):
        side = position.startswith("s")
        key = self.keys.get((None, position[1:])) if side else self.key_at(self.page, position)
        look = key.current_look(busy) if key else {}
        if not look.get("text") and not look.get("image") and (frame := images.frame_now(look.get("icon"))) is not None:
            look["frame"] = frame
        return look

    async def _animate(self):
        """Icons that move."""
        while True:
            await asyncio.sleep(0.1)
            if not self.deck.off and any("frame" in look for look in self._looks.values()):
                self.redraw()

    async def _draw(self):
        while True:
            await self._dirty.wait()
            self._dirty.clear()
            busy = self.player.busy_owners()
            changed = {}
            for position in POSITIONS:
                look = self._look_of(position, busy)
                if position not in self.pictures or look != self._looks.get(position):
                    changed[position] = self._looks[position] = look
            if changed:
                try:
                    await asyncio.to_thread(self._draw_now, changed)
                except Exception:
                    log.exception("drawing failed")
            await asyncio.sleep(0.02)

    def _draw_now(self, looks):
        for position, look in looks.items():
            side = position.startswith("s")
            try:
                picture = images.draw(look, side)
            except Exception:  # a broken icon file, or a plug-in that shows something odd
                log.exception("can't draw key %s", position)
                picture = images.draw({"label": str(look.get("label") or ""), "bad": True}, side)
            self.pictures[position] = picture
            self.revs[position] += 1
            self.deck.set_picture(position, picture)

    async def _tick(self):
        busy = set()
        ticks = 0
        while True:
            await asyncio.sleep(TICK_S)
            ticks += 1
            self.player.tidy()
            if busy != (busy := self.player.busy_owners()):
                self.redraw()
            if ticks % 3 == 0:
                self._follow_front_program()
                if self._file_stamp(self.layout_name) != self._stamp:
                    self.load_layout(self.layout_name)  # edited outside the page, e.g. by an AI tool
            if ticks % 15 == 0:
                self.retry()
            minutes = self.cfg["deckOffMinutes"]
            if minutes and not self.deck.off and time.monotonic() - self._last_touch > minutes * 60:
                self.deck.set_off(True)

    async def start(self):
        self.deck.start()
        for work in (self._draw(), self._tick(), self._animate(), self.player.housekeeping()):
            self.spawn(self._forever(work))

    @staticmethod
    async def _forever(work):
        try:
            await work
        except Exception:
            log.exception("a background task stopped")
            os._exit(1)  # the supervisor starts everything again; better than half a program

    async def stop(self):
        for key in self.keys.values():
            key.close()
        for task in list(self.tasks):
            task.cancel()
        await asyncio.to_thread(self.deck.stop)
        await self.player.shut_down()


def revision(data):
    """A short name for a file's contents, to notice when somebody else changed it."""
    return hashlib.sha256(data).hexdigest()[:12]


def file_revision(name):
    path = Path(layout.path_for(name))
    return revision(path.read_bytes()) if path.is_file() else ""
