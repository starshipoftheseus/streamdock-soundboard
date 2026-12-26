"""Key pictures: the right size, something visible, and nothing a layout can say makes drawing fail."""
import os
import time

import pytest
from PIL import Image, ImageChops, ImageDraw

from soundboard import images, library, rtl
from soundboard.deck import POSITIONS

BLACK = (11, 12, 14)


def differs(a, b):
    return ImageChops.difference(a, b).getbbox() is not None


@pytest.mark.parametrize("side, size", [(False, (192, 192)), (True, (164, 192))])
def test_sizes(side, size):
    for look in ({}, {"label": "Rain", "icon": "rain"}):
        image = images.draw(look, side)
        assert image.size == size and image.mode == "RGB"


def test_an_empty_key_is_plain():
    assert images.draw({}).getcolors() == [(192 * 192, BLACK)]


@pytest.mark.parametrize("extra", [
    {"label": "Thunder"}, {"icon": "rain"}, {"text": "4:59"}, {"note": "Kitchen", "text": "Rain"}, {"on": True},
    {"marks": ("K",)}, {"marks": ("up", "right", "down", "left")}, {"repeats": True}, {"progress": 0.5}, {"bad": True},
    {"color": "#FF0000"}, {"folder": True}, {"inside": [("rain", "#FF0000")]},
], ids=str)
def test_everything_a_look_can_say_is_visible(extra):
    base = {"label": "a", "color": "#3498DB"}
    if "note" in extra:
        base["text"] = "Rain"
    assert differs(images.draw(base), images.draw({**base, **extra}))


@pytest.mark.parametrize("look", [
    {"label": "An extremely long label that can never fit on one small key " * 5},
    {"label": "Pneumonoultramicroscopicsilicovolcanoconiosis"}, {"label": "two\nlines"}, {"label": "   "},
    {"label": "寝室"}, {"label": "거실"}, {"label": "🔥 fire"}, {"label": "← back"}, {"text": "x" * 500},
    {"progress": -3}, {"progress": 7}, {"marks": ("PC", "?", "all", "up")}, {"icon": "no-such-icon", "label": "x"},
    {"color": "#000000", "label": "dark"}, {"text": 5, "note": 7}, {"inside": [("", "#000000"), ("no-such-icon", "#FFFFFF")] * 8},
], ids=lambda look: ascii(look)[:30])
def test_odd_looks_still_draw(look):
    assert images.draw(look).size == (192, 192)
    assert images.draw(look, side=True).size == (164, 192)


def test_dark_colours_are_made_visible():
    assert sum(images._brighten("#000000")) > 200
    assert images._brighten("#FFFFFF") == (255, 255, 255)


def test_a_plain_icon_takes_the_keys_colour_and_a_photo_keeps_its_own():
    shape = Image.new("RGBA", (96, 96))
    shape.paste((255, 255, 255, 255), (24, 24, 72, 72))  # see-through around it
    shape.save(library.ICONS / "square.png")
    green = images.draw({"icon": "square", "color": "#00FF00"})
    assert green.getpixel((96, 96)) == (0, 255, 0)
    Image.new("RGB", (300, 200), (10, 200, 30)).save(library.ICONS / "photo.png")
    full = images.draw({"icon": "photo", "color": "#FF0000"})
    assert full.getpixel((3, 100)) == (10, 200, 30) and full.getpixel((188, 188)) == (10, 200, 30)
    labelled = images.draw({"icon": "photo", "label": "Frog"})
    assert labelled.getpixel((3, 188)) != (10, 200, 30)  # shaded, so the label can be read


def test_a_changed_icon_file_is_read_again():
    Image.new("RGB", (96, 96), "red").save(library.ICONS / "own.png")
    first = images.draw({"icon": "own"})
    Image.new("RGB", (200, 200), "blue").save(library.ICONS / "own.png")
    os.utime(library.ICONS / "own.png", (1, 1))  # Windows may give two quick saves the same time
    assert differs(first, images.draw({"icon": "own"}))


