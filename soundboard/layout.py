"""Read, check and save layout files (layouts/<name>.json). See docs/LAYOUTS.md for the format."""
import json
import re
import shutil
from pathlib import Path

from . import LAYOUTS, UserError, library
from .action import PAGE_WORDS, Context

KEYS = [str(n) for n in range(1, 16)]   # row by row: 1 is top left, 5 top right, 15 bottom right
SIDE = ["1", "2", "3"]                  # the side display, from the top
EVERY = "*"                             # "every page", in the places where a page's name is expected
LABEL_STYLE = {"labelAt": ("bottom", "top", "middle"), "labelSize": ("normal", "small", "large"), "labelColor": None}
KEY_FIELDS = ("action", "label", "icon", "color", "settings", *LABEL_STYLE)
TOO_DEEP = "it has too many things inside each other."
BACK = {"action": "page", "settings": {"page": "back"}}
EXAMPLE = Path(__file__).with_name("example-layout.json")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,59}")


def path_for(name):
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise UserError(f"{name!r} can't be a layout name: use letters, digits, spaces, - and _.")
    return LAYOUTS / f"{name}.json"


def names():
    return sorted((p.stem for p in LAYOUTS.glob("*.json") if _NAME.fullmatch(p.stem)), key=str.lower)


def spelled(name):
    """The name as the file has it: Windows sees no difference between "Games" and "games"."""
    return next((n for n in names() if n.lower() == str(name).lower()), name)


def load(name):
    path = path_for(name)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise UserError(f'There is no layout called "{name}". Yours: {", ".join(names()) or "none yet"}.') from None
    except RecursionError:
        raise UserError(f"layouts/{path.name} isn't a layout: {TOO_DEEP}") from None
    except json.JSONDecodeError as e:
        raise UserError(f"layouts/{path.name} isn't valid JSON (line {e.lineno}: {e.msg}).") from None
    except UnicodeDecodeError:
        raise UserError(f"layouts/{path.name} must be saved as UTF-8.") from None
    check(data)
    return data


def save(name, data):
    path, text = path_for(name), as_bytes(data)
    LAYOUTS.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")  # so a crash half-way can't leave a broken layout
    tmp.write_bytes(text)
    tmp.replace(path)


def as_bytes(data):
    """What goes in the file. Raises UserError if this can't be a layout."""
    check(data)
    try:
        return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    except UnicodeEncodeError:
        raise UserError("There is half a character in the layout, which can't be saved. Type that text again.") from None


def add_example():
    """Something to start with. Only without any layouts, so that it never touches your own, also not after an update."""
    if not names():
        try:
            LAYOUTS.mkdir(exist_ok=True)
            shutil.copyfile(EXAMPLE, LAYOUTS / "example.json")
        except OSError as e:
            raise UserError(f"Couldn't make layouts/example.json: {e.strerror}.") from None


def empty():
    return {"pages": [{"name": "Main", "keys": {}}], "side": {"1": {"action": "now-playing"}, "2": {"action": "page-name"}, "3": {"action": "clock"}}}


def check(data):
    """Raise UserError if this isn't a layout at all. Mistakes inside a key are found by problems() instead: they
    only stop that key from working."""
    if not isinstance(data, dict) or not isinstance(data.get("pages"), list) or not data["pages"]:
        raise UserError('A layout must look like {"pages": [{"name": "Main", "keys": {...}}]}, with at least one page.')
    if unknown := [k for k in data if k not in ("pages", "everyPage", "side")]:
        raise UserError(f'Unknown "{unknown[0]}" in the layout. It can have "pages", "everyPage" and "side".')
    if _deeper_than(60, data):
        raise UserError(f"This can't be a layout: {TOO_DEEP}")
    seen = set()
    for n, page in enumerate(data["pages"], 1):
        name = page.get("name") if isinstance(page, dict) else None
        if not isinstance(name, str) or not name.strip() or len(name) > 40:
            raise UserError(f'Page {n} needs a "name" of at most 40 characters.')
        if any(ord(letter) < 32 for letter in name):
            raise UserError(f"Page {n}: a name can't have line breaks or tabs in it.")
        if name in PAGE_WORDS or name == EVERY:
            raise UserError(f'A page can\'t be called "{name}": that has a meaning of its own.')
        if name in seen:
            raise UserError(f'There are two pages called "{name}".')
        seen.add(name)
        if unknown := [k for k in page if k not in ("name", "folder", "keys", "apps")]:
            raise UserError(f'{name}: unknown "{unknown[0]}". A page can have "name", "folder", "keys" and "apps".')
        if not isinstance(page.get("folder", False), bool):
            raise UserError(f'{name}: "folder" must be true or false.')
        apps = page.get("apps", [])
        if not isinstance(apps, list) or not all(isinstance(a, str) and a.strip() for a in apps):
            raise UserError(f'{name}: "apps" must be a list of program names, like ["spotify.exe"].')
        _check_keys(page.get("keys", {}), KEYS, name)
    if not main_pages(data):
        raise UserError("At least one page must not be a folder.")
    _check_keys(data.get("everyPage", {}), KEYS, "Every page")
    _check_keys(data.get("side", {}), SIDE, "Side display")


def _deeper_than(levels, value):
    inside = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return levels < 0 or any(_deeper_than(levels - 1, part) for part in inside)


def is_color(text):
    return bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", text))


def main_pages(data):
    """The names of the pages that aren't folders. "next" and "previous" go through these."""
    return [page["name"] for page in data["pages"] if not page.get("folder")]


