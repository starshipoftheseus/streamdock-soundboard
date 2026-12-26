"""The command line: soundboard <command>. Run without a command for help.

Made for people and for AI assistants: every command that reports something takes --json (exactly one JSON value on
stdout), errors go to stderr, and the exit code is 0 (fine), 1 (problems found) or 2 (can't be done)."""
import argparse
import asyncio
import contextlib
import copy
import json
import logging
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import quote

from . import ROOT, UserError, __version__, config, layout, library, mcp, plugins, supervisor

PROBLEMS, CANT = 1, 2
# plug-ins that fail to load are reported by the commands; a second copy of the warning on stderr would break --json
logging.getLogger("plugins").addHandler(logging.NullHandler())


class Result:
    """What a command found: `data` for --json, `text` for people."""

    def __init__(self, data, text, code=0):
        self.data, self.text, self.code = data, text, code


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UserError(f"{message} (see: {self.prog} --help)")


def interactive(args):
    return not args.json and sys.stdin is not None and sys.stdin.isatty()


def ask(question, default):
    try:
        return input(f"{question} [{default}] ").strip() or default
    except EOFError:
        return default


def settings():
    """config.json, or the defaults if setup hasn't run: looking at and editing layouts works without it."""
    return config.load() if config.FILE.is_file() else {**config.DEFAULTS, "speakers": {}}


def load_actions():
    with contextlib.redirect_stdout(sys.stderr or sys.stdout):  # a plug-in that prints mustn't end up in the JSON
        return plugins.load()


def parse_values(pairs):
    values = {}
    for pair in pairs or []:
        name, equals, value = pair.partition("=")
        if not equals or not name:
            raise UserError(f'"{pair}" should look like name=value.')
        try:
            values[name] = json.loads(value)
        except ValueError:
            values[name] = value
    return values


def lines(problems):
    return [f"  {where(p)}{p['message']}" for p in problems]


def acts(data, known):
    """What the keys do to this PC, as lines."""
    return [f"  {where(a)}{a['does']}{': ' if a['detail'] else ''}{' '.join(a['detail'].split())}" for a in layout.on_the_pc(data, known)]


def place_name(page):
    return "Every page" if page == layout.EVERY else page or "Side display"


def where(problem):
    if problem.get("key") is None:
        return ""
    return f"{place_name(problem['page'])}, key {problem['key']}: "


# ---- setting up and running ------------------------------------------------------------------------------------
def find_speakers():
    from .airplay import discover
    return [{"name": name, "model": model, "address": address} for name, model, address in asyncio.run(discover())]


def _choose(names, args):
    """Ask which of the found speakers to use. Only called when somebody is there to answer."""
    for i, name in enumerate(names, 1):
        print(f"  {i}. {name}")
    while True:
        answer = ask('Which ones do you want to use? Numbers with spaces between, "all" or "none"', "all").lower()
        if answer == "none":
            return []
        if answer == "all":
            return names
        try:
            picks = [int(n) for n in answer.replace(",", " ").split()]
        except ValueError:
            picks = []
        if chosen := [names[n - 1] for n in dict.fromkeys(picks) if 1 <= n <= len(names)]:
            return chosen
        print("Type numbers from the list.")


def _choose_default(chosen, current):
    print('Where should a key play if it doesn\'t say? A number, "random", or "local" for this PC.')
    for i, name in enumerate(chosen, 1):
        print(f"  {i}. {name}")
    while True:
        answer = ask("Default speaker", str(chosen.index(current) + 1) if current in chosen else "1").lower()
        if answer in ("random", "local"):
            return answer
        if answer.isdigit() and 1 <= int(answer) <= len(chosen):
            return chosen[int(answer) - 1]


