"""Draws the key icons (icons/*.png) and the one of the program (soundboard/app.ico). Run: python tools/make_icons.py"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SIZE = 96
SCALE = 8  # drawn this much bigger, then shrunk, so the edges come out smooth
ON, OFF = 255, 0


class Pen:
    """Draws a white shape in 96 x 96 coordinates. fill=OFF cuts a hole."""

    def __init__(self):
        self.mask = Image.new("L", (SIZE * SCALE, SIZE * SCALE), OFF)
        self.draw = ImageDraw.Draw(self.mask)

    def poly(self, points, fill=ON):
        self.draw.polygon([(x * SCALE, y * SCALE) for x, y in points], fill=fill)

    def circle(self, x, y, r, fill=ON):
        self.oval(x - r, y - r, x + r, y + r, fill)

    def oval(self, x0, y0, x1, y1, fill=ON):
        self.draw.ellipse([v * SCALE for v in (x0, y0, x1, y1)], fill=fill)

    def box(self, x0, y0, x1, y1, r=0, fill=ON):
        self.draw.rounded_rectangle([v * SCALE for v in (x0, y0, x1, y1)], r * SCALE, fill=fill)

    def line(self, points, width, fill=ON):
        """A thick line with round ends and corners."""
        self.draw.line([(x * SCALE, y * SCALE) for x, y in points], fill=fill, width=round(width * SCALE), joint="curve")
        for x, y in (points[0], points[-1]):
            self.circle(x, y, width / 2, fill)

    def arc(self, x, y, r, start, end, width, fill=ON):
        """Part of a circle. Angles in degrees, clockwise from 3 o'clock."""
        stroke(self, arc_points(x, y, r, start, end), width, fill)


def arc_points(x, y, r, start, end, steps=48):
    angles = (math.radians(start + (end - start) * i / steps) for i in range(steps + 1))
    return [(x + r * math.cos(a), y + r * math.sin(a)) for a in angles]


def bezier(p0, p1, p2, p3, steps=40):
    points = []
    for i in range(steps + 1):
        t = i / steps
        u = 1 - t
        points.append(tuple(u**3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t**3 * d
                            for a, b, c, d in zip(p0, p1, p2, p3)))
    return points


def path(start, *curves):
    """The outline of a shape made of joined curves, each given as (control, control, end)."""
    points = [start]
    for c1, c2, end in curves:
        points += bezier(points[-1], c1, c2, end)[1:]
    return points


def spikes(cx, cy, radii, turn=-90):
    return [(cx + r * math.cos(math.radians(turn + 360 * i / len(radii))),
             cy + r * math.sin(math.radians(turn + 360 * i / len(radii)))) for i, r in enumerate(radii)]


def cloud(p, dy=0):
    p.circle(31, 37 + dy, 17)
    p.circle(52, 28 + dy, 22)
    p.circle(70, 40 + dy, 15)
    p.box(14, 36 + dy, 85, 55 + dy, 9.5)


def speaker(p):
    p.box(8, 33, 30, 63, 3)
    p.poly([(22, 33), (48, 10), (48, 86), (22, 63)])
    p.arc(48, 48, 18, -45, 45, 8)
    p.arc(48, 48, 33, -48, 48, 8)


def scene(p):  # a clapper board
    p.box(10, 40, 86, 86, 6)
    p.poly([(9, 25), (80, 6), (85, 22), (14, 41)])
    for x in (25, 45, 65):
        y = 25 - (x - 9) * 19 / 71
        p.poly([(x, y - 1), (x + 9, y - 4), (x + 6, y + 20), (x - 3, y + 23)], OFF)


def music(p):
    p.oval(9, 62, 39, 86)
    p.oval(54, 52, 84, 76)
    p.box(31, 20, 39, 75)
    p.box(76, 10, 84, 65)
    p.poly([(31, 19), (84, 7), (84, 27), (31, 39)])


def bolt(p):
    p.poly([(54, 4), (18, 54), (42, 54), (34, 92), (78, 37), (52, 37), (68, 4)])


def rain(p):
    cloud(p, -1)
    for x in (30, 52, 74):
        p.line([(x, 64), (x - 9, 85)], 9)


