# Plug-in development guide

A plug-in adds new kinds of keys. It is a folder in `plugins/` containing a `plugin.py` file written in Python. There is
nothing to build or register: the editor's settings form and the validation of layout files are generated from what
the plug-in declares about itself.

> **Warning:** A plug-in is a program with full access to your PC. It can read your files, use the network and type
> into your windows. Only use plug-ins you trust, and describe accurately what yours does.

## A minimal plug-in

Save the following as `plugins/hello/plugin.py`:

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

Click the button for reloading plug-ins in the editor, or run `soundboard restart`. "Say hello" now appears in the list
of actions.

The folder name and the `id` may contain only lowercase letters, digits, `-` and `_`. Together they form the name used
in layout files (`hello.greet`). A single `plugin.py` can define several actions.

[plugins/dice/plugin.py](../plugins/dice/plugin.py) is a larger example: many settings that depend on
each other, a short animation, and two kinds of keys that work together.

## Action attributes

| Attribute | Default | Description |
|---|---|---|
| `id` | required | The name used in layout files, after the folder name. |
| `name` | required | The name shown to users. |
| `description` | `""` | A one-line summary of what the action does. |
| `category` | `"Plug-ins"` | The group the action appears in, in the editor's list. |
| `icon` | `"play"` | The icon a new key starts with: the name of an image in `icons/`. |
| `color` | `"#3498DB"` | The colour a new key starts with. |
| `fields` | `()` | The action's settings; see [Settings](#settings). |
| `step` | `True` | Whether the action can be used as a step in a macro. |
| `alone` | `True` | Whether the action can be assigned to a key on its own. Set to `False` for actions such as "wait". |
| `side` | `False` | Whether the action can be placed on the side display, which shows information but cannot be pressed. |

## Settings

Settings are declared with `Field`:

```python
Field(name, type, label, default=None, help="", options=(), min=None, max=None,
      unit="", multiline=False, required=False, only=None, fields=())
```

All arguments after `default` must be passed by keyword. Values are validated before your code runs, and
`self.settings[name]` is always present, filled with the default if the layout omits it.

| Type | Value in `self.settings` | Default if none is given | Additional options |
|---|---|---|---|
| `"text"` | A string | `""` | `multiline` |
| `"number"` | An int or float; use `int()` if you need an integer | `min`, or 0 | `min`, `max`, `unit` |
| `"bool"` | `True` or `False` | `False` | |
| `"choice"` | One of the options | The first option | `options=("a", "b")` or `options=(("a", "Label A"), ...)` |
| `"hotkey"` | A string such as `"ctrl+shift+m"` | `""` | |
| `"path"` | A file, folder, program or web address, without surrounding quotes | `""` | |
| `"sounds"` | A list of files relative to `sounds/`, all of which exist | `[]` | |
| `"speaker"` | `"default"`, `"local"`, `"random"`, `"all"`, a speaker name, or a list of these | `"default"` | |
| `"page"` | A page or folder name, `"next"`, `"previous"` or `"back"` | `"next"` | |
| `"folder"` | The name of an existing folder | `""` | |
| `"steps"` | A list of validated `{"action", "settings"}` objects | `[]` | |
| `"list"` | A list of dicts | `[]` | `fields=(...)`: the settings of each item |

Options available for every type:

- `help`: a line of explanatory text shown under the setting.
- `required=True`: rejects an empty value.
- `only={"mode": ["loop"]}`: shows and validates the field only while the field `mode` (which must be declared
  earlier) has one of the listed values.

To validate settings that depend on each other, override `check`:

```python
    @classmethod
    def check(cls, settings):
        if settings["low"] > settings["high"]:
            raise UserError("low must not be more than high.")
```

## Lifecycle

All of the following are optional. They run in the soundboard's event loop, so they must never block: use
`await asyncio.sleep()` rather than `time.sleep()`, and `await asyncio.to_thread(...)` for slow work such as fetching a
web page with a blocking library.

| Method | Called when |
|---|---|
| `async press(self)` | The key is pressed, or a macro reaches this step. |
| `async release(self)` | The key is released. Not called in macros. |
| `async shown(self)` | Runs while the key is on screen and is cancelled when it is no longer shown. Use it for live keys. |
| `self.start(work)` | Call this to run a coroutine in the background. It is cancelled when the key is removed; if it fails, the key shows the error. |
| `close(self)` | The key was removed or changed. Release any resources you hold, then call `super().close()`. |

A new instance is created for each key, so state can be stored on `self`. `__init__` takes `*args`; call
`super().__init__(*args)` first.

Example of a live key:

```python
    async def shown(self):
        while True:
            self.show(text=time.strftime("%S"))
            await asyncio.sleep(1)
```

## Updating the key's appearance

`self.show(...)` accepts any of the following arguments. Passing `None` restores the default for that argument.

| Argument | Effect |
|---|---|
| `text` | Large text in place of the icon. |
| `note` | A small line under `text`, in place of the label. |
| `label`, `icon`, `color` | Replace the key's own values. |
| `on` | `True` highlights the key as active. |
| `image` | A Pillow image in place of the icon: an RGB image fills the key; an RGBA image (about 104 x 104) replaces the icon. |
| `progress` | A progress bar along the bottom, from 0 to 1. |

In a macro there is no key, so `show` has no effect.

## Error handling

Raise `UserError` with a short message that tells the user what to do. It appears on the key as `!` and as a message in
the editor.

```python
from soundboard import UserError

raise UserError("The lamp didn't answer. Is it switched on?")
```

Other exceptions are also shown, and are logged with their traceback to `logs/server.log`. A plug-in that fails to load
is listed with the reason in the editor and by `soundboard actions`; other plug-ins continue to work.

## Plug-in API

| Call | Description |
|---|---|
| `await self.play(files, speaker="default", volume=80, mode="shot")` | Plays a sound, or a random one from a list. The modes are those of the `sound` action; with `toggle`, `loop` or `music`, the next such call from the same key stops it. |
| `await self.run(steps)` | Runs steps in order, like a macro, for example `[{"action": "media", "settings": {"button": "next"}}]`. |
| `self.app.go_to(page)` | Shows a page or folder: its name, `"next"`, `"previous"` or `"back"`. |
| `self.app.stop_sounds()` | Stops all sounds. |

These are the only supported calls. Other attributes of `self.app` are internal and may change in any version.

## Additional Python packages

The soundboard uses only its own packages, not those of other Python installations on the PC.

- **Portable edition:** packages are kept in `python\packages`. Installing one also requires Python 3.12 (64-bit) from
  python.org, because the versions must match:

  ```
  py -3.12 -m pip install --target python\packages <package>
  ```

- **Setup edition:** `.venv\Scripts\python.exe -m pip install <package>`.

Users of your plug-in will need to do the same, so check what a package is before installing it. Where possible, use
what is already available: `aiohttp`, `requests`, `numpy`, `Pillow` and the Python standard library. The portable
edition omits the parts of the standard library used for GUIs and installers (`tkinter`, `turtle`, `venv`,
`ensurepip`), and packages that require a `.pth` file, such as `pywin32`, do not work in it.

## Testing a plug-in

```
soundboard actions hello.greet                 is it loaded, and what are its settings?
soundboard run hello.greet who=Sam             run it once, without a key
soundboard set-key PC 5 --action hello.greet
```

Note that `run` executes the action for real, including any side effects. Here, `soundboard` means `soundboard.cmd` in
the soundboard's folder. Errors raised while running are logged to `logs/server.log`.
