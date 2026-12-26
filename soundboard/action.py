"""What a key can do. Every action, built in or from a plug-in, is a class made from Action.

An action lists its settings as `fields`. That one list draws the form in the editor, checks the layout files and tells
AI tools what they can set, so a new action needs no other code anywhere. See docs/PLUGINS.md."""
import asyncio
import re

from . import UserError, library

TYPES = ("text", "number", "bool", "choice", "hotkey", "path", "sounds", "speaker", "page", "folder", "layout", "steps", "list")
PAGE_WORDS = ("next", "previous", "back")
SPEAKER_WORDS = ("default", "local", "random", "all")


class Field:
    """One setting. `only={"mode": ["loop"]}` means it only matters (and is only shown) for those values."""

    def __init__(self, name, type, label, default=None, *, help="", options=(), min=None, max=None, unit="",
                 multiline=False, required=False, only=None, fields=()):
        if type not in TYPES:
            raise ValueError(f"{name}: unknown field type {type!r}")
        self.name, self.type, self.label, self.help = name, type, label, help
        self.options = [o if isinstance(o, (tuple, list)) else (o, str(o)) for o in options]
        self.min, self.max, self.unit = min, max, unit
        self.multiline, self.required, self.only, self.fields = multiline, required, only, list(fields)
        empty = {"text": "", "hotkey": "", "path": "", "bool": False, "sounds": [], "steps": [], "list": [],
                 "speaker": "default", "page": "next", "folder": "", "layout": "", "number": min if min is not None else 0,
                 "choice": self.options[0][0] if self.options else None}
        self.default = empty[type] if default is None else default

    def describe(self):
        d = {"name": self.name, "type": self.type, "label": self.label, "default": self.default}
        for extra in ("help", "min", "max", "unit", "multiline", "required", "only"):
            value = getattr(self, extra)
            if value is not None and value is not False and value != "":  # a minimum of 0 does count
                d[extra] = value
        if self.options:
            d["options"] = [{"value": v, "label": label} for v, label in self.options]
        if self.fields:
            d["fields"] = [f.describe() for f in self.fields]
        return d

    def clean(self, value, context):
        """Return the value in its final form, or raise UserError saying what's wrong with it."""
        if value is None:
            value = self.default
        value = getattr(self, f"_{self.type}")(value, context)
        if self.required and value in ("", [], None):
            raise UserError(f"{self.label} is empty.")
        return value

    # -- one check per type
    def _text(self, value, _context):
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise UserError(f"{self.label} must be text.")
        return str(value)

    def _path(self, value, context):
        return self._text(value, context).strip().strip('"')

    def _number(self, value, _context):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            raise UserError(f"{self.label} must be a number.")
        if (self.min is not None and value < self.min) or (self.max is not None and value > self.max):
            limits = f"from {self.min} to {self.max}" if None not in (self.min, self.max) else f"at least {self.min}" if self.max is None else f"at most {self.max}"
            raise UserError(f"{self.label} must be {limits}, not {value}.")
        return value

    def _bool(self, value, _context):
        if not isinstance(value, bool):
            raise UserError(f"{self.label} must be true or false.")
        return value

    def _choice(self, value, _context):
        known = [v for v, _label in self.options]
        if value not in known:
            raise UserError(f'{self.label} can\'t be "{value}". Use one of: {", ".join(map(str, known))}.')
        return value

    def _hotkey(self, value, _context):
        from . import winput
        if value != "":
            winput.parse(value)  # raises UserError
        return value

    def _sounds(self, value, _context):
        files = [value] if isinstance(value, str) else value
        if not isinstance(files, list) or not all(isinstance(f, str) and f for f in files):
            raise UserError(f"{self.label} must be a sound, or a list of sounds.")
        for f in files:
            path = library.full_path(f)
            if path.suffix.lower() not in library.EXTENSIONS:
                raise UserError(f"{f} isn't a supported type ({', '.join(library.EXTENSIONS)}).")
            if not path.is_file():
                raise UserError(f"there is no sounds/{f}.")
        return files

    def _speaker(self, value, context):
        for name in value if isinstance(value, list) else [value]:
            if not isinstance(name, str) or name not in (*SPEAKER_WORDS, *context.speakers):
                raise UserError(f'there is no speaker called "{name}". Yours: {", ".join(context.speakers) or "none yet"}. '
                                f'Or use: {", ".join(SPEAKER_WORDS)}.')
        if value == []:
            raise UserError(f"{self.label} is empty.")
        return value

    def _page(self, value, context):
        if not isinstance(value, str) or value not in (*PAGE_WORDS, *context.pages):
            raise UserError(f'there is no page called "{value}". There are: {", ".join(context.pages)}. '
                            f'Or use: {", ".join(PAGE_WORDS)}.')
        return value

    def _folder(self, value, context):
        if not isinstance(value, str) or value not in context.folders:
            raise UserError(f'there is no folder called "{value}". There are: {", ".join(context.folders) or "none yet"}.')
        return value

    def _layout(self, value, _context):
        from . import layout
        if not isinstance(value, str) or layout.spelled(value) not in layout.names():
            raise UserError(f'there is no layout called "{value}". There are: {", ".join(layout.names()) or "none yet"}.')
        return value

    def _steps(self, value, context):
        if not isinstance(value, list):
            raise UserError(f"{self.label} must be a list of steps.")
        steps = []
        for n, step in enumerate(value, 1):
            try:
                kind, settings = context.check(step)
                if not kind.step:
                    raise UserError(f'"{kind.name}" can\'t be a step.')
            except UserError as e:
                raise UserError(f"step {n}: {e}") from None
            steps.append({"action": kind.id, "settings": settings})
        return steps

    def _list(self, value, context):
        if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
            raise UserError(f"{self.label} must be a list of objects.")
        items = []
        for n, item in enumerate(value, 1):
            try:
                items.append(clean(self.fields, item, context))
            except UserError as e:
                raise UserError(f"{self.label} {n}: {e}") from None
        return items


