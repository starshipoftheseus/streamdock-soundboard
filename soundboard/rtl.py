"""Hebrew and Arabic for labels. Pillow writes letters one by one from left to right; Windows' own text drawing isn't
used. So the letters get the shapes they have in a word (joined), and each line the order in which it is seen. This is
the short version of Unicode's rules: enough for a line on a key."""
import unicodedata

_LAM, _ALEFS = "\u0644", "\u0622\u0623\u0625\u0627"
_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")


def _shapes():
    """{letter: {"isolated"|"initial"|"medial"|"final": the letter in that shape}}, from Unicode's own tables."""
    found = {}
    for code in (*range(0xFB50, 0xFBFF), *range(0xFE70, 0xFEFD)):
        kind, *letters = unicodedata.decomposition(chr(code)).split() or [""]
        if kind in ("<isolated>", "<initial>", "<medial>", "<final>"):
            found.setdefault("".join(chr(int(letter, 16)) for letter in letters), {})[kind[1:-1]] = chr(code)
    return found


_SHAPES = _shapes()


def needed(text):
    return any(unicodedata.bidirectional(letter) in ("R", "AL") for letter in text)


def _mark(letter):
    return unicodedata.category(letter) == "Mn"


def join(text):
    """Arabic letters in the shape that fits their neighbours. Still in the order in which it is read."""
    for alef in _ALEFS:  # these two are always written as one
        text = text.replace(_LAM + alef, _SHAPES[_LAM + alef]["isolated"])
    whole = {shapes["isolated"]: shapes for letters, shapes in _SHAPES.items() if len(letters) == 2 and letters[0] == _LAM and "isolated" in shapes}
    out, letters = [], list(text)

    def shapes(place, step):
        """What the next letter in this direction can look like, past any vowel marks."""
        place += step
        while 0 <= place < len(letters) and _mark(letters[place]):
            place += step
        letter = letters[place] if 0 <= place < len(letters) else ""
        return {"initial": 1, "final": 1} if letter == "\u0640" else whole.get(letter) or _SHAPES.get(letter, {})

    for place, letter in enumerate(letters):
        mine = whole.get(letter) or _SHAPES.get(letter)
        if not mine or _mark(letter):
            out.append(letter)
            continue
        before = "final" in mine and "initial" in shapes(place, -1)
        after = "initial" in mine and "final" in shapes(place, 1)
        out.append(mine.get("medial" if before and after else "final" if before else "initial" if after else "isolated", letter))
    return "".join(out)


def seen(line):
    """One line in the order in which it is seen, from the left (the Unicode Bidirectional Algorithm without its
    invisible control characters)."""
    kinds = _kinds(line)
    base = next((k for k in kinds if k in "LR"), "L")
    strong = base
    for n, kind in enumerate(kinds):
        if kind in "LR":
            strong = kind
        elif kind == "E" and strong == "L":  # a number in English text
            kinds[n] = "L"
    _brackets(line, kinds, base)
    for n, kind in enumerate(kinds):
        if kind == " ":  # spaces and signs go with what is on both sides, or else with the whole line
            left = next(("L" if k == "L" else "R" for k in reversed(kinds[:n]) if k != " "), base)
            right = next(("L" if k == "L" else "R" for k in kinds[n:] if k != " "), base)
            kinds[n] = left if left == right else base
    levels = [{"R": 1, "L": 0 if base == "L" else 2}.get(kind, 2) for kind in kinds]
    letters = [letter.translate(_MIRROR) if level == 1 else letter for letter, level in zip(line, levels)]
    for wanted in (2, 1):
        start = 0
        while start < len(letters):
            end = start
            while end < len(letters) and levels[end] >= wanted:
                end += 1
            letters[start:end], levels[start:end] = letters[start:end][::-1], levels[start:end][::-1]
            start = end + 1
    return "".join(letters)


def _kinds(line):
    """Each letter as L (left to right), R (right to left), E or A (European or Arabic digit) or a space (all else)."""
    raw, arabic = [unicodedata.bidirectional(letter) for letter in line], False
    for n, kind in enumerate(raw):
        if kind == "NSM":
            raw[n] = raw[n - 1] if n else "ON"
        elif kind in ("L", "R", "AL"):
            arabic = kind == "AL"
        elif kind == "EN" and arabic:
            raw[n] = "AN"
    for n in range(1, len(raw) - 1):  # 3:45 and 1,5 stay together
        if raw[n - 1] == raw[n + 1] and (raw[n - 1] == "EN" and raw[n] in ("CS", "ES") or raw[n - 1] == "AN" and raw[n] == "CS"):
            raw[n] = raw[n - 1]
    for step in (1, -1):  # 50% and $5 too
        for n in range(len(raw))[::step]:
            if raw[n] == "ET" and 0 <= n - step < len(raw) and raw[n - step] == "EN":
                raw[n] = "EN"
    return [{"L": "L", "R": "R", "AL": "R", "EN": "E", "AN": "A"}.get(kind, " ") for kind in raw]


def _brackets(line, kinds, base):
    """Both brackets of a pair go the same way."""
    pairs, opened = [], []
    for n, letter in enumerate(line):
        if letter in "([{":
            opened.append((letter.translate(_MIRROR), n))
        elif letter in ")]}" and any(closing == letter for closing, _n in opened):
            while opened[-1][0] != letter:
                opened.pop()
            pairs.append((opened.pop()[1], n))
    for start, end in sorted(pairs):
        inside = {"L" if k == "L" else "R" for k in kinds[start + 1:end] if k != " "}
        if base in inside:
            kinds[start] = kinds[end] = base
        elif inside:
            before = next(("L" if k == "L" else "R" for k in reversed(kinds[:start]) if k != " "), base)
            kinds[start] = kinds[end] = before