def cmd_setup(args):
    """find your speakers and write config.json"""
    old = {}
    if config.FILE.is_file():
        try:
            old = json.loads(config.FILE.read_text(encoding="utf-8-sig"))
            assert isinstance(old, dict)
        except (ValueError, AssertionError):
            raise UserError("config.json is damaged. Fix it, or delete it and run setup again.") from None
    previous = old.get("speakers") if isinstance(old.get("speakers"), dict) else {}
    wanted, search = args.speakers, args.speakers is not None and args.speakers != ["none"]
    if wanted is None:  # not said: keep what there is, or look (and ask, if somebody is there)
        search = not old and args.default is None
        if old and args.default is None and interactive(args):
            search = ask("There is a config.json already. Choose speakers again? y/n", "n").lower().startswith("y")
    chosen = list(previous)
    if wanted == ["none"]:
        chosen = []
    elif search:
        say = (lambda _text: None) if args.json else print
        say("Looking for AirPlay speakers on your network...")
        names = list(dict.fromkeys(s["name"] for s in find_speakers()))
        if wanted and wanted != ["all"]:
            from .airplay import same_name
            chosen = []
            for name in wanted:
                match = next((n for n in [*names, *previous] if same_name(n, name)), None)
                if not match:
                    raise UserError(f'No speaker called "{name}" was found. Found: {", ".join(names) or "none"}.')
                chosen.append(match)
            chosen = list(dict.fromkeys(chosen))
        elif not names:
            say(f"None found. Keeping the ones you had: {', '.join(previous)}. Check that they are on, and on the same network as this PC."
                if previous else "None found, so sounds will play on this PC for now. Run setup again once your speakers are on this network.")
            chosen = list(previous)
        else:
            chosen = _choose(names, args) if wanted is None and interactive(args) else names

    default = old.get("defaultSpeaker")
    if args.default is not None:
        default = next((n for n in chosen if n.casefold() == args.default.casefold()), None)
        if args.default in ("local", "random"):
            default = args.default
        if default is None:
            raise UserError(f'"{args.default}" can\'t be the default. Use one of: {", ".join([*chosen, "random", "local"])}.')
    elif default not in ("local", "random", *chosen) or (default == "random" and not chosen) or (default == "local" and search and not previous):
        default = chosen[0] if chosen else "local"
    if args.default is None and search and len(chosen) > 1 and interactive(args):
        default = _choose_default(chosen, default)

    cfg = {**config.DEFAULTS, **old, "token": old.get("token") or config.new_token(), "defaultSpeaker": default,
           "speakers": {n: previous.get(n) or {"volume": 40, "mark": n[:1].upper()} for n in chosen}}
    layout.add_example()
    if cfg["layout"] not in layout.names():
        cfg["layout"] = layout.names()[0]
    checked = config.check(cfg)
    config.save(cfg)

    note = ""
    if supervisor.running(checked):
        try:
            supervisor.request(checked, "PUT", "/api/config", {"speakers": cfg["speakers"], "defaultSpeaker": default})
        except UserError:
            note = "\nTo use the new settings, run: soundboard restart"
    else:
        try:
            supervisor.refuse_another(checked)
        except UserError as e:
            note = f"\n{e}"
    return Result({"speakers": chosen, "defaultSpeaker": default},
                  f"Saved config.json. Speakers: {', '.join(chosen) or 'none (this PC)'}. Default: {default}.{note}")


def cmd_start(_args):
    """start the soundboard server in the background"""
    supervisor.ensure(config.load())
    return Result({"running": True}, "The soundboard server is running.")


def cmd_stop(_args):
    """stop the soundboard server"""
    if not supervisor.stop(config.load()):
        raise UserError("The server didn't stop.")
    return Result({"running": False}, "The soundboard server is stopped.")


def cmd_restart(args):
    """stop and start, e.g. after editing config.json"""
    cmd_stop(args)
    return cmd_start(args)


def local_problems(name, cfg):
    """What won't work in a layout, found without the server."""
    known, broken = load_actions()
    found = [{"page": None, "key": None, "label": "", "message": f"Plug-in {p['plugin']}: {p['message']}"} for p in broken]
    if not layout.path_for(name).is_file():
        layout.load(name)  # raises: not there at all is "can't be done", not a problem in a layout
    try:
        data = layout.load(name)
    except UserError as e:
        return found + [{"page": None, "key": None, "label": "", "message": str(e)}]
    return found + layout.problems(data, known, cfg["speakers"])


def cmd_status(_args):
    """server, deck, layout, speakers and what's wrong"""
    cfg = config.load()

    def offline():
        try:
            return local_problems(cfg["layout"], cfg)
        except UserError as e:
            return [{"message": str(e)}]

    report = supervisor.status_report(cfg, offline)
    deck, folder = report["deck"], False
    with contextlib.suppress(UserError):
        folder = report["page"] in layout.folders(layout.load(report["layout"]))
    out = [f"Stream Dock Soundboard {__version__}",
           f"Server:    {'running on ' + report['server']['url'] if report['server']['running'] else 'not running'}",
           "Deck:      " + ("unknown (server not running)" if deck is None else
                           f"{deck.get('name') or 'connected'}" if deck.get("connected") else "not connected"),
           f"Layout:    {report['layout']}" + (f", {'folder' if folder else 'page'} {report['page']}" if report["page"] else ""),
           f"Autostart: {'yes' if report['autostart'] else 'no (soundboard autostart on)'}",
           "Speakers:" + ("" if report["speakers"] else " none")]
    out += [f"  {n}: {s.get('state', 'configured')}, volume {s.get('volume')}" for n, s in report["speakers"].items()]
    out += ["Problems:" if report["problems"] else "No problems.", *lines(report["problems"])]
    return Result(report, "\n".join(out), PROBLEMS if report["problems"] else 0)