def clean(fields, settings, context):
    """Check settings against a list of fields and fill in the defaults."""
    if not isinstance(settings, dict):
        raise UserError('"settings" must be an object.')
    names = [f.name for f in fields]
    if unknown := [name for name in settings if name not in names]:
        raise UserError(f'unknown setting "{unknown[0]}". This has: {", ".join(names) or "no settings"}.')
    result = {}
    for f in fields:
        if f.only and any(result.get(k) not in v for k, v in f.only.items()):
            result[f.name] = f.default  # not in use, so what's left in it can't be wrong
        else:
            result[f.name] = f.clean(settings.get(f.name), context)
    return result


class Context:
    """What settings are checked against: the actions, speakers and pages that exist. Folders are pages too."""

    def __init__(self, actions, speakers=(), pages=(), folders=()):
        self.actions, self.speakers, self.pages, self.folders = actions, list(speakers), list(pages), list(folders)
        self._depth = 0

    def check(self, item):
        """Check something with an "action" and "settings". Returns (action class, complete settings)."""
        if not isinstance(item, dict):
            raise UserError('must be an object like {"action": "sound", "settings": {...}}.')
        kind = self.actions.get(item.get("action")) if isinstance(item.get("action"), str) else None
        if not kind:
            raise UserError(f'there is no action "{item.get("action")}". Is its plug-in missing? See: soundboard actions')
        if self._depth >= 5:
            raise UserError("too many steps inside steps.")
        self._depth += 1
        try:
            settings = clean(kind.fields, item.get("settings") or {}, self)
        finally:
            self._depth -= 1
        try:
            kind.check(settings)
        except UserError:
            raise
        except Exception as e:  # a mistake in a plug-in
            raise UserError(f'"{kind.name}" couldn\'t check its settings ({type(e).__name__}: {e}).') from e
        return kind, settings


class Action:
    """One key's (or macro step's) behaviour. Make a subclass, set the texts below and write press()."""

    id = ""                 # the name in layout files. For plug-ins it becomes "<plug-in folder>.<id>"
    name = ""               # what people see
    description = ""        # one line: what it does
    category = "Plug-ins"
    icon = "play"           # the icon and colour a new key starts with
    color = "#3498DB"
    fields = ()
    step = True             # can be used inside macros
    alone = True            # can be a key by itself (only "wait" can't)
    side = False            # makes sense on the side display, which shows things but can't be pressed

    def __init__(self, settings, app, owner, key=None):
        self.settings, self.app, self.owner, self.key = settings, app, owner, key
        self._tasks = set()

    @classmethod
    def check(cls, settings):
        """Raise UserError if the settings don't make sense together."""

    async def press(self):
        """The key went down (or: the macro got to this step)."""

    async def release(self):
        """The key came up again. Not called in macros."""

    async def shown(self):
        """Runs while the key is on the screen and is cancelled when it no longer is. For keys that show live things."""

    def _look(self, page, busy):
        """For built-in actions whose look depends on the page it's on or on what's playing. Asked at every drawing;
        a label, icon or colour that the key has itself goes first."""
        return {}

    def show(self, **look):
        """Change what the key shows: text, note, label, icon, color, on, image, progress. None = back to normal.
        Does nothing in a macro."""
        if self.key:
            self.key.show(**look)

    async def play(self, files, speaker="default", volume=80, mode="shot"):
        """Play a sound, or a random one from a list. The modes are those of the "sound" action."""
        await self.app.play(files, speaker, volume, mode, self.owner)

    async def run(self, steps):
        """Do several things one after another, like a macro: [{"action": "media", "settings": {"button": "next"}}]"""
        await self.app.run(steps, self.owner)

    def start(self, work):
        """Run a coroutine in the background. It's cancelled if the key is removed; if it fails, the key says so."""
        task = asyncio.ensure_future(work)
        self._tasks.add(task)
        self.app.tasks.add(task)  # a step has nobody else holding on to it while it runs
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task):
        self._tasks.discard(task)
        self.app.tasks.discard(task)
        if not task.cancelled() and task.exception():
            self.app.failed(self, task.exception())

    def close(self):
        """The key was removed or changed."""
        this = asyncio.current_task() if self._tasks else None
        for task in list(self._tasks):
            if task is not this:  # a macro that switches the layout closes its own key, and still does its other steps
                task.cancel()

    @classmethod
    def describe(cls):
        return {"id": cls.id, "name": cls.name, "description": cls.description, "category": cls.category, "icon": cls.icon,
                "color": cls.color, "step": cls.step, "alone": cls.alone, "side": cls.side, "fields": [f.describe() for f in cls.fields]}


def valid_id(text):
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]*", text or ""))