def test_the_whole_deck_has_every_key_where_it_sits():
    pictures = {p: Image.new("RGB", (164, 192) if p.startswith("s") else (192, 192), (n * 10, 0, 0))
                for n, p in enumerate(POSITIONS, 1)}
    sheet = images.whole_deck(pictures)
    assert sheet.size == (28 + 5 * 220 + 164 + 28, 28 + 3 * 220)
    for position, place in (("1", (28, 28)), ("5", (908, 28)), ("6", (28, 248)), ("15", (908, 468)),
                            ("s1", (1128, 28)), ("s3", (1128, 468))):
        assert sheet.getpixel((place[0] + 50, place[1] + 50)) == pictures[position].getpixel((0, 0)), position
    assert images.whole_deck({}).size == sheet.size


def test_a_folder_shows_one_mark_or_what_is_inside():
    inside = [("", "#FF8800"), ("", "#00FF00")]  # keys without an icon are plain blocks
    plain, marked, small = (images.draw({"icon": "rain", "color": "#3498DB", **extra}) for extra in ({}, {"folder": True}, {"folder": True, "inside": inside}))
    box = ImageChops.difference(plain, marked).getbbox()
    assert box[2] <= 48 and box[3] <= 48  # only the mark in the corner
    colors = {color for _n, color in small.getcolors(192 * 192)}
    assert {(255, 136, 0), (0, 255, 0)} <= colors
    assert images.draw({"icon": "rain", "folder": True, "inside": []}).tobytes() == images.draw({"icon": "rain", "folder": True}).tobytes()


@pytest.mark.parametrize("size, shape", [(24, (1, 1, 23, 23)), (96, (36, 36, 60, 60)), (300, (3, 3, 297, 297))])
def test_icons_of_any_size_and_with_any_border_are_equally_big(size, shape):
    icon = Image.new("RGBA", (size, size))
    icon.paste((255, 255, 255, 255), shape)
    icon.save(library.ICONS / "odd.png")
    drawn = images.draw({"icon": "odd", "color": "#FF8800", "label": "x"}).crop((0, 10, 192, 124))
    left, top, right, bottom = drawn.point(lambda v: 255 * (v > 100)).getbbox()
    assert 92 <= right - left <= 104 and 92 <= bottom - top <= 104


def test_long_labels_break_between_words():
    d = ImageDraw.Draw(Image.new("RGB", (192, 192)))
    for text in ("There's Something in the Water", "The very long name of a rather strange sound", "Extraordinarilylongwordwithoutaspace here"):
        _font, lines = images._fit(d, text, 180, 62, range(34, 17, -2), 2)
        assert len(lines) <= 2 and all(d.textlength(line, font=_font) <= 186 for line in lines)
        if " " in text[:16]:
            assert text.startswith(lines[0]) and text[len(lines[0])] == " "


def test_text_from_right_to_left():
    drawn = []

    class Pen:
        def __getattr__(self, name):
            return getattr(ImageDraw.Draw(Image.new("RGB", (400, 400))), name)

        def multiline_text(self, _place, text, **_more):
            drawn.append(text)

    for text in ("שלום (abc) 3:45", "Play שלום 12 x", "سلام"):
        images._write(Pen(), text, (0, 0, 400, 60), range(30, 20, -2), 1)
    assert drawn == ["3:45 (abc) םולש", "Play 12 םולש x", "\ufee1\ufefc\ufeb3"]


def test_every_script_has_letters_and_long_text_is_quick():
    for text in ("नमस्ते", "ไทย", "日本", "한국", rtl.join("مرحبا بالعالم، لا ١٢"), "שלום", "Привет", "ሰላም", "😀"):
        font = images._font(40, text)
        box = {bytes(font.getmask(letter)) for letter in "\u0378\u0379"}  # what is drawn for a letter that doesn't exist
        assert not [letter for letter in text if letter != " " and bytes(font.getmask(letter)) in box], text
    start = time.monotonic()
    images.draw({"label": "a" * 100_000, "icon": "x"})
    images.draw({"text": "\n" * 100_000, "note": "x" * 100_000})
    assert time.monotonic() - start < 2


def test_a_wrong_colour_in_a_folder_doesnt_spoil_the_folder():
    assert images.draw({"inside": [("", "#7F8C8D")], "label": "Box"})
