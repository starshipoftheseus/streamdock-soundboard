"""Draws what a key shows. Everything is drawn at twice the deck's size: the editor shows it like that, the deck gets
it scaled down, which keeps the edges smooth."""
import os
import time
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps

from . import library, rtl
from .config import ARROWS
from .deck import KEY_SIZE, POSITIONS, SIDE_SIZE

KEY, SIDE = (KEY_SIZE[0] * 2, KEY_SIZE[1] * 2), (SIDE_SIZE[0] * 2, SIDE_SIZE[1] * 2)
MAX_TEXT = 200  # letters; far more than fits, and finding out how much does fit takes time
BACKGROUND, WHITE, DIM, BAD = "#0B0C0E", "#FFFFFF", "#B9C1CA", "#D93025"
UP_ARROW = [(0, -11), (11, 2), (4, 2), (4, 11), (-4, 11), (-4, 2), (-11, 2)]


OTHER_FONTS = (  # scripts that Windows' normal font doesn't have (":1" is the second font in the file, the bold one)
    ("\u0600", "\u06ff", ("arialbd.ttf",)), ("\ufb50", "\ufefc", ("arialbd.ttf",)),     # Arabic, with its joined letters
    ("\u0900", "\u0dff", ("NirmalaB.ttf", "Nirmala.ttc:1")),               # of India and Sri Lanka
    ("\u0e00", "\u0eff", ("LeelaUIb.ttf",)), ("\u1780", "\u17ff", ("LeelaUIb.ttf",)),   # Thai, Lao, Khmer
    ("\u1000", "\u109f", ("mmrtextb.ttf",)), ("\u1200", "\u139f", ("ebrimabd.ttf",)),   # Burmese, Ethiopic
)


def _face(text):
    """Windows' normal font has no Chinese, Japanese or Korean letters and no emoji; others do."""
    highest = max(text, default="a")
    for first, last, names in OTHER_FONTS:
        if any(first <= letter <= last for letter in text):
            return names
    if any("\uac00" <= letter <= "\ud7a3" for letter in text):
        return ("malgunbd.ttf",)
    if "\u2e80" <= highest < "\U0001f000":
        return "YuGothB.ttc", "msyhbd.ttc", "malgunbd.ttf"
    if highest >= "\U0001f000" or any("\u2190" <= letter <= "\u2bff" for letter in text):
        return ("seguiemj.ttf",) if highest >= "\U0001f000" else ("seguisym.ttf",)
    return ("segoeuib.ttf",)


@lru_cache
def _font_from(names, size):
    for name in names:
        name, _, number = name.partition(":")
        file = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / name
        if file.is_file():
            return ImageFont.truetype(str(file), size, index=int(number or 0))
    return ImageFont.load_default(size)


def _font(size, text=""):
    return _font_from(_face(text), size)


def _wrap(draw, text, font, width, max_lines):
    """Break text into lines that fit. Returns None if it doesn't fit."""
    lines = [""]
    for paragraph, words in enumerate(line.split() for line in text.split("\n")):
        if paragraph:
            lines.append("")
        for word in words:
            longer = f"{lines[-1]} {word}".strip()
            if draw.textlength(longer, font=font) <= width:
                lines[-1] = longer
            elif draw.textlength(word, font=font) <= width and lines[-1]:
                lines.append(word)
            else:
                return None
    return lines if len(lines) <= max_lines else None


def _fit(draw, text, width, height, sizes, max_lines):
    """The biggest font that fits, and the text broken into lines. Cuts the text off if nothing fits."""
    for size in sizes:
        lines = _wrap(draw, text, _font(size, text), width, max_lines)
        if lines and len(lines) * size * 1.3 <= height:
            return _font(size, text), lines
    font, text = _font(sizes[-1], text), " ".join(text.split())
    lines, max_lines = [], max(1, min(max_lines, int(height / sizes[-1] / 1.3)))
    while text and len(lines) < max_lines:
        n = len(text)
        while n > 1 and draw.textlength(text[:n], font=font) > width:
            n -= 1
        if n < len(text) and len(lines) < max_lines - 1 and " " in text[:n + 1]:
            n = text.rindex(" ", 0, n + 1)  # between words, except on the last line
        lines.append(text[:n].strip())
        text = text[n:].strip()
    if text:
        lines[-1] = lines[-1][:-1].rstrip() + "…"
    return font, lines


def _write(draw, text, box, sizes, max_lines, color=WHITE, edge=None):
    """Write text in the middle of a box (left, top, right, bottom), as big as it fits."""
    left, top, right, bottom = box
    if turned := rtl.needed(text):
        text = rtl.join(text)
    font, lines = _fit(draw, text, right - left, bottom - top, sizes, max_lines)
    if turned:
        lines = [rtl.seen(line) for line in lines]
    draw.multiline_text(((left + right) / 2, (top + bottom) / 2), "\n".join(lines), font=font, fill=color, anchor="mm", align="center", spacing=0,
                        stroke_width=5 if edge else 0, stroke_fill=edge)