def cmd_open(_args):
    """open the editor page (starts the server if needed)"""
    cfg = config.load()
    supervisor.ensure(cfg)
    url = f"http://127.0.0.1:{cfg['port']}/"
    if not webbrowser.open(url + "#" + cfg["token"]):
        raise UserError('No web browser could be opened. Use the Start menu entry "Stream Dock Soundboard" (soundboard shortcut).')
    return Result({"url": url}, "Opened the editor in your browser.")


def cmd_speakers(_args):
    """find the AirPlay speakers on your network"""
    found = find_speakers()
    text = "\n".join(f"{s['name']}  ({s['model']}, {s['address']})" for s in found)
    return Result({"found": found}, text or "No AirPlay speakers found. Is this PC on the same network as they are?",
                  0 if found else PROBLEMS)


def cmd_test(args):
    """play dings: one on the first speaker, two on the second..."""
    cfg = config.load()
    supervisor.ensure(cfg)
    reply = supervisor.request(cfg, "POST", "/api/test", {"speaker": args.speaker} if args.speaker else {}, timeout=30)
    return Result(reply, "\n".join(f"{n}: {d} ding{'s' if d > 1 else ''}" for n, d in reply["dings"].items())
                  or "No speakers are set up.")


# ---- looking around --------------------------------------------------------------------------------------------
def _field_text(field, indent="    "):
    extra = [field["type"]]
    if options := field.get("options"):
        extra = ["|".join(str(o["value"]) for o in options)]
    if "min" in field or "max" in field:
        extra.append(f"{field.get('min', '')}..{field.get('max', '')}{field.get('unit', '')}")
    if only := field.get("only"):
        extra.append("when " + " and ".join(f"{k} is {'/'.join(map(str, v))}" for k, v in only.items()))
    text = [f"{indent}{field['name']} ({', '.join(extra)}; default {json.dumps(field['default'])}) - {field['label']}"
            + (f". {field['help']}" if field.get("help") else "")]
    for sub in field.get("fields", []):
        text.append(_field_text(sub, indent + "    "))
    return "\n".join(text)


def cmd_actions(args):
    """what keys can do, with all their settings"""
    known, broken = load_actions()
    if args.id and args.id not in known:
        raise UserError(f'There is no action "{args.id}". Actions: {", ".join(sorted(known))}.')
    found = [known[i].describe() for i in ([args.id] if args.id else known)]
    out = []
    for a in found:
        out.append(f"{a['id']} - {a['name']} [{a['category']}]: {a['description']}")
        out += [_field_text(f) for f in a["fields"]]
    out += [f"Plug-in {p['plugin']} doesn't load: {p['message']}" for p in broken]
    return Result({"actions": found, "pluginProblems": broken}, "\n".join(out), PROBLEMS if broken else 0)


def cmd_sounds(args):
    """the sounds in sounds/ (give words to search)"""
    words = " ".join(args.search).casefold().split()
    found = [s for s in library.scan() if all(w in f"{s['file']} {s['name']}".casefold() for w in words)]
    out = [f"{s['file']}  ({'unreadable: ' + s['error'] if 'error' in s else str(s['seconds']) + ' s, ' + s['mode']})" for s in found]
    return Result({"sounds": found}, "\n".join(out) or "No sounds found.")


def cmd_icons(_args):
    """the pictures a key can show"""
    names = library.icon_names()
    return Result({"icons": names}, "\n".join(names) or "No icons.")


def cmd_layouts(_args):
    """list the layouts"""
    names, active = layout.names(), settings()["layout"]
    return Result({"layouts": names, "active": active},
                  "\n".join(f"{'*' if n == active else ' '} {n}" for n in names) or "No layouts yet.")


def _label(data, page, key, known):
    """What the key is called on the deck when it's seen on this page (None: on any page)."""
    if key.get("label"):
        return str(key["label"])
    target, main = layout.goes_to(key), layout.main_pages(data)
    if key["action"] == "folder" and isinstance(key.get("settings"), dict):
        target = key["settings"].get("page")
    elif target == "back":
        target = "Back"
    elif target in ("next", "previous"):
        if page is None:
            target = target.title()  # on every page: there is no one page to name
        else:
            here = main.index(page) if page in main else 0
            target = main[(here + (1 if target == "next" else -1)) % len(main)] if len(main) > 1 else None
    kind = known.get(key["action"])
    return str(target or (kind.name if kind else key["action"]))


