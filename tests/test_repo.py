"""Checks on the files of the project itself: nothing private, nothing huge, docs that fit together."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

from soundboard import layout, library, plugins

ROOT = Path(__file__).resolve().parent.parent


def tool(name):
    """A script from tools/, as a module."""
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


project_files = tool("make_zip").project_files
TEXT = {".py", ".md", ".json", ".txt", ".cmd", ".ps1", ".yml", ".yaml", ".toml", ".ini", ".html", ".js", ".css", ".svg"}
TEXT_NAMES = {"LICENSE", ".gitignore", ".gitattributes"}

# written in two halves so that this file doesn't find itself
BANNED = [r"\b" + "ali" + r"ens?\b", r"\b" + "xe" + "no", r"\b" + "rp" + r"g\b", "nost" + "romo",
          "self" + r"[\s_-]?destruct"]
PRIVATE = {
    "a path into somebody's user folder": r"(?i)(\b[a-z]:[\\/]+users[\\/]+(?!(public|default|you|name)\b)\w"
                                          r"|(?<![\w.])/(home|Users)/[a-z]\w*/)",
    "a private network address": r"(?<![\d.])(10(\.\d{1,3}){3}|192\.168(\.\d{1,3}){2}"
                                 r"|172\.(1[6-9]|2\d|3[01])(\.\d{1,3}){2})(?![\d.])",
    "a hardware (MAC) address": r"(?i)(?<![0-9a-f:-])[0-9a-f]{2}([:-])([0-9a-f]{2}\1){4}[0-9a-f]{2}(?![0-9a-f:-])",
    "an e-mail address": r"(?i)\b[\w.+-]+@(?!example\.(com|org|net)\b)[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}\b",
}


def text_files():
    for path in project_files():
        if path.suffix.lower() in TEXT or path.name in TEXT_NAMES:
            yield path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8-sig", errors="replace")


def find(pattern, flags=0):
    return [f"{name}:{text.count(chr(10), 0, m.start()) + 1}: {m[0]}"
            for name, text in text_files() for m in re.finditer(pattern, text, flags)]


def test_no_banned_words():
    assert find("|".join(BANNED), re.IGNORECASE) == []


@pytest.mark.parametrize("what", PRIVATE)
def test_nothing_private(what):
    assert find(PRIVATE[what]) == [], what


def test_no_big_files():
    assert [p.relative_to(ROOT).as_posix() for p in project_files() if p.stat().st_size > 5 * 1024 * 1024] == []


def anchors(text):
    """The names GitHub gives the headings of a page."""
    text = re.sub(r"(?ms)^```.*?^```", "", text)
    return {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in re.findall(r"(?m)^#+ +(.*)$", text)}


def test_links_between_the_docs_exist():
    broken = []
    for name, text in text_files():
        if not name.endswith(".md"):
            continue
        # comments hold things that are still to come (the screenshot), code holds examples
        shown = re.sub(r"(?ms)<!--.*?-->|^```.*?^```|`[^`\n]*`", "", text)
        for link in re.findall(r"\]\(([^)\s]+)\)", shown):
            if re.match(r"[a-z]+:", link):
                continue
            path, _, anchor = link.partition("#")
            target = (ROOT / name).parent / path if path else ROOT / name
            if not target.exists():
                broken.append(f"{name}: {link}")
            elif anchor and target.suffix == ".md" and anchor not in anchors(target.read_text(encoding="utf-8-sig")):
                broken.append(f"{name}: {link} (no such heading)")
    assert broken == []


@pytest.mark.parametrize("name", ["AGENTS.md", "docs/LAYOUTS.md"])
def test_layouts_shown_in_the_docs_work(name, monkeypatch):
    for module, attribute, folder in ((library, "SOUNDS", "sounds"), (library, "ICONS", "icons"), (plugins, "PLUGINS", "plugins")):
        monkeypatch.setattr(module, attribute, ROOT / folder)
    text = (ROOT / name).read_text(encoding="utf-8")
    shown = [json.loads(block) for block in re.findall(r"(?ms)^```json\n(.*?)^```", text) if block.startswith('{\n  "pages"')]
    assert shown
    for data in shown:
        layout.check(data)
        assert layout.problems(data, plugins.load()[0], ["Kitchen"]) == []


def test_layout_docs_are_up_to_date(monkeypatch):
    make_docs = tool("make_docs")
    monkeypatch.setattr(make_docs.plugins, "PLUGINS", ROOT / "plugins")
    text = make_docs.DOC.read_text(encoding="utf-8")
    assert make_docs.render(text) == text, "run: python tools/make_docs.py"


def test_the_lists_of_our_icons_and_sounds_are_right():
    from soundboard import library
    root = Path(library.__file__).resolve().parent.parent
    assert library.SHIPPED_ICONS == {p.stem for p in (root / "icons").glob("*.png")}
    assert library.SHIPPED_SOUNDS == {f"demo/{p.name}" for p in (root / "sounds" / "demo").iterdir()}


def test_windows_scripts_have_windows_line_endings():
    """cmd.exe can lose its way in a file without them."""
    root = Path(__file__).resolve().parent.parent
    for name in ("setup.cmd", "soundboard.cmd", "setup.ps1"):
        data = (root / name).read_bytes()
        assert data.count(b"\r\n") == data.count(b"\n") > 5, name