@lru_cache(maxsize=64)
def _times(path, _mtime):
    """When each picture of an icon that moves ends, in milliseconds."""
    ends, end = [], 0
    try:
        with Image.open(path) as source:
            for n in range(min(getattr(source, "n_frames", 1), library.MAX_FRAMES)):
                source.seek(n)
                end += max(int(source.info.get("duration") or 100), 20)
                ends.append(end)
    except Exception:  # damaged files make Pillow fail in all sorts of ways; drawing it then shows that
        return []
    return ends


def frame_now(icon):
    """Which picture of an icon that moves is due now. None for the others."""
    path = library.icon_path(icon) if icon else None
    if not path or path.suffix.lower() != ".gif":
        return None
    try:
        ends = _times(path, path.stat().st_mtime_ns)
    except OSError:  # it was removed just now
        return None
    return bisect_right(ends, time.monotonic() * 1000 % ends[-1]) if len(ends) > 1 else None


@lru_cache(maxsize=16)
def _moving(path, _mtime, size):
    """All pictures of an icon that moves, treated alike: (pictures, are they plain shapes)."""
    pictures = []
    with Image.open(path) as source:
        for n in range(min(source.n_frames, library.MAX_FRAMES)):
            source.seek(n)
            picture = source.convert("RGBA")
            picture.thumbnail((256, 256))
            pictures.append(picture)
    boxes = [box for box in map(_shape, pictures) if box]
    if all(p.getchannel("A").getextrema()[0] > 200 for p in pictures):
        return [p.convert("RGB") for p in pictures], False
    box = boxes and (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    if box and _small(box, pictures[0]):
        pictures = [p.crop(box) for p in pictures]  # the same part of each, so that what moves still does
    return [ImageOps.contain(p, (size, size), Image.Resampling.LANCZOS) for p in pictures], all(_colourless(p) for p in pictures)


def _shape(picture):
    """The part that isn't see-through."""
    return picture.getchannel("A").point(lambda v: 255 * (v > 24)).getbbox()


def _small(box, picture):
    """Is it mostly empty border? Icon packs come in all sorts."""
    return max((box[2] - box[0]) / picture.width, (box[3] - box[1]) / picture.height) < 0.7


def _colourless(picture):
    small, alpha = picture.convert("RGB").resize((32, 32)), picture.getchannel("A").resize((32, 32))
    return all(max(p) - min(p) < 24 for p, a in zip(small.get_flattened_data(), alpha.get_flattened_data()) if a > 200)


@lru_cache(maxsize=200)
def _icon(path, _mtime, size):
    """(picture, is it a plain shape). A shape is a see-through picture without colours; it takes the key's colour."""
    with Image.open(path) as source:
        picture = source.convert("RGBA")
    alpha = picture.getchannel("A")
    if alpha.getextrema()[0] > 200:
        return picture.convert("RGB"), False
    plain = _colourless(picture)
    shape = _shape(picture)
    if shape and path.stem not in library.SHIPPED_ICONS and _small(shape, picture):
        picture = picture.crop(shape)
    return ImageOps.contain(picture, (size, size), Image.Resampling.LANCZOS), plain  # small ones are made bigger


def _brighten(color):
    """Dark colours are hard to see on a black key."""
    r, g, b = ImageColor.getrgb(color)
    light = 0.299 * r + 0.587 * g + 0.114 * b
    if light >= 90:
        return r, g, b
    mix = (90 - light) / (255 - light)
    return tuple(round(v + (255 - v) * mix) for v in (r, g, b))


def _small_pictures(inside):
    """The first six keys in a folder, on a plate."""
    size, gap, edge = 42, 8, 10
    plate = Image.new("RGBA", (3 * size + 2 * gap + 2 * edge, 2 * size + gap + 2 * edge))
    d = ImageDraw.Draw(plate)
    d.rounded_rectangle((0, 0, plate.width - 1, plate.height - 1), 16, fill="#2B2E34")
    for n, (icon, color) in enumerate(inside[:6]):
        x, y, path = edge + n % 3 * (size + gap), edge + n // 3 * (size + gap), library.icon_path(icon) if icon else None
        if not path:  # a key with just a label
            d.rounded_rectangle((x + 3, y + 3, x + size - 4, y + size - 4), 8, fill=_brighten(color))
            continue
        picture, plain = _icon(path, path.stat().st_mtime_ns, size)
        if picture.mode == "RGB":
            picture = ImageOps.fit(picture, (size, size))
            plate.paste(picture, (x, y))
        else:
            fill = Image.new("RGB", picture.size, _brighten(color)) if plain else picture.convert("RGB")
            plate.paste(fill, (x + (size - picture.width) // 2, y + (size - picture.height) // 2), picture.getchannel("A"))
    return plate


def draw(look, side=False):
    """`look`: icon, color, label, text, note, on, marks, repeats, progress (0-1), image, folder (it opens one), inside
    (what is in that), bad (a problem). All optional."""
    width, height = SIDE if side else KEY
    middle, color = width / 2, _brighten(look.get("color") or "#3498DB")
    on, (label, text, note) = look.get("on"), (str(look.get(name) or "")[:MAX_TEXT] for name in ("label", "text", "note"))
    base = tuple(round(v * 0.38) for v in color) if on else ImageColor.getrgb(BACKGROUND)
    image = Image.new("RGB", (width, height), base)
    d = ImageDraw.Draw(image)

    picture, plain = look.get("image") or (_small_pictures(look["inside"]) if look.get("inside") else None), False
    if not picture and look.get("icon") and (path := library.icon_path(look["icon"])):
        if look.get("frame") is None:
            picture, plain = _icon(path, path.stat().st_mtime_ns, 104)
        else:
            pictures, plain = _moving(path, path.stat().st_mtime_ns, 104)
            picture = pictures[look["frame"] % len(pictures)]
    at, ink = look.get("labelAt") or "bottom", look.get("labelColor") or WHITE
    most = {"small": 24, "large": 46}.get(look.get("labelSize"))
    if picture and not text and picture.mode == "RGB":  # a photo: fill the key with it
        scale = max(width / picture.width, height / picture.height)
        full = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.Resampling.LANCZOS)
        image.paste(full, ((width - full.width) // 2, (height - full.height) // 2))
        if label:
            tall = 66 if most == 46 else 52
            top = {"top": 7, "middle": (height - tall) // 2}.get(at, height - tall)
            shade = Image.new("L", (width, height), 0)
            ImageDraw.Draw(shade).rectangle((0, top, width, top + tall), fill=170)
            image.paste("black", (0, 0), shade)
            _write(d, label, (8, top, width - 8, top + tall - 6), range(most or 32, 18, -2), 1, ink)
    elif text:
        _write(d, text, (9, 14, width - 9, height - (54 if label or note else 12)), range(72, 22, -4), 3)
        if label or note:
            _write(d, note or label, (7, height - 54, width - 7, height - 12), range(28, 18, -2), 1, WHITE if on else DIM)
    elif picture:
        top = {"top": height - 116, "middle": (height - 104) // 2}.get(at, 18) if label else (height - 104) // 2
        x, y = round(middle - picture.width / 2), round(top + (104 - picture.height) / 2)
        image.paste(Image.new("RGB", picture.size, WHITE if on else color) if plain else picture.convert("RGB"), (x, y), picture.getchannel("A"))
        if label:
            box = {"top": (6, 12, width - 6, 74), "middle": (6, 60, width - 6, height - 60)}.get(at, (6, 124, width - 6, height - 6))
            _write(d, label, box, range(most or 34, 17, -2), 2, ink, BACKGROUND if at == "middle" else None)
    elif label:
        box = {"top": (9, 14, width - 9, 80), "bottom": (9, height - 80, width - 9, height - 12)}.get(look.get("labelAt"), (9, 14, width - 9, height - 12))
        _write(d, label, box, range({24: 30, 46: 64}.get(most, 48), 22, -2), 3, ink)

    if label or text or picture:
        d.rectangle((0, 0, width, 7), fill=color)
    if on:
        d.rectangle((0, 0, width - 1, height - 1), outline=color, width=7)
    x = width - 14
    for mark in look.get("marks") or ():
        if mark in ARROWS:
            points = UP_ARROW
            for _ in range(ARROWS_CLOCKWISE.index(mark)):
                points = [(-py, px) for px, py in points]
            d.polygon([(x - 11 + px, 28 + py) for px, py in points], fill=WHITE)
            x -= 28
        else:
            d.text((x, 28), mark, font=_font(24), fill=WHITE, anchor="rm")
            x -= 8 + int(d.textlength(mark, font=_font(24)))
    if look.get("folder") and look.get("icon") != "folder" and not look.get("inside"):  # a small folder in the corner
        d.polygon([(12, 20), (22, 20), (26, 25), (42, 25), (42, 43), (12, 43)], fill=WHITE if on else color)
    if look.get("repeats"):
        d.arc((12, 18, 32, 38), 40, 330, fill=WHITE if on else color, width=4)
    if look.get("progress") is not None:
        d.rectangle((0, height - 9, width, height), fill="#2A2D31")
        d.rectangle((0, height - 9, round(width * min(max(look["progress"], 0), 1)), height), fill=color)
    if look.get("bad"):
        d.ellipse((width - 52, 12, width - 12, 52), fill=BAD)
        d.text((width - 32, 32), "!", font=_font(34), fill=WHITE, anchor="mm")
    return image


ARROWS_CLOCKWISE = ("up", "right", "down", "left")


def whole_deck(pictures):
    """All keys and the side display in one picture, the way they sit on the deck."""
    gap, step = 28, KEY[0] + 28
    sheet = Image.new("RGB", (gap + 5 * step + SIDE[0] + gap, gap + 3 * step), "#1D1F22")
    for position in POSITIONS:
        n = int(position.removeprefix("s")) - 1
        place = (gap + 5 * step, gap + n * step) if position.startswith("s") else (gap + n % 5 * step, gap + n // 5 * step)
        size = SIDE if position.startswith("s") else KEY
        sheet.paste(pictures.get(position) or Image.new("RGB", size, "black"), place)
    return sheet
