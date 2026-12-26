"""Find the sounds in sounds/ and the pictures in icons/, and guess a name, icon and mode for each sound."""
import io
import os
import re
from functools import lru_cache
from pathlib import Path

import miniaudio
from PIL import Image

from . import ICONS, SOUNDS, UserError

EXTENSIONS = (".mp3", ".wav", ".ogg", ".flac")
ICON_EXTENSIONS = (".png", ".jpg", ".gif")
MAX_FRAMES = 60        # of a picture that moves
MAX_SOUND, MAX_ICON = 500 * 1024 * 1024, 20 * 1024 * 1024
BAD_NAME = re.compile(r'[<>:"|?*\x00-\x1f]|^(con|prn|aux|nul|com\d|lpt\d)(\.|$)|^\.*$', re.I)  # what Windows can't use
SHIPPED_ICONS = frozenset("""
arrow-left arrow-right bell bolt bulb burst camera chip clock coffee dice door film fire folder game gauge
gear globe heart home horn keyboard leaf link list message mic moon music mute people phone play rain scene
shuffle siren speaker star steps stop sun switch terminal text voice volume-down volume-up wind window
""".split())  # everybody has these, so packs leave them out
SHIPPED_SOUNDS = frozenset(f"demo/{name}.wav" for name in """
airhorn beep bell campfire countdown door-knock-1 door-knock-2 door-knock-3 heartbeat-loop music-calm music-tense
night-drone rain thunder wind
""".split())

# First match wins. Only a starting point: every key can name its own icon and mode.
ICON_WORDS = [
    (r"thunder|storm|lightning", "bolt"), (r"rain|drip|water|wave|ocean|river", "rain"),
    (r"wind|breeze|howl|vent", "wind"), (r"fire|flame|burn|campfire", "fire"),
    (r"alarm|siren|warning", "siren"), (r"bell|chime|ding|gong", "bell"), (r"horn|airhorn", "horn"),
    (r"door|gate|knock", "door"), (r"step|walk|foot|run", "steps"), (r"heart", "heart"),
    (r"drum|bang|boom|hit|explo", "burst"), (r"clap|applause|cheer|crowd|laugh", "people"),
    (r"voice|talk|speech|radio|chatter", "voice"), (r"beep|computer|robot|machine|hum|drone", "chip"),
    (r"music|song|theme|track|score", "music"), (r"bird|forest|tree|nature", "leaf"),
    (r"timer|countdown|clock|tick", "clock"),
]
LOOP_WORDS = r"loop|ambien|background|drone|\bhum\b|\blp\b|\brain\b|\bwind\b|\bfire\b|campfire|waves"


def full_path(file):
    """Absolute path of a sound (named relative to sounds/, or in full). Refuses anything outside sounds/.

    Works on the text of the path only: just looking at a network path like //server/x would make Windows log in to it."""
    path = Path(os.path.normpath(SOUNDS / file))
    if not path.is_relative_to(SOUNDS):
        raise UserError(f"{file} is outside the sounds folder.")
    return path


# By hand instead of miniaudio.decode_file(): that one can't open names like "café.wav" on Windows
_INFO = {".mp3": miniaudio.mp3_get_info, ".wav": miniaudio.wav_get_info,
         ".ogg": miniaudio.vorbis_get_info, ".flac": miniaudio.flac_get_info}


@lru_cache(maxsize=4096)
def _seconds(path, _mtime, _size):
    return _INFO[path.suffix.lower()](path.read_bytes()).duration


def seconds(path):
    """Length of an audio file. Raises UserError if it can't be read as audio."""
    path = Path(path)
    try:
        st = path.stat()
        return _seconds(path, st.st_mtime_ns, st.st_size)
    except FileNotFoundError:
        raise UserError(f"Missing audio file: {path.name}") from None
    except (miniaudio.MiniaudioError, KeyError, OSError):
        raise UserError(f"{path.name} can't be read as audio. Is it really a sound file, and not damaged?") from None


def _words(rel):
    return re.sub(r"[_\-.]+", " ", Path(rel).stem.lower())


def display_name(rel):
    name = re.sub(r"^\d+\s+", "", re.sub(r"[_\-.\s]+", " ", Path(rel).stem)).strip()
    return (name[:1].upper() + name[1:]) if name else Path(rel).stem


def icon_path(name):
    """The picture for an icon name ("bell", or "Pack/bell" for one in a folder), or None."""
    for ending in ICON_EXTENSIONS:
        path = Path(os.path.normpath(ICONS / f"{name}{ending}"))
        if path.is_relative_to(ICONS) and path.is_file():
            return path
    return None


def icon_names():
    """Every icon; those in folders last."""
    found = {p.relative_to(ICONS).with_suffix("").as_posix() for p in ICONS.rglob("*") if p.suffix.lower() in ICON_EXTENSIONS}
    return sorted(found, key=lambda name: ("/" in name, name.lower()))


def save_picture(data, path):
    """Turn a picture file of any usual kind into an icon. One that moves becomes a .gif instead of a .png. Returns the file."""
    if len(data) > MAX_ICON:
        raise UserError("That picture is too big.")
    try:
        with Image.open(io.BytesIO(data)) as picture:
            if (count := min(getattr(picture, "n_frames", 1), MAX_FRAMES)) > 1:
                frames, times = [], []
                for n in range(count):
                    picture.seek(n)
                    frame = picture.convert("RGBA")
                    frame.thumbnail((192, 192))
                    frames.append(frame)
                    times.append(max(int(picture.info.get("duration") or 100), 20))
                frames[0].save(path.with_suffix(".gif"), "GIF", save_all=True, append_images=frames[1:], duration=times, loop=0, disposal=2)
                return path.with_suffix(".gif")
            picture.thumbnail((384, 384))
            picture.convert("RGBA").save(path, "PNG")
            return path
    except Exception:  # damaged files make Pillow fail in all sorts of ways
        raise UserError("That file isn't a picture this program can read.") from None


def guess_icon(rel, available=None):
    available = icon_names() if available is None else available
    text = _words(rel)
    for pattern, icon in ICON_WORDS:
        if icon in available and re.search(pattern, text):
            return icon
    return "speaker"


def guess_mode(rel, length):
    folder, text = Path(rel).parent.as_posix().lower(), _words(rel)
    if re.search(r"music|soundtrack|score|songs", f"{folder} {text}"):
        return "music"
    if re.search(LOOP_WORDS, text) or re.search(r"loop|ambien", folder):
        return "loop"
    return "toggle" if length >= 5 else "shot"


def scan():
    """Every playable sound in sounds/, sorted by path. Unreadable files are listed with an "error"."""
    icons, found = icon_names(), []
    for path in sorted(SOUNDS.rglob("*"), key=lambda p: p.as_posix().lower()):
        if path.suffix.lower() not in EXTENSIONS or not path.is_file():
            continue
        rel = path.relative_to(SOUNDS).as_posix()
        item = {"file": rel, "name": display_name(rel), "folder": rel.rpartition("/")[0],
                "icon": guess_icon(rel, icons)}
        try:
            item["seconds"] = round(seconds(path), 1)
            item["mode"] = guess_mode(rel, item["seconds"])
        except UserError as e:
            item.update(seconds=None, mode="shot", error=str(e))
        found.append(item)
    return found