def wind(p):
    p.line([(9, 34), *arc_points(56, 23, 11, 90, -150)], 9)
    p.line([(9, 50), *arc_points(73, 38, 12, 90, -150)], 9)
    p.line([(9, 66), *arc_points(57, 77, 11, -90, 150)], 9)


def fire(p):
    p.poly(path((50, 4), ((56, 24), (82, 34), (80, 60)), ((79, 80), (65, 92), (48, 92)),
                ((30, 92), (15, 79), (16, 60)), ((17, 46), (24, 38), (30, 30)),
                ((31, 40), (34, 46), (40, 49)), ((36, 32), (42, 16), (50, 4))))
    p.poly(path((50, 52), ((54, 64), (66, 68), (63, 78)), ((60, 90), (37, 90), (34, 78)),
                ((33, 68), (46, 64), (50, 52))), OFF)


def siren(p):  # a warning beacon
    p.oval(26, 30, 70, 74)
    p.box(26, 52, 70, 76)
    p.box(15, 74, 81, 88, 4)
    p.line([(36, 52), (38, 46), (43, 42)], 6, OFF)
    for x0, y0, x1, y1 in ((48, 7, 48, 17), (19, 21, 26, 28), (77, 21, 70, 28), (6, 49, 14, 49), (90, 49, 82, 49)):
        p.line([(x0, y0), (x1, y1)], 8)


def bell(p):
    p.circle(48, 12, 8)
    p.poly(path((48, 12), ((68, 12), (73, 30), (73, 44)), ((73, 60), (78, 66), (86, 72)),
                ((62, 72), (34, 72), (10, 72)), ((18, 66), (23, 60), (23, 44)), ((23, 30), (28, 12), (48, 12))))
    p.box(10, 66, 86, 75, 4)
    p.oval(37, 72, 59, 91)
    p.box(30, 75, 66, 79, fill=OFF)


def horn(p):  # an air horn: trumpet on top of a can
    p.poly(path((36, 23), ((54, 23), (68, 16), (80, 5)), ((86, 5), (90, 5), (90, 10)),
                ((90, 28), (90, 40), (90, 55)), ((90, 60), (86, 60), (80, 60)),
                ((68, 48), (54, 41), (36, 41))))
    p.box(18, 23, 40, 41, 3)
    p.box(25, 38, 35, 50)
    p.box(14, 48, 46, 92, 7)
    p.box(14, 58, 46, 63, fill=OFF)
    p.box(8, 27, 20, 37, 3)


def door(p):
    p.box(18, 5, 78, 91, 5)
    p.box(26, 13, 70, 91, fill=OFF)
    p.box(32, 19, 64, 91, 2)
    p.circle(55, 54, 5, OFF)
    p.box(8, 85, 88, 93, 4)


def steps(p):  # two shoe prints
    for x, y, lean in ((29, 36, -1), (67, 14, 1)):
        p.poly(path((x, y - 10), ((x + 18, y - 10), (x + 17, y + 12), (x + 9 - 2 * lean, y + 25)),
                    ((x + 4, y + 28), (x - 4, y + 28), (x - 9 - 2 * lean, y + 25)),
                    ((x - 17, y + 12), (x - 18, y - 10), (x, y - 10))))
        p.oval(x - 10 - 2 * lean, y + 31, x + 10 - 2 * lean, y + 50)
        p.box(x - 14, y + 29, x + 14, y + 36, fill=OFF)


def heart(p):
    p.poly(path((48, 28), ((54, 14), (64, 10), (72, 10)), ((86, 10), (92, 23), (92, 34)),
                ((92, 58), (66, 72), (48, 88)), ((30, 72), (4, 58), (4, 34)),
                ((4, 23), (10, 10), (24, 10)), ((32, 10), (42, 14), (48, 28))))


def burst(p):
    p.poly(spikes(48, 48, (46, 22, 37, 21, 46, 23, 39, 20, 45, 22, 36, 21, 44, 23, 40, 21), -82))


def people(p):
    for x in (21, 75):
        p.circle(x, 31, 11)
        p.box(x - 17, 46, x + 17, 76, 14)
    p.circle(48, 32, 19, OFF)
    p.box(22, 46, 74, 92, 24, OFF)
    p.circle(48, 32, 14)
    p.box(27, 51, 69, 86, 17)


