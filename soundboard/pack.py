"""Packs: a zip with sounds, pictures and layouts, to give to somebody else.

Any zip will do; there is no list of contents to write. Files are told apart by their type, wherever they are in it. What
is installed goes into a folder with the pack's name in sounds/ and icons/, so it never mixes with your own files, and
layouts/ gets the layouts under a free name. A pack can't bring plug-ins, and nothing in it runs by being installed."""
import contextlib
import copy
import json
import lzma
import re
import shutil
import struct
import tempfile
import threading
import unicodedata
import zipfile
import zlib
from pathlib import Path

from . import CACHE, UserError, layout, library
from .action import SPEAKER_WORDS

PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
NOTES = (".txt", ".md")          # who made it, and what you may do with it
MAX_FILES, MAX_BYTES = 5000, 2_000_000_000
NOT_FILES = ("label", "text", "command", "target", "arguments", "url", "link", "headers", "body")  # settings that never name a sound
MAX_PATH = 250                   # letters in a full path; Windows stops at 260
DAMAGED = (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, lzma.LZMAError, struct.error, EOFError, ValueError, OverflowError,
           NotImplementedError)
_NAME = re.compile(r"\w[\w -]{0,49}")
_busy = threading.Lock()         # two at the same time could choose the same free name


class Exists(UserError):
    """There is a pack with this name already."""


def name_from(file):
    """A name for a pack from its file name; browsers add " (1)" to the second download."""
    stem = re.sub(r"\s*\(\d+\)$", "", re.sub(r"\.zip$", "", Path(file).name, flags=re.I))
    return _good_name(stem)


def _good_name(text):
    name = re.sub(r"[^\w -]+", "-", unicodedata.normalize("NFC", text)).strip(" -_")[:50].strip(" -_") or "Pack"
    return f"{name} pack" if library.BAD_NAME.search(name) or name.lower() == "demo" else name


def check_name(name):
    if not isinstance(name, str) or not _NAME.fullmatch(name) or name != name.strip() or library.BAD_NAME.search(name) or name.lower() == "demo":
        raise UserError(f'"{str(name)[:60]}" can\'t be the name of a pack: use letters, digits, spaces, - and _, 50 at most.')
    return name


def _strings(value, change, name=None):
    """Go through everything on the keys: change(setting name, text) returns what to put there instead."""
    if isinstance(value, dict):
        return {k: _strings(v, change, k) for k, v in value.items()}
    if isinstance(value, list):
        new = [_strings(v, change, name) for v in value]
        return list(dict.fromkeys(new)) if name == "speaker" else new  # two unknown speakers are one default
    return change(name, value) if isinstance(value, str) else value


def _keys(data, change):
    """The layout with `change` done on all its keys, and only there."""
    data = copy.deepcopy(data)
    for owner, field in [*((page, "keys") for page in data["pages"]), (data, "everyPage"), (data, "side")]:
        if owner.get(field):
            owner[field] = _strings(owner[field], change)
    return data