def _grid(data, page, problems, known):
    """A page as the 5x3 keys, the way it sits on the deck. Without a page: the keys for every page."""
    width = 14
    name = page["name"] if page else None
    if page:
        shown = layout.on_page(data, page)
        title = f"{'Folder' if page.get('folder') else 'Page'}: {name}"
        title += f"  (shows for {', '.join(page['apps'])})" if page.get("apps") else ""
    else:
        shown = {position: (layout.EVERY, key) for position, key in data.get("everyPage", {}).items()}
        title = "Every page:"
    bad = {(p["page"], p["key"]) for p in problems}
    edge = "+" + ("-" * width + "+") * 5
    out = [title, edge]
    for row in range(3):
        cells = []
        for column in range(5):
            number = str(row * 5 + column + 1)
            if number not in shown:
                cells.append((number, "", ""))
                continue
            place, key = shown[number]
            mark = (" *" if page and place == layout.EVERY else "") + (" !" if (place, number) in bad else "")
            automatic = page and place == name and number not in page.get("keys", {})  # a folder's own Back key
            cells.append((number + mark, _label(data, name, key, known), "(automatic)" if automatic else key["action"]))
        out += ["|" + "|".join(f" {c[line][:width - 2]:<{width - 2}} " for c in cells) + "|" for line in range(3)]
        out.append(edge)
    return "\n".join(out)


def cmd_show(args):
    """show a layout as 5x3 grids, the way the deck shows each page"""
    cfg = settings()
    name = args.layout or cfg["layout"]
    data = layout.load(name)
    known, _broken = load_actions()
    problems = layout.problems(data, known, cfg["speakers"])
    pages = data["pages"]
    if args.page is not None:
        pages = [] if args.page == layout.EVERY else [_page(data, args.page)]
    shown = {p["name"]: {position: {"from": place, "key": key} for position, (place, key) in layout.on_page(data, p).items()}
             for p in pages}
    if args.page is not None:  # only what is seen there
        seen = {(found["from"], position) for keys in shown.values() for position, found in keys.items()}
        problems = [p for p in problems if (p["page"], p["key"]) in seen or p["page"] in (args.page, *shown)]
    grids = [_grid(data, p, problems, known) for p in pages] or [_grid(data, None, problems, known)]
    out = [f"Layout: {name}", *grids]
    if pages and data.get("everyPage"):
        out.append('* = on every page (show --page "*")')
    if data.get("side"):
        out.append("Side display: " + ", ".join(f"s{n} {k.get('label') or k['action']}" for n, k in sorted(data["side"].items())))
    part = data if args.page is None else {"pages": pages, "everyPage": data.get("everyPage", {})}
    if found := acts(part, known):
        out += ["What keys do on this PC:", *found]
    if problems:
        out += ["Problems:", *lines(problems)]
    return Result({"name": name, "data": {**data, "pages": pages}, "shown": shown, "onThePc": layout.on_the_pc(part, known), "problems": problems}, "\n".join(out))


def cmd_check(args):
    """list everything that won't work in a layout"""
    cfg = settings()
    name = args.layout or cfg["layout"]
    problems = local_problems(name, cfg)
    text = "\n".join([f"{name}: {len(problems)} problem{'s' if len(problems) != 1 else ''}", *lines(problems)])
    return Result({"layout": name, "problems": problems}, text if problems else f"{name}: no problems.",
                  PROBLEMS if problems else 0)


def cmd_picture(args):
    """save a picture of the deck as it looks now"""
    cfg = config.load()
    supervisor.ensure(cfg)
    part = "deck" if args.key is None else quote(args.key, safe="")
    png = supervisor.request(cfg, "GET", f"/api/picture/{part}.png", raw=True)
    path = Path(args.file)
    try:
        path.write_bytes(png)
    except OSError as e:
        raise UserError(f"Can't write {args.file}: {e.strerror}.") from None
    return Result({"file": str(path)}, f"Saved {path}.")


# ---- changing layouts ------------------------------------------------------------------------------------------
def _page(data, name, create=False):
    pages = data["pages"]
    found = next((p for p in pages if p["name"] == name), None)
    if not found:
        close = [p for p in pages if p["name"].casefold() == name.casefold()]
        found = close[0] if len(close) == 1 else None
    if not found:
        if not create:
            raise UserError(f'There is no page called "{name}". There are: {", ".join(p["name"] for p in pages)}.')
        found = {"name": name, "keys": {}}
        pages.append(found)
    return found


def _place(data, page, key, create=False):
    """(the dict of keys, the position in it, the page's name). Keys s1..s3 are the side display, page "*" every page."""
    if key.lower() in ("s1", "s2", "s3"):
        return data.setdefault("side", {}), key[1], None
    if key not in layout.KEYS:
        raise UserError(f'There is no key "{key}". Keys are 1 to 15 (row by row from the top left), s1 to s3 for the side display.')
    if page == layout.EVERY:
        return data.setdefault("everyPage", {}), key, page
    page = _page(data, page, create)
    return page.setdefault("keys", {}), key, page["name"]


def _keys_of(data, page):
    if page is None:
        return data.get("side", {})
    return data.get("everyPage", {}) if page == layout.EVERY else _page(data, page).get("keys", {})