def voice(p):  # a speech bubble with a sound wave in it
    p.box(5, 10, 91, 70, 20)
    p.poly([(22, 62), (18, 92), (50, 66)])
    for x, half in ((24, 7), (36, 16), (48, 22), (60, 13), (72, 7)):
        p.line([(x, 40 - half), (x, 40 + half)], 7, OFF)


def chip(p):
    for at in (32, 48, 64):
        p.line([(at, 7), (at, 89)], 8)
        p.line([(7, at), (89, at)], 8)
    p.box(19, 19, 77, 77, 7)
    p.box(33, 33, 63, 63, 3, OFF)
    p.box(40, 40, 56, 56, 2)


def leaf(p):
    p.poly(path((86, 8), ((90, 52), (74, 80), (44, 80)), ((24, 80), (14, 66), (16, 52)),
                ((20, 22), (58, 26), (86, 8))))
    p.line([(12, 88), (30, 68)], 8)
    p.line(bezier((28, 70), (40, 52), (52, 44), (66, 34)), 6, OFF)


def clock(p):
    p.circle(48, 48, 43)
    p.circle(48, 48, 33, OFF)
    p.line([(48, 26), (48, 48), (64, 57)], 9)


def star(p):
    p.poly(spikes(48, 51, (48, 21) * 5))


def play(p):
    points = [(24, 15), (80, 48), (24, 81)]
    p.poly(points)
    p.line([*points, points[0], points[1]], 10)


def solid(p, points, soft=8):
    """A filled shape with its corners rounded off (it grows by soft / 2)."""
    p.poly(points)
    p.line([*points, points[0], points[1]], soft)


def turned(points, angle, cx=48, cy=48):
    """The points swung round (cx, cy), clockwise."""
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return [(cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c) for x, y in points]


def stroke(p, points, width, fill=ON):
    """Like Pen.line, one piece at a time, which leaves no hairline cracks in a tight curve."""
    for a, b in zip(points, points[1:]):
        p.line([a, b], width, fill)


def frame(p, x0, y0, x1, y1, r=10, width=8):
    p.box(x0, y0, x1, y1, r)
    p.box(x0 + width, y0 + width, x1 - width, y1 - width, max(r - width, 2), OFF)


def arrow_right(p):
    p.line([(16, 48), (68, 48)], 14)
    p.line([(50, 18), (80, 48), (50, 78)], 14)


def arrow_left(p):
    p.line([(80, 48), (28, 48)], 14)
    p.line([(46, 18), (16, 48), (46, 78)], 14)


def home(p):
    p.line([(12, 46), (48, 13), (84, 46)], 11)
    p.poly([(20, 46), (48, 22), (76, 46)])
    p.box(20, 44, 76, 87, 6)
    p.box(38, 60, 58, 90, 4, OFF)


def stop(p):
    p.box(16, 16, 80, 80, 12)


def volume_body(p):
    p.box(6, 33, 26, 63, 4)
    solid(p, [(22, 36), (42, 17), (42, 79), (22, 60)], 6)


def volume_up(p):
    volume_body(p)
    p.line([(58, 48), (88, 48)], 9)
    p.line([(73, 33), (73, 63)], 9)


def volume_down(p):
    volume_body(p)
    p.line([(58, 48), (88, 48)], 9)


def mute(p):
    volume_body(p)
    p.line([(61, 36), (85, 60)], 9)
    p.line([(85, 36), (61, 60)], 9)


def keyboard(p):
    p.box(4, 20, 92, 76, 10)
    for x in (13, 28, 43, 58, 73):
        p.box(x, 29, x + 10, 39, 2, OFF)
    for x in (20, 35, 50, 65):
        p.box(x, 45, x + 10, 55, 2, OFF)
    p.box(26, 61, 70, 68, 3, OFF)


def text(p):  # a capital T with a text cursor beside it
    p.line([(10, 18), (54, 18)], 10)
    p.line([(32, 18), (32, 78)], 10)
    p.line([(23, 78), (41, 78)], 10)
    for y, inward in ((13, 5), (83, -5)):
        p.line([(68, y), (73, y), (76, y + inward), (79, y), (84, y)], 8)
    p.line([(76, 18), (76, 78)], 8)


def globe(p):
    p.circle(48, 48, 43)
    p.circle(48, 48, 35, OFF)
    p.oval(27, 5, 69, 91)
    p.oval(35, 12, 61, 84, OFF)
    for y in (34, 62):
        p.line([(10, y), (86, y)], 7)


