"""Rewrites the list of actions in docs/LAYOUTS.md from the actions themselves. Run: python tools/make_docs.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from soundboard import plugins  # noqa: E402

DOC = ROOT / "docs" / "LAYOUTS.md"
START = "<!-- actions:start (made by tools/make_docs.py, don't edit by hand) -->"
END = "<!-- actions:end -->"
CATEGORIES = ("Sound", "Deck", "Macros", "Keyboard and PC", "Information")  # others follow, in alphabetical order
TYPES = {"text": "text", "number": "number", "bool": "true / false", "choice": "choice", "hotkey": "hotkey",
         "path": "path", "sounds": "sounds", "speaker": "speaker", "page": "page", "folder": "folder", "layout": "layout", "steps": "steps", "list": "list"}


def cell(value):
    return str(value).replace("\n", " ").replace("|", "\\|").replace("<", "&lt;")


def code(value):
    if isinstance(value, bool):
        value = "true" if value else "false"
    elif isinstance(value, str):
        value = f'"{value}"'
    return f"`{cell(value)}`"


def notes(field):
    """The help text, then whatever else somebody writing the file needs to know."""
    said = [field["help"].rstrip(".")] if field.get("help") else []
    if field.get("options"):
        said.append("One of " + ", ".join(code(o["value"]) for o in field["options"]))
    low, high, unit = field.get("min"), field.get("max"), field.get("unit", "")
    if low is not None and high is not None:
        said.append(f"From {low} to {high} {unit}".rstrip())
    elif low is not None:
        said.append(f"At least {low} {unit}".rstrip())
    elif high is not None:
        said.append(f"At most {high} {unit}".rstrip())
    elif unit:
        said.append(f"In {unit}")
    if field.get("required"):
        said.append("Required")
    if field.get("only"):
        said.append("Only when " + " and ".join(f"`{name}` is {' or '.join(code(v) for v in values)}"
                                                 for name, values in field["only"].items()))
    return cell_join(said)


def cell_join(said):
    return "".join(f"{s.replace(chr(10), ' ')}{'' if s.endswith(('.', '?', '!')) else '.'} " for s in said).strip()


def table(fields):
    lines = ["| Setting | Kind | Default | Notes |", "|---|---|---|---|"]
    for f in fields:
        default = "" if f.get("required") and f["default"] in ("", []) else code(f["default"])
        lines.append(f"| `{f['name']}` | {TYPES[f['type']]} | {default} | {notes(f)} |")
    return lines


def described(field):
    """field.describe(), plus a lowest value of 0, which it leaves out."""
    d = field.describe()
    if field.min is not None:
        d["min"] = field.min
    if field.fields:
        d["fields"] = [described(f) for f in field.fields]
    return d


def action_lines(kind):
    d = kind.describe()
    if not d["alone"]:
        where = "Only works as a step in a list of steps, not as a key of its own."
    else:
        places = [w for w, yes in (("can be a step in a list of steps", d["step"]), ("can go on the side display", d["side"])) if yes]
        where = f"It {' and '.join(places)}." if places else ""
    icon = f"the icon `{d['icon']}`" if d["icon"] else "no icon"
    lines = [f"#### `{d['id']}`: {d['name']}", "", d["description"],
             f"New keys get {icon} and the colour `{d['color']}`. {where}".rstrip(), ""]
    if not d["fields"]:
        return lines + ["No settings.", ""]
    fields = [described(f) for f in kind.fields]
    lines += table(fields) + [""]
    for f in fields:
        if f.get("fields"):
            lines += [f"Each object in `{f['name']}` has:", ""] + table(f["fields"]) + [""]
    return lines


def generated():
    known, _problems = plugins.load()
    built_in = [kind for ident, kind in known.items() if "." not in ident]  # plug-ins have "folder.id"
    order = {name: n for n, name in enumerate(CATEGORIES)}
    lines = [START, ""]
    for category in sorted({k.category for k in built_in}, key=lambda c: (order.get(c, len(order)), c)):
        lines += [f"### {category}", ""]
        for kind in sorted((k for k in built_in if k.category == category), key=lambda k: k.id):
            lines += action_lines(kind)
    return "\n".join(lines + [END])


def render(text):
    """The document with a freshly made list between the two markers."""
    before, start, rest = text.partition(START)
    _old, end, after = rest.partition(END)
    if not start or not end:
        raise SystemExit(f"{DOC.name} has lost its two marker comments.")
    return before + generated() + after


def main():
    DOC.write_text(render(DOC.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    print(f"Updated docs/{DOC.name}.")


if __name__ == "__main__":
    main()