def _why_empty(data, page, position):
    """A page has no key of its own there: what the deck shows there all the same, in words ("" if nothing)."""
    if page in (None, layout.EVERY) or not (found := layout.on_page(data, _page(data, page)).get(position)):
        return ""
    if found[0] == layout.EVERY:
        return f'The key that shows there is on every page (PAGE "*", key {position}).'
    return "That is the folder's Back key. It comes by itself and isn't in the file."


def _saved(name, data, page, key, done):
    """Save, and report what's wrong with the key that was written."""
    cfg = settings()
    if not data.get("everyPage"):
        data.pop("everyPage", None)
    layout.save(name, data)
    known, _broken = load_actions()
    position = key[1] if page is None else key
    stuck = layout.trapped(data)  # a key can fill a folder's last way out
    problems = [p for p in layout.problems(data, known, cfg["speakers"])
                if (p["page"], p["key"]) == (page, position) or p in stuck]
    keys = _keys_of(data, page)
    text = "\n".join([done, *lines(problems)])
    return Result({"layout": name, "page": page, "key": key, "value": keys.get(position), "problems": problems},
                  text, PROBLEMS if problems else 0)


def _json_key(text):
    if text == "-":
        if sys.stdin is None or sys.stdin.isatty():
            raise UserError('"-" reads the key from a pipe; nothing is being piped in.')
        text = sys.stdin.buffer.read().decode("utf-8-sig")
    try:
        key = json.loads(text)
    except ValueError as e:
        raise UserError(f"The key isn't valid JSON ({e}). If your shell eats the quotes, use --action and --set.") from None
    if key is not None and not isinstance(key, dict):
        raise UserError('The key must be an object like {"action": "sound"}.')
    return key


def cmd_set_key(args):
    """put something on a key"""
    name = args.layout or settings()["layout"]
    data = layout.load(name)
    keys, position, page = _place(data, args.page, args.key, args.create)
    given = {n: getattr(args, n) for n in ("label", "icon", "color") if getattr(args, n) is not None}
    values = parse_values(args.set)
    if args.json_key is not None:
        if args.action or values or given:
            raise UserError("Give the key either as JSON or with --action/--set/--label, not both.")
        key = _json_key(args.json_key)
    else:
        if args.action:
            key = {"action": args.action, **given}
        elif position in keys and (values or given):  # change what's there
            key = {**copy.deepcopy(keys[position]), **given}
        else:
            raise UserError("Say what the key does: --action ID (see: soundboard actions), or a JSON object.")
        if values:
            key["settings"] = {**(key.get("settings") or {}), **values}
    made = ""
    if key is None:
        keys.pop(position, None)
    else:
        keys[position] = key
        if key.get("action") == "folder" and isinstance(wanted := (key.get("settings") or {}).get("page"), str):
            close = [f for f in layout.folders(data) if f.casefold() == wanted.casefold()]
            if wanted not in close and len(close) == 1:  # page names ignore case here too
                key["settings"]["page"] = close[0]
            elif args.create and wanted not in [p["name"] for p in data["pages"]]:
                data["pages"].append({"name": wanted, "folder": True, "keys": {}})
                made = f'\nMade the folder "{wanted}". Put keys in it with: soundboard set-key "{wanted}" 1 --action ...'
    at = f"{'the side display' if page is None else 'every page' if page == layout.EVERY else page}, key {args.key}"
    return _saved(name, data, page, args.key.lower(), f"{'Cleared' if key is None else 'Set'} {at} in {name}.{made}")


def cmd_clear_key(args):
    """empty a key"""
    name = args.layout or settings()["layout"]
    data = layout.load(name)
    keys, position, page = _place(data, args.page, args.key)
    had = keys.pop(position, None) is not None
    why = _why_empty(data, page, position)
    if had:
        place = "the side display" if page is None else "every page" if page == layout.EVERY else page
        done = f"Cleared {place}, key {args.key}. {why}".rstrip()
    else:
        done = why or "That key was already empty."
    return _saved(name, data, page, args.key.lower(), done)


def cmd_move_key(args):
    """move a key; if the other place is taken, the two swap"""
    name = args.layout or settings()["layout"]
    data = layout.load(name)
    source, from_position, from_page = _place(data, args.page, args.key)
    target, to_position, to_page = _place(data, args.to_page, args.to_key, args.create)
    if from_position not in source:
        raise UserError(f"There is nothing on key {args.key} to move. {_why_empty(data, from_page, from_position)}".rstrip())
    moving, other = source.pop(from_position), target.pop(to_position, None)
    target[to_position] = moving
    if other is not None:
        source[from_position] = other
    return _saved(name, data, to_page, args.to_key.lower(), "Swapped the two keys." if other is not None else "Moved the key.")


PAGE_BUTTONS = {"14": "previous", "15": "next"}


