# Writing a plug-in

A plug-in adds new things a key can do. It is a folder in `plugins/` with a `plugin.py`, written in Python. There is
nothing to build or register: the editor draws the settings form and checks layout files from what the plug-in says
about itself.

**A plug-in is a program with full access to your PC.** It can read your files, use the network and type into your
windows. Only use plug-ins you trust, and tell people honestly what yours does.

## The smallest one

Save this as `plugins/hello/plugin.py`:

```python
from soundboard.action import Action, Field


class Hello(Action):
    id = "greet"                                       # in layout files: "hello.greet"
    name = "Say hello"                                 # what the editor shows
    description = "Shows a greeting on the key."
    step = False                                       # not in macros: there is no key to write on
    fields = (
        Field("who", "text", "Who", "world"),
    )

    async def press(self):
        self.show(text="Hello", note=self.settings["who"])
```

Press the reload button for plug-ins in the editor, or run `soundboard restart`. "Say hello" is now in the list of
actions. The folder name and the id may only have small letters, digits, `-` and `_`; together they make the name
used in layout files (`hello.greet`). One `plugin.py` can hold several actions.

[plugins/dice/plugin.py](../plugins/dice/plugin.py) is a bigger example: many settings that depend on each
other, a small animation, and two kinds of keys that work together.

## What an Action says about itself

| Attribute | Default | Meaning |
|---|---|---|
| `id` | required | The name in layout files, after the folder name. |
| `name` | required | What people see. |
| `description` | `""` | One line: what it does. |
| `category` | `"Plug-ins"` | The group in the editor's list. |
| `icon` | `"play"` | The icon a new key starts with: a picture name from `icons/`. |
| `color` | `"#3498DB"` | The colour a new key starts with. |
| `fields` | `()` | Its settings, see below. |
| `step` | `True` | Can be used as a step in a macro. |
| `alone` | `True` | Can be a key by itself. `False` for things like "wait". |
| `side` | `False` | Can go on the side display, which shows things but can't be pressed. |

## Settings: fields

```python
Field(name, type, label, default=None, help="", options=(), min=None, max=None,
      unit="", multiline=False, required=False, only=None, fields=())
```

Everything after `default` is given by name. The values are checked before your code runs, and `self.settings[name]`
is always there, filled with the default if the layout leaves it out.

| Type | Value in `self.settings` | Default if you give none | Extra options |
|---|---|---|---|
| `"text"` | a string | `""` | `multiline` |
| `"number"` | an int or float, so use `int()` if you need one | `min`, or 0 | `min`, `max`, `unit` |
| `"bool"` | `True` or `False` | `False` | |
| `"choice"` | one of the options | the first option | `options=("a", "b")` or `options=(("a", "Label A"), ...)` |
| `"hotkey"` | a string like `"ctrl+shift+m"` | `""` | |
| `"path"` | a file, folder, program or web address, without surrounding quotes | `""` | |
| `"sounds"` | a list of files relative to `sounds/`, all of which exist | `[]` | |
| `"speaker"` | `"default"`, `"local"`, `"random"`, `"all"`, a speaker name or a list of them | `"default"` | |
| `"page"` | a page or folder name, `"next"`, `"previous"` or `"back"` | `"next"` | |
| `"folder"` | the name of a folder that exists | `""` | |
| `"steps"` | a list of checked `{"action", "settings"}` | `[]` | |
| `"list"` | a list of dicts | `[]` | `fields=(...)`, the settings of each item |

For every type: `help` is a line of explanation under the setting, `required=True` refuses an empty value, and
`only={"mode": ["loop"]}` shows and checks the field only while the field `mode` (which must come before it) has one
of those values.

If the settings don't make sense together, say so:

```python
    @classmethod
    def check(cls, settings):
        if settings["low"] > settings["high"]:
            raise UserError("low must not be more than high.")
```

## When your code runs

All of these are optional. They run in the soundboard's event loop, so never block: use `await asyncio.sleep()`, not
`time.sleep()`, and `await asyncio.to_thread(...)` for slow work such as reading a web page with a blocking library.

| Method | When |
|---|---|
| `async press(self)` | The key went down, or a macro reached this step. |
| `async release(self)` | The key came up. Not called in macros. |
| `async shown(self)` | Runs while the key is on the screen and is cancelled when it no longer is. For live keys. |
| `self.start(work)` | Call it to run a coroutine in the background. It is cancelled when the key is removed, and if it fails the key says so. |
| `close(self)` | The key was removed or changed. Let go of what you hold, then call `super().close()`. |

A new object is made for each key, so it can remember things in `self`. `__init__` takes `*args`; call
`super().__init__(*args)` first.

A live key:

```python
    async def shown(self):
        while True:
            self.show(text=time.strftime("%S"))
            await asyncio.sleep(1)
```

## Changing what the key shows

`self.show(...)` takes any of these. `None` puts that one back to normal.

| Name | What it does |
|---|---|
| `text` | Big text instead of the icon. |
| `note` | A small line under `text` (instead of the label). |
| `label`, `icon`, `color` | Replace the key's own. |
| `on` | `True` lights the key up as active. |
| `image` | A Pillow image instead of the icon: RGB fills the key, RGBA (about 104 x 104) sits where the icon was. |
| `progress` | A bar at the bottom, from 0 to 1. |

In a macro there is no key, so `show` does nothing.

## Errors

Raise `UserError` with a short sentence the person can act on. It appears on the key as `!` and as a message in the
editor.

```python
from soundboard import UserError

raise UserError("The lamp didn't answer. Is it switched on?")
```

Any other exception is shown too, and written with its traceback to `logs/server.log`. A plug-in that fails to load
is listed with the reason in the editor and by `soundboard actions`; the others keep working.

## Using the soundboard from a plug-in

| Call | What it does |
|---|---|
| `await self.play(files, speaker="default", volume=80, mode="shot")` | Plays a sound, or a random one from a list. The modes are those of the `sound` action; with `toggle`, `loop` or `music`, the next such call from the same key stops it again. |
| `await self.run(steps)` | Runs steps one after another, like a macro: `[{"action": "media", "settings": {"button": "next"}}]`. |
| `self.app.go_to(page)` | Shows a page or folder: its name, `"next"`, `"previous"` or `"back"`. |
| `self.app.stop_sounds()` | Stops all sounds. |

Don't count on anything else in `self.app`: it can change in any version.

## Extra Python packages

The soundboard only sees its own packages, not those of another Python on the PC. The portable version keeps them in
`python\packages`. To add one you need Python 3.12 (64-bit) from python.org as well, because the versions have to match:

```
py -3.12 -m pip install --target python\packages <package>
```

In the setup version it is `.venv\Scripts\python.exe -m pip install <package>`.

Tell your users to do the same, and check what a package is before you install it. Easier for everybody: use what is
there already, which is `aiohttp`, `requests`, `numpy`, `Pillow` and Python's standard library. The portable version
leaves out the parts of that for windows and installers (`tkinter`, `turtle`, `venv`, `ensurepip`), and packages that
need a `.pth` file, such as `pywin32`, don't work in it.

## Trying it

```
soundboard actions hello.greet                 is it loaded, and what are its settings?
soundboard run hello.greet who=Sam             run it once, without a key
soundboard set-key PC 5 --action hello.greet
```

(`run` really runs it, with whatever it does.) `soundboard` here means `soundboard.cmd` in the soundboard's folder.
Errors while running are in `logs/server.log`.