# ---- making one ------------------------------------------------------------------------------------------------
def export(layout_name, file, name=None):
    """Write a layout with the sounds and icons it uses into a zip. Those that come with the program are left out."""
    layout_name = layout.spelled(layout_name)
    data, name = layout.load(layout_name), check_name(name or _good_name(layout_name))
    sounds, icons = {}, {}   # file -> name in the pack

    def add(found, short, path):
        """Files from the pack's own folder lose that folder's name, so making a pack again doesn't nest them."""
        if path not in found:
            taken, inside = {n.lower() for n in found.values()}, short.removeprefix(f"{name}/")
            start, dot, ending = inside.rpartition(".") if found is sounds else (inside, "", "")
            tries = (inside, *(f"{start} {i}{dot}{ending}" for i in range(2, 10000)))
            found[path] = next(n for n in tries if n.lower() not in taken)
        return found[path]

    def change(setting, text):
        if setting == "speaker":
            return text if text in SPEAKER_WORDS else "default"  # yours mean nothing elsewhere
        if setting == "icon":
            path = library.icon_path(text) if text not in library.SHIPPED_ICONS else None
            return add(icons, path.relative_to(library.ICONS).with_suffix("").as_posix(), path) if path else text
        if text.lower().endswith(library.EXTENSIONS) and setting not in NOT_FILES:
            try:
                path = library.full_path(text)
            except UserError:
                return text
            if path.is_file():
                short = path.relative_to(library.SOUNDS).as_posix()
                return short if short.lower() in library.SHIPPED_SOUNDS else add(sounds, short, path)
        return text

    text, file = layout.as_bytes(_keys(data, change)), Path(file)
    half = file.with_name(file.name + ".tmp")  # so that a crash or a full disk doesn't leave half a pack
    try:
        with zipfile.ZipFile(half, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            z.writestr(f"layouts/{layout_name}.json", text)
            for folder, found in (("sounds", sounds), ("icons", icons)):
                for path, short in sorted(found.items(), key=lambda item: item[1]):
                    z.write(path, f"{folder}/{short}{path.suffix if folder == 'icons' else ''}")
        half.replace(file)
    except OSError as e:
        raise UserError(f"The pack couldn't be written ({e.strerror}).") from None
    finally:
        half.unlink(missing_ok=True)
    return {"name": name, "layout": layout_name, "sounds": sorted(sounds.values()), "icons": sorted(icons.values())}


# ---- installing one --------------------------------------------------------------------------------------------
def _file_name(item):
    """The name of a file in the zip. Only newer programs say that a name is in Unicode. From others it is still that
    (macOS), or it is in the letters of old DOS (Windows Explorer), and Python takes it for American DOS."""
    name = item.orig_filename
    if not item.flag_bits & 0x800:
        raw = name.encode("cp437", "replace")
        try:
            name = raw.decode("utf-8")
        except UnicodeDecodeError:
            name = raw.decode("oem", "replace")
    return unicodedata.normalize("NFC", name.replace("\\", "/"))  # macOS takes é apart into e and an accent


def _sort(z, homes):
    """What is in the zip: ({kind: {name it gets: member}}, {(kind, name in the zip): name it gets}, [{"file", "why"}] that
    can't be used). The names only differ for signs that Windows can't have in one, like the ? in a file from a Mac."""
    names, found, left_out, seen, members = {}, {"sounds": {}, "icons": {}, "layouts": {}, "notes": {}}, [], set(), []
    for item in z.infolist():
        parts = _file_name(item).split("/")
        if not parts[-1] or parts[0] == "__MACOSX" or parts[-1].startswith(".") or parts[-1].lower() in ("thumbs.db", "desktop.ini"):
            continue
        members.append((item, parts))
    if len(members) > MAX_FILES or sum(item.file_size for item, _parts in members) > MAX_BYTES:
        raise UserError("This pack is too big.")
    kinds = ("sounds", "icons", "layouts")
    while members and all(len(parts) > 1 and parts[0] == members[0][1][0] for _item, parts in members) and members[0][1][0].lower() not in kinds:
        members = [(item, parts[1:]) for item, parts in members]  # everything is in one folder

    for item, parts in members:
        if len(parts) > 1 and parts[0].lower() in kinds:
            parts = parts[1:]
        short, ending = "/".join(parts), Path(parts[-1]).suffix.lower()
        if ending in library.EXTENSIONS:
            kind = "sounds"
        elif ending in PICTURES:
            kind, short = "icons", short[:-len(ending)]
        elif ending == ".json":
            kind, short = "layouts", Path(parts[-1]).stem
        elif ending in NOTES or not ending and parts[-1].lower() in ("license", "licence", "readme", "credits"):
            kind, short = "notes", parts[-1] + ("" if ending else ".txt")
        else:
            left_out.append({"file": "/".join(parts), "why": "not a kind of file a pack can bring"})
            continue
        if kind != "layouts":
            original, short = short, "/".join(re.sub(r'[<>:"|?*\x00-\x1f]', "-", part).strip(" .") for part in short.split("/"))
            names[kind, original.lower()] = short
        if kind != "layouts" and (any(library.BAD_NAME.search(p) for p in short.split("/"))
                                  or len(str(homes.get(kind, homes["sounds"]) / short)) > MAX_PATH):
            left_out.append({"file": "/".join(parts), "why": "its name can't be used on this PC"})
        elif (kind, short.lower()) in seen:
            left_out.append({"file": "/".join(parts), "why": "there is another one with the same name"})
        else:
            seen.add((kind, short.lower()))
            found[kind][short] = item
    return found, names, left_out


def _free_name(name, also=()):
    """A layout name that isn't taken, from whatever the file was called."""
    name = unicodedata.normalize("NFKD", name.replace("ß", "ss"))
    name = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 _-]+", "", name)).strip(" _-")[:50].strip() or "Layout"
    taken = {n.lower() for n in (*layout.names(), *also)}
    return next(n for n in (name, *(f"{name} {i}" for i in range(2, 10000))) if n.lower() not in taken)


def install(file, name=None, replace=False, speakers=()):
    """Put a pack where the soundboard finds it: everything that can be used, or if that fails nothing at all. Files that
    are no good are left out and listed. Keys that name a speaker which isn't in `speakers` get the default one."""
    name = check_name(name if name is not None else name_from(file))
    homes = {"sounds": library.SOUNDS / name, "icons": library.ICONS / name}
    with _busy:
        if not replace and any(home.exists() for home in homes.values()):
            raise Exists(f'There already is a pack called "{name}".')
        CACHE.mkdir(exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="pack-", dir=CACHE))
        try:
            with zipfile.ZipFile(file) as z:
                if any(item.flag_bits & 1 for item in z.infolist()):
                    raise UserError("This pack has a password. Unpack it yourself and zip it again without one.")
                found, names, left_out = _sort(z, homes)
                ready, layouts = _unpack(z, found, left_out, work)
            if not ready["sounds"] and not ready["icons"] and not layouts:
                raise UserError("There are no sounds, pictures or layouts in this file that can be used.")
            layouts, unknown = _rename(layouts, name, names, ready, speakers)
            saved = _put(ready, layouts, homes, work)
        except DAMAGED:
            raise UserError("This isn't a zip file, or it is damaged.") from None
        except OSError as e:
            raise UserError(f"The pack couldn't be installed ({e.strerror or type(e).__name__}).") from None
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return {"name": name, "sounds": [f"{name}/{s}" for s in sorted(ready["sounds"])], "icons": [f"{name}/{s}" for s in sorted(ready["icons"])],
            "layouts": saved, "unknownSpeakers": unknown, "leftOut": left_out}