def cmd_page_buttons(args):
    """put previous and next page at the bottom right of every page ("off" takes them away)"""
    name = args.layout or settings()["layout"]
    data = layout.load(name)
    every = data.setdefault("everyPage", {})
    for position, target in PAGE_BUTTONS.items():
        ours = layout.goes_to(every.get(position, {})) == target
        if args.state == "off":
            if ours:
                del every[position]
        elif position in every and not ours:
            raise UserError(f'Every page already has something else on key {position}. Clear it first: soundboard clear-key "*" {position}')
        elif not ours:
            every[position] = {"action": "page", "settings": {"page": target}}
    if not every:
        del data["everyPage"]
    layout.save(name, data)
    own = [f"{p['name']} key {n}" for p in data["pages"] for n in PAGE_BUTTONS if n in p.get("keys", {})]
    if args.state == "off":
        text = "The page buttons are gone."
    else:
        text = "Keys 14 and 15 of every page now go to the previous and next page (folders have a Back key instead)."
        if own:
            text += f"\nThese pages keep their own key there: {', '.join(own)}."
    return Result({"layout": name, "everyPage": data.get("everyPage", {}), "ownKeys": own}, text)


def cmd_new(args):
    """make a new layout"""
    if layout.path_for(args.layout).exists():
        raise UserError(f'There is already a layout called "{args.layout}".')
    data = layout.load(args.source) if args.source else layout.empty()
    layout.save(args.layout, data)
    return Result({"layout": args.layout, "data": data},
                  f"Made layouts/{args.layout}.json. To put it on the deck: soundboard use \"{args.layout}\"")


def count(items, what):
    return f"{len(items)} {what}{'' if len(items) == 1 else 's'}"


def cmd_export_pack(args):
    """put a layout with its sounds and icons into one zip, to give to somebody"""
    from . import pack
    name = args.layout or settings()["layout"]
    file = Path(args.file or f"{name}.zip")
    if file.exists() and not args.replace:
        raise UserError(f"{file} is already there. Add --replace, or choose another file.")
    done = pack.export(name, file)
    return Result({**done, "file": str(file)},
                  f"Made {file}: the layout {done['layout']} with {count(done['sounds'], 'sound')} and {count(done['icons'], 'icon')} of your own.\n"
                  "Before you share it: it holds everything on the keys, also typed text, commands and passwords in web requests. "
                  "And are you allowed to share the sounds and pictures?")


def cmd_import_pack(args):
    """install a zip with sounds, icons or layouts"""
    from . import pack
    if not Path(args.file).is_file():
        raise UserError(f"There is no file {args.file}.")
    try:
        done = pack.install(args.file, args.name, args.replace, settings()["speakers"])
    except pack.Exists as e:
        raise UserError(f"{e} Add --replace to put the new files over it, or --name for another name.") from None
    out = [f"Installed {done['name']}: {count(done['sounds'], 'sound')}, {count(done['icons'], 'icon')}, {count(done['layouts'], 'layout')}."]
    if done["unknownSpeakers"]:
        out.append(f"  You have no speaker called {', '.join(done['unknownSpeakers'])}: those keys use your default speaker.")
    out += [f"  Left out {item['file']}: {item['why']}" for item in done["leftOut"]]
    known, _broken = load_actions()
    for name in done["layouts"]:
        found = acts(layout.load(name), known)
        out += [f'Layout "{name}" is ready. Put it on the deck with: soundboard use "{name}"']
        out += ["Its keys can do this on your PC, so read it before you use the layout:", *found] if found else ["It has no commands, keystrokes or web requests."]
    return Result(done, "\n".join(out))


def cmd_use(args):
    """put a layout on the deck"""
    layout.load(args.layout)
    cfg = config.load()
    if supervisor.running(cfg):
        supervisor.request(cfg, "POST", f"/api/layouts/{quote(args.layout)}/activate", {})
    else:  # take the file as it is, so nothing else in it gets rewritten
        raw = json.loads(config.FILE.read_text(encoding="utf-8-sig"))
        config.save({**raw, "layout": args.layout})
    return Result({"active": args.layout}, f'The deck now uses "{args.layout}".')


# ---- doing things ----------------------------------------------------------------------------------------------
def _server(path, body, timeout=30):
    cfg = config.load()
    supervisor.ensure(cfg)
    return supervisor.request(cfg, "POST", path, body, timeout=timeout)


def cmd_page(args):
    """show a page or folder on the deck (a name, next, previous or back)"""
    if args.name == layout.EVERY:
        raise UserError(mcp.NOT_A_PAGE)
    return Result(_server("/api/page", {"page": args.name}), f"Went to page {args.name}.")


def cmd_press(args):
    """press a key as if on the deck (it really does what the key does)"""
    page = args.page
    if page == layout.EVERY:  # press it on a page where it shows
        page = mcp.page_showing(layout.load(settings()["layout"]), args.key)
    body = {"key": args.key, **({"page": page} if page is not None else {})}
    reply = _server("/api/press", body)
    return Result(reply, reply.get("note") or f"Pressed key {args.key}.")


