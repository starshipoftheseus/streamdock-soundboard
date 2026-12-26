"""Pages, macros, and what the deck itself can do."""
import asyncio
import random

from .. import UserError, layout
from ..action import Action, Field


class Page(Action):
    id, name, category, icon, color = "page", "Go to page", "Deck", "arrow-right", "#7F8C8D"
    description = "Shows another page of keys. Without a label, the key shows which."
    fields = [Field("page", "page", "Page")]

    def _look(self, page, busy):
        target = self.settings["page"]
        look = {"icon": "arrow-left"} if target in ("previous", "back") else {}
        goal = "Back" if target == "back" else self.app.where(target, page)
        return look if goal == page else {"label": goal, **look}

    async def press(self):
        self.app.go_to(self.settings["page"])


class Folder(Action):
    id, name, category, icon, color, step = "folder", "Folder", "Deck", "folder", "#5DADE2", False
    description = "Opens a set of keys of its own."
    fields = [Field("page", "folder", "Folder", required=True),
              Field("show", "choice", "The key shows", options=[("icon", "One big icon"), ("inside", "Small pictures of what's in it")])]

    def _look(self, _page, busy):
        folder = self.settings["page"]
        inside = self.app.inside(folder) if self.settings["show"] == "inside" else None
        return {"label": folder, "folder": True, "inside": inside, "on": self.app.busy_in(folder, busy)}

    async def press(self):
        self.app.go_to(self.settings["page"])


class Brightness(Action):
    id, name, category, icon, color = "brightness", "Brightness", "Deck", "sun", "#F1C40F"
    description = "Makes the deck's screens brighter or darker."
    fields = [Field("change", "choice", "Do what", options=[("up", "Brighter"), ("down", "Darker"), ("set", "Set to")]),
              Field("amount", "number", "Brightness", 20, min=1, max=100, unit="%")]

    async def press(self):
        now, amount = self.app.cfg["brightness"], self.settings["amount"]
        new = {"set": amount, "up": now + amount, "down": now - amount}[self.settings["change"]]
        self.app.save_config(brightness=min(max(new, 5), 100))


class DeckOff(Action):
    id, name, category, icon, color = "deck-off", "Turn the screens off", "Deck", "moon", "#7F8C8D"
    description = "Makes the deck dark. The next key you press turns it on again."

    async def press(self):
        await asyncio.sleep(0.5)  # so that letting go of this key doesn't count as the next press
        self.app.deck.set_off(True)


class Macro(Action):
    id, name, category, icon, color = "macro", "Macro", "Macros", "list", "#8E44AD"
    description = "Does several things one after another. Press again while it runs to stop it."
    fields = [Field("steps", "steps", "Steps", required=True),
              Field("times", "number", "How often", 1, min=0, max=9999, unit="times",
                    help="0 = again and again, until you press the key once more. (As a step in something else: once.)")]

    def __init__(self, *args):
        super().__init__(*args)
        self.steps, self.running, self.closed = self.app.make(self.settings["steps"], self.owner), None, False

    async def press(self):
        if not self.key:  # inside another macro: that one waits for this one
            await self._run()
        elif self.running and not self.running.done():
            self.running.cancel()
        else:
            self.running = self.start(self._run())

    async def _run(self):
        self.show(on=True)
        times, done = int(self.settings["times"]) or (0 if self.key else 1), 0
        try:
            while (not times or done < times) and not (self.closed and done and not times):  # its key is gone: nobody could stop it
                done += 1
                for step in self.steps:
                    await step.press()
                await asyncio.sleep(0 if done == times else 0.05)  # steps that take no time mustn't keep the program busy
        finally:
            self.show(on=None)

    def close(self):
        self.closed = True
        super().close()
        for step in self.steps:
            step.close()


class Wait(Action):
    id, name, category, icon, color = "wait", "Wait", "Macros", "clock", "#7F8C8D"
    description = "A pause between two steps of a macro."
    alone = False
    fields = [Field("seconds", "number", "How long", 1, min=0, max=3600, unit="s")]

    async def press(self):
        await asyncio.sleep(self.settings["seconds"])


class RandomStep(Action):
    id, name, category, icon, color = "random", "One at random", "Macros", "shuffle", "#8E44AD"
    description = "Does one of these things, a different one each time if there are enough."
    fields = [Field("steps", "steps", "Choices", required=True)]

    def __init__(self, *args):
        super().__init__(*args)
        self.steps, self.last = self.app.make(self.settings["steps"], self.owner), None

    async def press(self):
        choices = [s for s in self.steps if s is not self.last] or self.steps
        self.last = random.choice(choices)
        await self.last.press()

    def close(self):
        super().close()
        for step in self.steps:
            step.close()