def _unpack(z, found, left_out, work):
    """Take the files out into `work` and check them there. Returns ({kind: {name: file}}, {name: layout})."""
    ready, layouts = {"sounds": {}, "icons": {}, "notes": {}}, {}
    for kind, items in found.items():
        for number, (short, item) in enumerate(items.items()):
            why = "damaged, or not really this kind of file"
            try:
                if kind == "layouts":
                    layouts[short] = _layout(z, item)
                    continue
                new = work / f"{kind}-{number}{'.png' if kind == 'icons' else Path(short).suffix.lower()}"
                if item.file_size > (library.MAX_ICON if kind == "icons" else library.MAX_SOUND):
                    why = "too big"
                    raise UserError(why)
                if kind == "icons":
                    new = library.save_picture(z.read(item), new)
                else:
                    with z.open(item) as source, open(new, "wb") as out:
                        shutil.copyfileobj(source, out, 1024 * 1024)
                    if kind == "sounds":
                        library.seconds(new)
                ready[kind][short] = new
            except (UserError, *DAMAGED) as e:
                if isinstance(e, NotImplementedError):
                    why = "packed in a way this program can't read; zip it again with Windows Explorer"
                left_out.append({"file": _file_name(item), "why": str(e) if kind == "layouts" and isinstance(e, UserError) else why})
    return ready, layouts


def _rename(layouts, name, names, ready, speakers):
    """Make the keys name the files where they are going to be. Returns the layouts by the names
    they get here, and the speakers that aren't here."""
    unknown, new = set(), {}
    for wanted in layouts:
        new[wanted] = _free_name(wanted, new.values())
    by_name = {wanted.lower(): name_here for wanted, name_here in new.items()}

    def change(setting, text):
        if setting == "speaker" and text not in (*SPEAKER_WORDS, *speakers):
            unknown.add(text)
            return "default"
        if setting == "layout":  # a key that switches to another layout of this pack
            return by_name.get(text.lower(), text)
        if setting == "speaker" or setting in NOT_FILES:
            return text
        kind = "icons" if setting == "icon" else "sounds"
        short = names.get((kind, unicodedata.normalize("NFC", text.replace("\\", "/")).lower()))
        return f"{name}/{short}" if short in ready[kind] else text

    return {new[wanted]: _keys(data, change) for wanted, data in layouts.items()}, sorted(unknown)


def _put(ready, layouts, homes, work):
    """Move the files to their places and save the layouts. If anything goes wrong, all is as it was before."""
    done, made, saved = [], [], []  # [(file, what was there before)], new folders, names of layouts
    try:
        for kind, files in ready.items():
            home = homes["icons"] if kind == "icons" or not ready["sounds"] else homes["sounds"]
            for short, new in files.items() if ready["sounds"] or ready["icons"] else ():
                target, before = home / f"{short}{new.suffix if kind == 'icons' else ''}", None
                made += [folder for folder in target.parents if not folder.exists()][::-1]
                target.parent.mkdir(parents=True, exist_ok=True)
                if kind == "icons":  # the same picture as another kind of file would still be found first
                    for other in (target.with_name(f"{Path(short).name}{e}") for e in library.ICON_EXTENSIONS if e != new.suffix):
                        if other.is_file():
                            other.replace(work / f"before-{len(done)}")
                            done.append((other, work / f"before-{len(done)}"))
                if target.is_dir():
                    raise UserError(f"There is a folder where {target.name} should go: {target}")
                if target.exists():
                    before = work / f"before-{len(done)}"
                    target.replace(before)
                done.append((target, before))
                shutil.move(new, target)
        for wanted, data in layouts.items():
            saved.append(_free_name(wanted))
            layout.save(saved[-1], data)
    except BaseException:
        for file in [layout.path_for(name) for name in saved]:
            file.unlink(missing_ok=True)
        for target, before in reversed(done):
            target.unlink(missing_ok=True)
            if before:
                before.replace(target)
        for folder in reversed(made):
            with contextlib.suppress(OSError):
                folder.rmdir()
        raise
    return saved


def _layout(z, item):
    if item.file_size > 5_000_000:
        raise UserError("too big")
    try:
        data = json.loads(z.read(item).decode("utf-8-sig"))
        layout.as_bytes(data)
    except (ValueError, RecursionError):
        raise UserError("not a layout") from None
    except UserError as e:
        raise UserError(f"not a layout that works: {e}") from None
    return data