def folder(p):
    p.box(7, 14, 46, 40, 7)
    p.box(7, 24, 89, 82, 8)
    p.line([(10, 39), (86, 39)], 5, OFF)


def window(p):  # an app window: a title bar with three dots
    frame(p, 6, 12, 90, 84)
    p.box(10, 16, 86, 34)
    for x in (20, 32, 44):
        p.circle(x, 24, 4, OFF)


def terminal(p):
    frame(p, 6, 12, 90, 84)
    p.line([(24, 33), (40, 48), (24, 63)], 9)
    p.line([(50, 64), (70, 64)], 9)


def mic(p):
    p.box(33, 5, 63, 59, 15)
    stroke(p, arc_points(48, 44, 28, 0, 180), 8)
    p.line([(48, 72), (48, 87)], 8)
    p.line([(31, 88), (65, 88)], 8)


def bulb(p):
    p.circle(48, 36, 31)
    p.poly([(23, 54), (73, 54), (62, 69), (34, 69)])
    p.box(34, 60, 62, 70)
    p.line([(36, 79), (60, 79)], 8)
    p.line([(41, 90), (55, 90)], 8)
    stroke(p, arc_points(48, 36, 19, 185, 260), 6, OFF)


def moon(p):
    p.circle(47, 49, 42)
    p.circle(68, 31, 35, OFF)


def gear(p):
    points = []
    for tooth in range(8):
        turn = tooth * 45
        points += turned([(41, 7), (55, 7), (59, 19)], turn)
        points += arc_points(48, 48, 31, turn - 70, turn - 61, 4)
        points += turned([(37, 19)], turn + 45)
    solid(p, points, 4)
    p.circle(48, 48, 15, OFF)


def camera(p):
    solid(p, [(31, 27), (37, 15), (59, 15), (65, 27)], 6)
    p.box(5, 23, 91, 83, 11)
    p.circle(48, 53, 21, OFF)
    p.circle(48, 53, 13)
    p.circle(76, 36, 5, OFF)


def shuffle(p):
    for flip in (1, -1):
        def at(points, flip=flip):
            return [(x, 48 + (y - 48) * flip) for x, y in points]

        curve = [(9, 26), *bezier((24, 26), (46, 26), (48, 70), (68, 70)), (73, 70)]
        if flip == 1:  # leave a gap round the strand that passes over
            stroke(p, at(curve), 9)
        else:
            stroke(p, at(curve), 19, OFF)
            stroke(p, at(curve), 9)
        solid(p, at([(73, 58), (87, 70), (73, 82)]), 7)


def switch(p):  # a toggle, switched on
    p.box(4, 22, 92, 74, 26)
    p.circle(66, 48, 19, OFF)


def sun(p):
    p.circle(48, 48, 20)
    for turn in range(0, 360, 45):
        p.line(turned([(48, 10), (48, 18)], turn), 9)


def dice(p):
    p.box(9, 9, 87, 87, 17)
    for x, y in ((29, 29), (67, 29), (48, 48), (29, 67), (67, 67)):
        p.circle(x, y, 8, OFF)


def list_(p):
    for y in (21, 48, 75):
        p.circle(14, y, 8)
        p.line([(35, y), (85, y)], 11)


def gauge(p):
    stroke(p, arc_points(48, 58, 39, 160, 380), 10)
    for turn in (-60, 0):
        p.line(turned([(48, 29), (48, 33)], turn, 48, 58), 6)
    p.line([(48, 58), (68, 40)], 9)
    p.circle(48, 58, 10)


def message(p):  # a speech bubble with three dots
    p.box(5, 10, 91, 70, 20)
    p.poly([(22, 62), (18, 92), (50, 66)])
    for x in (27, 48, 69):
        p.circle(x, 40, 7, OFF)


def phone(p):  # a handset
    solid(p, path((22, 10), ((26, 9), (30, 9), (32, 13)), ((35, 20), (38, 26), (40, 32)),
                  ((40, 36), (36, 39), (32, 42)), ((38, 54), (45, 61), (55, 66)),
                  ((58, 62), (61, 57), (65, 57)), ((71, 59), (77, 62), (83, 65)),
                  ((87, 68), (85, 72), (84, 76)), ((81, 84), (74, 87), (68, 86)),
                  ((38, 82), (14, 56), (11, 28)), ((10, 20), (15, 12), (22, 10))), 5)