def folders(data):
    return [page["name"] for page in data["pages"] if page.get("folder")]


def places(data):
    """Every key: (page, position, key). The page is None for the side display and EVERY for keys on every page."""
    for page in data["pages"]:
        for position, key in page.get("keys", {}).items():
            yield page["name"], position, key
    for position, key in data.get("everyPage", {}).items():
        yield EVERY, position, key
    for position, key in data.get("side", {}).items():
        yield None, position, key


def goes_to(key):
    """The "page" setting of a key that goes to a page, None for other keys."""
    settings = key.get("settings") or {}
    return (settings.get("page") or "next") if key.get("action") == "page" and isinstance(settings, dict) else None


def on_page(data, page):
    """What a page has on its keys, with those from everyPage: {position: (EVERY or the page's name, key)}.

    A page's own keys go before everyPage. A folder leaves out "next" and "previous", and gets a Back key on its last
    free key, unless it has one."""
    own, found = page.get("keys", {}), {}
    for position, key in data.get("everyPage", {}).items():
        if not page.get("folder") or goes_to(key) not in ("next", "previous"):
            found[position] = EVERY, key
    found.update({position: (page["name"], key) for position, key in own.items()})
    if page.get("folder") and not any(goes_to(key) == "back" for _page, key in found.values()):
        free = [p for p in reversed(KEYS) if p not in found] or [p for p in reversed(KEYS) if p not in own]
        if free:
            found[free[0]] = page["name"], BACK
    return found


def _check_keys(keys, positions, where):
    if not isinstance(keys, dict):
        raise UserError(f'{where}: "keys" must be an object like {{"1": {{...}}, "7": {{...}}}}.')
    for position, key in keys.items():
        if position not in positions:
            raise UserError(f'{where}: there is no key "{position}". Use "{positions[0]}" to "{positions[-1]}".')
        if not isinstance(key, dict) or not isinstance(key.get("action"), str):
            raise UserError(f'{where}, key {position}: must be an object with an "action".')
        if unknown := [k for k in key if k not in KEY_FIELDS]:
            raise UserError(f'{where}, key {position}: unknown "{unknown[0]}". A key can have: {", ".join(KEY_FIELDS)}. '
                            'What the action needs goes inside "settings".')


def check_key(key, context, side=False):
    """Raise UserError if this key won't work. Returns (action class, complete settings)."""
    for name in ("label", "icon", "color"):
        if key.get(name) is not None and not isinstance(key[name], str):
            raise UserError(f'"{name}" must be text.')
    for name, choices in LABEL_STYLE.items():
        value = key.get(name)
        if value is not None and not (isinstance(value, str) and (value in choices if choices else is_color(value))):
            raise UserError(f'"{name}" must be ' + (f"one of: {', '.join(choices)}." if choices else "a colour like #3498DB."))
    kind, settings = context.check(key)
    if side and not kind.side:
        raise UserError(f'"{kind.name}" can\'t be on the side display.')
    if key.get("color") and not is_color(key["color"]):
        raise UserError('"color" must look like #3498DB.')
    if key.get("icon") and not library.icon_path(key["icon"]):
        raise UserError(f'there is no icon called "{key["icon"]}" in icons/.')
    return kind, settings


def context_for(data, actions, speakers):
    return Context(actions, speakers, [page["name"] for page in data["pages"]], folders(data))


def problems(data, actions, speakers):
    """What won't work: [{"page", "key", "label", "message"}]. Pages as in places()."""
    context, found = context_for(data, actions, speakers), trapped(data)
    for page, position, key in places(data):
        try:
            check_key(key, context, side=page is None)
        except UserError as e:
            found.append({"page": page, "key": position, "label": str(key.get("label") or ""), "message": str(e)})
    return found


def trapped(data):
    """Folders that are so full that there's no key to leave them with, as problems."""
    return [{"page": page["name"], "key": KEYS[-1], "label": "", "message": "no key goes back out of this folder. Clear one, or make one \"Go to page: back\"."}
            for page in data["pages"] if page.get("folder") and not any(goes_to(key) for _page, key in on_page(data, page).values())]


ON_THE_PC = {"command": "runs a command", "open": "opens", "type": "types", "hotkey": "presses keys", "web-request": "contacts",
             "media": "presses a media button", "playlist": "starts a playlist",
             "mouse": "uses the mouse", "close": "closes a program", "pc-volume": "changes a volume of the PC"}


def on_the_pc(data, actions):
    """What the keys do to this PC, also inside macros: [{"page", "key", "does", "detail"}]. Pages as in places().
    To read before using a layout that somebody else made; the editor has its own copy of this list (RISKY)."""
    found = []

    def look(value, page, position):
        for part in value if isinstance(value, list) else ():
            look(part, page, position)
        if not isinstance(value, dict):
            return
        action, settings = value.get("action"), value.get("settings")
        settings = settings if isinstance(settings, dict) else {}
        if isinstance(action, str) and (action in ON_THE_PC or "." in action or action not in actions):
            does = ON_THE_PC.get(action) or (f"uses the plug-in action {action}" if "." in action else f"uses an action that isn't here: {action}")
            found.append({"page": page, "key": position, "does": does,
                          "detail": " ".join(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for v in settings.values() if v not in (None, "", []))})
        for part in value.values():
            look(part, page, position)

    for page, position, key in places(data):
        look(key, page, position)
    return found