class Cycle(Action):
    id, name, category, icon, color = "cycle", "One after another", "Macros", "shuffle", "#8E44AD"
    description = "Does the first of these things on the first press, the second on the next, and so on, then starts again."
    fields = [Field("steps", "steps", "Things to do", required=True)]

    def __init__(self, *args):
        super().__init__(*args)
        self.steps, self.next = self.app.make(self.settings["steps"], self.owner), 0

    def _look(self, _page, _busy):
        step = self.steps[self.next]  # shows what the next press does
        return {"icon": step.icon, "color": step.color}

    async def press(self):
        step, self.next = self.steps[self.next], (self.next + 1) % len(self.steps)
        self.show(progress=self.next / len(self.steps) if self.next else None)
        await step.press()

    def close(self):
        super().close()
        for step in self.steps:
            step.close()


LONG_S, DOUBLE_S = 0.5, 0.3


class Presses(Action):
    id, name, category, icon, color = "presses", "Short, double and long press", "Macros", "switch", "#8E44AD"
    description = "One key for up to three things: a short press, two quick ones, or holding it for half a second."
    fields = [Field("short", "steps", "Short press"), Field("double", "steps", "Two quick presses", help="With something here, a short press waits a moment to see whether a second one comes."),
              Field("long", "steps", "Long press")]

    @classmethod
    def check(cls, settings):
        if not any(settings.values()):
            raise UserError("add something to do for at least one kind of press.")

    def __init__(self, *args):
        super().__init__(*args)
        self.steps = {kind: self.app.make(self.settings[kind], f"{self.owner}/{kind}") for kind in ("short", "double", "long")}
        self.holding = self.waiting = None

    async def press(self):
        if not self.key:  # in a macro nobody holds it
            await self._do("short")
        elif self.waiting and not self.waiting.done():
            self.waiting.cancel()
            self.start(self._do("double"))
        else:
            self.holding = self.start(asyncio.sleep(LONG_S))
            self.holding.add_done_callback(lambda held: None if held.cancelled() else self.start(self._do("long")))

    async def release(self):
        held, self.holding = self.holding, None
        if held and not held.done():
            held.cancel()
            self.waiting = self.start(self._short())

    async def _short(self):
        if self.steps["double"]:
            await asyncio.sleep(DOUBLE_S)
        self.start(self._do("short"))  # on its own: from here a second press is a new one

    async def _do(self, kind):
        for step in self.steps[kind]:
            await step.press()

    def close(self):
        super().close()
        for steps in self.steps.values():
            for step in steps:
                step.close()


class Switch(Action):
    id, name, category, icon, color = "switch", "On/off switch", "Macros", "switch", "#27AE60"
    description = "Does one thing on the first press and another on the second, and shows which is active."
    fields = [Field("on", "steps", "When switched on", required=True), Field("off", "steps", "When switched off")]

    def __init__(self, *args):
        super().__init__(*args)
        self.is_on = False
        self.steps = {True: self.app.make(self.settings["on"], f"{self.owner}/on"), False: self.app.make(self.settings["off"], f"{self.owner}/off")}

    async def press(self):
        self.is_on = not self.is_on
        self.show(on=self.is_on or None)
        for step in self.steps[self.is_on]:
            await step.press()

    def close(self):
        super().close()
        for step in (*self.steps[True], *self.steps[False]):
            step.close()


class Layout(Action):
    id, name, category, icon, color = "layout", "Switch layout", "Deck", "window", "#7F8C8D"
    description = "Puts another layout on the deck: another set of pages. Put one there too that goes back."
    fields = [Field("layout", "layout", "Layout", required=True)]

    def _look(self, _page, _busy):
        return {"label": self.settings["layout"]}

    async def press(self):
        self.app.use_layout(self.settings["layout"])


class Label(Action):
    id, name, category, icon, color, side, step = "label", "Just a picture or text", "Deck", "text", "#7F8C8D", True, False
    description = "Does nothing when pressed. For headings and decoration."
    fields = [Field("text", "text", "Big text")]

    def __init__(self, *args):
        super().__init__(*args)
        self.show(text=self.settings["text"] or None)


class PageName(Action):
    id, name, category, icon, color, side, step = "page-name", "Name of the page", "Deck", "", "#7F8C8D", True, False
    description = "Shows which page the deck is on. Meant for the side display."

    async def shown(self):
        while True:
            page, pages = self.app.page, layout.main_pages(self.app.data)
            self.show(text=page, note="Folder" if page not in pages else f"{pages.index(page) + 1} of {len(pages)}" if len(pages) > 1 else None)
            await asyncio.sleep(0.2)


class NowPlaying(Action):
    id, name, category, icon, color, side, step = "now-playing", "Now playing", "Sound", "music", "#16A085", True, False
    description = "Shows what is playing and where. Meant for the side display."

    async def shown(self):
        while True:
            jobs = self.app.player.playing()
            if not jobs:
                self.show(text=None, note=None, on=None)
            else:
                job = jobs[-1]
                where = "This PC" if job.speakers == ["local"] else job.speakers[0] if len(job.speakers) == 1 else f"{len(job.speakers)} speakers"
                self.show(text=job.label, note=f"+{len(jobs) - 1} more" if len(jobs) > 1 else where, on=True)
            await asyncio.sleep(0.3)