def film(p):  # a strip of film
    p.box(12, 7, 84, 89, 9)
    for y in (15, 33, 54, 72):
        for x in (19, 68):
            p.box(x, y, x + 9, y + 9, 2, OFF)
    for y in (15, 52):
        p.box(35, y, 61, y + 29, 3, OFF)


def game(p):  # a controller
    p.poly(path((28, 22), ((36, 22), (38, 27), (48, 27)), ((58, 27), (60, 22), (68, 22)),
                ((86, 22), (94, 58), (92, 70)), ((90, 82), (78, 82), (70, 70)),
                ((66, 63), (62, 61), (56, 61)), ((50, 61), (46, 61), (40, 61)),
                ((34, 61), (30, 63), (26, 70)), ((18, 82), (6, 82), (4, 70)),
                ((2, 58), (10, 22), (28, 22))))
    p.line([(20, 43), (38, 43)], 7, OFF)
    p.line([(29, 34), (29, 52)], 7, OFF)
    p.circle(63, 48, 5.5, OFF)
    p.circle(74, 37, 5.5, OFF)


def coffee(p):
    stroke(p, arc_points(68, 56, 15, -90, 90), 9)
    p.poly(path((13, 39), ((32, 39), (52, 39), (71, 39)), ((71, 46), (71, 54), (71, 64)),
                ((71, 78), (61, 89), (48, 89)), ((44, 89), (40, 89), (36, 89)),
                ((23, 89), (13, 78), (13, 64)), ((13, 54), (13, 46), (13, 39))))
    for x in (28, 43, 58):
        stroke(p, bezier((x, 27), (x - 9, 20), (x + 9, 14), (x, 7)), 7)


def link(p):  # two halves of a chain link and the bar that joins them
    half = [(40, 31), *arc_points(25, 48, 17, 270, 90), (40, 65)]
    for turn in (0, 180):
        stroke(p, turned(turned(half, turn), -45), 10)
    stroke(p, turned([(32, 48), (64, 48)], -45), 10)


ICONS = (speaker, scene, music, bolt, rain, wind, fire, siren, bell, horn, door, steps, heart, burst,
         people, voice, chip, leaf, clock, star, play,
         arrow_right, arrow_left, home, stop, volume_up, volume_down, mute, keyboard, text, globe, folder,
         window, terminal, mic, bulb, moon, gear, camera, shuffle, switch, sun, dice, list_, gauge, message,
         phone, film, game, coffee, link)


def icon_name(shape):
    """arrow_right is saved as arrow-right.png; a trailing _ only avoids a Python name."""
    return shape.__name__.rstrip("_").replace("_", "-")


def icon(shape, size=SIZE, colour=(255, 255, 255)):
    pen = Pen()
    shape(pen)
    # only the alpha is resampled, so the edges don't pick up a dark fringe
    img = Image.new("RGBA", (size, size), (*colour, 0))
    img.putalpha(pen.mask.resize((size, size), Image.Resampling.LANCZOS))
    return img


def app_icon(size):
    """A blue key with a speaker on it."""
    key, sign = Pen(), Pen()
    key.box(3, 3, 93, 93, 20)
    speaker(sign)
    white = Image.new("L", key.mask.size, OFF)
    white.paste(sign.mask.resize([v * 84 // 100 for v in sign.mask.size]), [v * 8 // 100 for v in sign.mask.size])
    img = Image.new("RGBA", key.mask.size, (37, 99, 200, 0))
    img.paste((255, 255, 255, 0), mask=white)
    img.putalpha(key.mask)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def main():
    (ROOT / "icons").mkdir(exist_ok=True)
    sizes = [app_icon(n) for n in (256, 64, 48, 40, 32, 24, 20, 16)]
    sizes[0].save(ROOT / "soundboard" / "app.ico", sizes=[i.size for i in sizes], append_images=sizes[1:])
    for shape in ICONS:
        icon(shape).save(ROOT / "icons" / f"{icon_name(shape)}.png", optimize=True)
    print(f"Drew {len(ICONS)} icons.")


if __name__ == "__main__":
    main()