def cmd_run_action(args):
    """do an action once, without a key"""
    reply = _server("/api/run", {"action": args.action, "settings": parse_values(args.values)})
    return Result(reply, f"Ran {args.action}.")


def cmd_stop_sounds(_args):
    """stop all sounds"""
    cfg = config.load()
    reply = supervisor.request(cfg, "POST", "/api/stop", {}) if supervisor.running(cfg) else {}
    return Result(reply, "All sounds are stopped.")


# ---- Windows ---------------------------------------------------------------------------------------------------
def _shortcut(path, target, arguments=""):
    values = {"HPSB_LNK": str(path), "HPSB_TARGET": str(target), "HPSB_ARGS": arguments, "HPSB_DIR": str(ROOT)}
    # Not with the better known WScript.Shell: it can't handle folders or user names in other alphabets
    script = ("$ErrorActionPreference = 'Stop'; $folder = (New-Object -ComObject Shell.Application).NameSpace((Split-Path $env:HPSB_LNK)); "
              "$s = $folder.ParseName((Split-Path $env:HPSB_LNK -Leaf)).GetLink; $s.Path = $env:HPSB_TARGET; "
              "$s.Arguments = $env:HPSB_ARGS; $s.WorkingDirectory = $env:HPSB_DIR; $s.Save()")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")  # it can only change shortcuts that are there
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                       env={**os.environ, **values}, check=True, capture_output=True, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
        raise UserError("Windows didn't let us make the shortcut.") from None


def _pythonw():
    return Path(sys.executable).with_name("pythonw.exe")


def cmd_autostart(args):
    """on or off: start when you sign in to Windows"""
    if args.state == "off":
        supervisor.AUTOSTART.unlink(missing_ok=True)
        return Result({"autostart": False}, "It no longer starts with Windows.")
    _shortcut(supervisor.AUTOSTART, _pythonw(), "-m soundboard run")
    return Result({"autostart": True}, "The soundboard now starts when you sign in.")


def cmd_shortcut(_args):
    """add "Stream Dock Soundboard" to the Start menu"""
    _shortcut(supervisor.MENU_ENTRY, _pythonw(), "-m soundboard open")
    return Result({"shortcut": "Stream Dock Soundboard"}, 'Added "Stream Dock Soundboard" to the Start menu.')


def cmd_uninstall(_args):
    """stop, and remove the startup and Start menu entries"""
    note = ""
    if config.FILE.is_file():
        try:
            if not supervisor.stop(config.load()):
                note = " The server is still running; end it in Task Manager."
        except UserError as e:
            note = f" Couldn't stop the server: {e}"
    supervisor.AUTOSTART.unlink(missing_ok=True)
    supervisor.MENU_ENTRY.unlink(missing_ok=True)
    return Result({"uninstalled": not note}, f"Done. You can now delete this folder.{note}", CANT if note else 0)


def cmd_mcp(_args):
    """the MCP server for AI assistants (stdio)"""
    return mcp.main()


def cmd_run(_args):
    """(used at startup) keep the server running"""
    return supervisor.main(config.load())


def cmd_serve(_args):
    """(used by run) the server itself"""
    from . import server
    return server.main()


# ---- the command line itself -----------------------------------------------------------------------------------
NO_JSON = ("run", "serve", "mcp")


def build_parser():
    parser = Parser(prog="soundboard", description="Sounds, macros and plug-ins for a Stream Dock.",
                    epilog='PAGE is a page or a folder, or "*" for the keys on every page. Exit codes: 0 fine, 1 problems '
                           "found, 2 can't be done. Guide for AI assistants: AGENTS.md")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", metavar="<command>", parser_class=Parser)

    def add(name, function, *arguments):
        sub = commands.add_parser(name, help=function.__doc__, description=function.__doc__)
        sub.set_defaults(function=function)
        if name not in NO_JSON:
            sub.add_argument("--json", action="store_true", help="print the result as JSON")
        for names, options in arguments:
            sub.add_argument(*names, **options)

    def arg(*names, **options):
        return names, options

    in_layout = arg("--layout", metavar="L", help="which layout (default: the one on the deck)")
    create = arg("--create", action="store_true", help="make the page, or the folder a folder key opens, if it isn't there")
    page_key = (arg("page", metavar="PAGE", help='a page or folder; "*" = every page'),
                arg("key", metavar="KEY", help="1-15, or s1-s3 for the side display"))

    add("setup", cmd_setup, arg("--speakers", nargs="+", metavar="NAME", help="all, none, or speaker names"),
        arg("--default", metavar="NAME", help="a speaker, random or local"))
    add("start", cmd_start)
    add("stop", cmd_stop)
    add("restart", cmd_restart)
    add("status", cmd_status)
    add("open", cmd_open)
    add("speakers", cmd_speakers)
    add("test", cmd_test, arg("speaker", nargs="?", metavar="SPEAKER"))
    add("actions", cmd_actions, arg("id", nargs="?", metavar="ID"))
    add("sounds", cmd_sounds, arg("search", nargs="*", metavar="SEARCH"))
    add("icons", cmd_icons)
    add("layouts", cmd_layouts)
    add("use", cmd_use, arg("layout", metavar="LAYOUT"))
    add("new", cmd_new, arg("layout", metavar="LAYOUT"), arg("--from", dest="source", metavar="OTHER", help="copy this one"))
    replace = arg("--replace", action="store_true", help="also if it is there already")
    add("export-pack", cmd_export_pack, arg("layout", nargs="?", metavar="LAYOUT"), arg("file", nargs="?", metavar="FILE.zip"), replace)
    add("import-pack", cmd_import_pack, arg("file", metavar="FILE.zip"), arg("--name", metavar="NAME", help="what to call it (default: the file's name)"), replace)
    add("show", cmd_show, arg("layout", nargs="?", metavar="LAYOUT"), arg("--page", metavar="P", help='only this page or folder; "*" = the keys on every page'))
    add("check", cmd_check, arg("layout", nargs="?", metavar="LAYOUT"))
    add("picture", cmd_picture, arg("file", metavar="FILE.png"), arg("--key", metavar="N", help="one key: 1-15, s1-s3"))
    add("set-key", cmd_set_key, *page_key,
        arg("json_key", nargs="?", metavar="JSON", help='the whole key, or - to read it from a pipe; null clears'),
        arg("--action", metavar="ID"), arg("--set", nargs="+", action="extend", metavar="name=value"),
        arg("--label"), arg("--icon", help='"" for none'), arg("--color", help="like #3498DB"), in_layout, create)
    add("clear-key", cmd_clear_key, *page_key, in_layout)
    add("move-key", cmd_move_key, *page_key, arg("to_page", metavar="PAGE"), arg("to_key", metavar="KEY"), in_layout, create)
    add("page-buttons", cmd_page_buttons, arg("state", nargs="?", choices=("on", "off"), default="on"), in_layout)
    add("page", cmd_page, arg("name", metavar="NAME"))
    add("press", cmd_press, arg("key", metavar="KEY"), arg("--page", metavar="P"))
    add("run", cmd_run_or_action, arg("action", nargs="?", metavar="ACTION"), arg("values", nargs="*", metavar="name=value"),
        arg("--json", action="store_true", help="print the result as JSON"))
    add("stop-sounds", cmd_stop_sounds)
    add("autostart", cmd_autostart, arg("state", choices=("on", "off")))
    add("shortcut", cmd_shortcut)
    add("uninstall", cmd_uninstall, arg("--yes", action="store_true", help=argparse.SUPPRESS))
    add("mcp", cmd_mcp)
    add("serve", cmd_serve)
    return parser


def cmd_run_or_action(args):
    """ACTION [name=value ...]: do it once. Without ACTION: keep the server running (used at startup)"""
    return cmd_run_action(args) if args.action else cmd_run(args)


def _utf8():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # piped output is cp1252 on Windows otherwise
            stream.reconfigure(encoding="utf-8", errors="replace")


def _complain(message, as_json, command):
    if sys.stderr:
        print(json.dumps({"error": message}, ensure_ascii=False) if as_json else message, file=sys.stderr)
        return
    # pythonw: no window to say it in
    with contextlib.suppress(OSError):
        (ROOT / "logs").mkdir(exist_ok=True)
        with open(ROOT / "logs" / "supervisor.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    if command == "open" and os.name == "nt":  # somebody clicked the Start menu entry and is waiting
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "Stream Dock Soundboard", 0x30)


def main(argv=None):
    _utf8()
    argv = sys.argv[1:] if argv is None else list(argv)
    as_json, command = "--json" in argv, argv[0] if argv else None
    try:
        parser = build_parser()
        args = parser.parse_args(argv)
        if not args.command:
            parser.print_help()
            return 0
        args.json = getattr(args, "json", False)
        with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():
            result = args.function(args)
        if not isinstance(result, Result):
            return result or 0
        if sys.stdout:
            print(json.dumps(result.data, ensure_ascii=False, indent=2) if args.json else result.text)
        return result.code
    except UserError as e:
        _complain(str(e), as_json, command)
    except KeyboardInterrupt:
        _complain("Stopped.", as_json, command)
    except Exception as e:
        logging.getLogger("soundboard").debug("command failed", exc_info=True)
        _complain(f"Something went wrong: {type(e).__name__}: {e}", as_json, command)
    return CANT


if __name__ == "__main__":
    sys.exit(main())
