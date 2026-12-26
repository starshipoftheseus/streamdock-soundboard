# Guide for AI assistants

This folder runs a Mirabox Stream Dock 293S V3 (15 LCD keys and a side display) on Windows, without the maker's app:
sounds on HomePods / AirPlay speakers or this PC, hotkeys, macros, pages and plug-ins. A small local server drives the
deck. You can work with it through the command line, through MCP, or by editing its JSON files.

## Safety first

- Never press keys (`press`, `press_key`) or run actions (`run`, `run_action`) that type, send shortcuts, start
  programs, run commands, call web addresses or make noise unless the person knows and wants it. They act on the PC
  and the speakers that somebody is using right now. The same goes for `test` / `play_test` (audible dings).
- Never print, copy or send the `token` in `config.json`. No command or tool needs you to read it.
- Plug-ins are code that runs with the person's rights. Say what one does before adding it.
- Looking is always safe: `status`, `actions`, `sounds`, `icons`, `layouts`, `show`, `check`, `picture`.

## The fast path

Run from this folder. `soundboard` below is `python\python.exe -m soundboard`, or `soundboard.cmd` (`.\soundboard.cmd` in
PowerShell). Use the first one for values with `&`, `|`, `<`, `>` or `^`: a .cmd file cuts them off there. (If there is no
`python` folder but a `.venv`, this is the setup version: use `.venv\Scripts\python.exe` instead.)

```
soundboard actions --json        what keys can do, with every setting, its type and default
soundboard sounds --json         the sound files   (soundboard sounds rain  searches)
soundboard icons --json          the key pictures
soundboard show                  each page as a 5x3 grid, as on the deck   (--json: also the layout itself)
soundboard set-key Ambience 6 --action sound --set files=demo/rain.wav mode=loop --label Rain --icon rain
soundboard check                 everything that won't work, and why
soundboard picture deck.png      what the deck looks like now; open the picture and look at it
```

You can also just edit `layouts/<name>.json`: the running server picks up changes within a second. Then run `check`
and `picture`.

- `--json` prints exactly one JSON value on stdout; errors go to stderr as `{"error": "..."}`.
- Exit codes: 0 fine, 1 problems found (the change is still saved), 2 couldn't be done.
- `name=value`: the value is read as JSON if it can be, otherwise as text. Shells (PowerShell especially) eat quotes,
  so prefer `--set` to typing JSON. For long JSON, pipe it: `set-key PAGE KEY -`.
- Other commands: `set-key` (changes an existing key if you leave out `--action`), `clear-key`, `move-key` (swaps if the
  target is taken), `page-buttons` (`off` removes them), `new`, `use`, `page`, `stop-sounds`, `status`, `start`, `stop`,
  `restart`. See `soundboard --help`.

## Key numbering

```
 1   2   3   4   5      s1   side display, top
 6   7   8   9  10      s2   middle
11  12  13  14  15      s3   bottom
```

The side display shows things but can't be pressed. In commands its places are `s1` to `s3` (give any page name, or
`-`); in the file they are `"1"` to `"3"` under `"side"`.

## Layout files

`config.json` says which layout is on the deck (`"layout"`). A layout is pages of keys; a missing key is empty. Only
`action` is required in a key; `label`, `icon` (`""` for none), `color` (`"#3498DB"`) and `settings` are optional.
Page names are unique and can't be `*`, `next`, `previous` or `back`. The first page is the start page. `"apps"` makes a
page show while one of those programs is in front. Sounds are named relative to `sounds/`.

- **Every page**: keys under the top-level `"everyPage"` show on all pages; a page's own key in the same place goes
  first. In commands and tools the page is `"*"` (quote it in shells that expand it).
- **Folder**: a page with `"folder": true`, opened by `{"action": "folder", "settings": {"page": "<name>"}}`. Give that
  key an `icon` that says what is inside, or set `"show": "inside"` for small pictures of the contents. A folder gets a
  Back key by itself (don't add one); next/previous skip folders.
- **Labels** of page and folder keys: leave `label` out to show the name of where they lead.

```
soundboard set-key PC 5 --action folder --set page=Bells --icon bell --create     makes the folder too
soundboard set-key Bells 1 --action sound --set files=demo/bell.wav --label Bell
soundboard set-key "*" 13 --action stop-sounds --label "Stop all"
```

Sounds, icons or a whole set-up from a zip ([packs](docs/PACKS.md)):

```
soundboard import-pack "C:\Downloads\Bells.zip"     sounds become "Bells/...", icons "Bells/...", layouts are added
soundboard export-pack "Game night" "Game night.zip"
```

`import-pack` lists what the keys of a layout do on the PC (commands, web requests, typing), and so does `show`. Tell the
person about them before you `use` a layout that came from somebody else.

Sounds on two pages, a folder and page buttons:

```json
{
  "pages": [
    {"name": "Ambience", "keys": {
      "1": {"action": "sound", "label": "Rain", "icon": "rain",
            "settings": {"files": ["demo/rain.wav"], "mode": "loop"}},
      "2": {"action": "folder", "icon": "bell", "settings": {"page": "Bells"}}
    }},
    {"name": "Effects", "keys": {
      "1": {"action": "sound", "label": "Thunder", "icon": "bolt", "settings": {"files": ["demo/thunder.wav"]}}
    }},
    {"name": "Bells", "folder": true, "keys": {
      "1": {"action": "sound", "label": "Bell", "icon": "bell", "settings": {"files": ["demo/bell.wav"]}}
    }}
  ],
  "everyPage": {
    "14": {"action": "page", "settings": {"page": "previous"}},
    "15": {"action": "page", "settings": {"page": "next"}}
  },
  "side": {"1": {"action": "now-playing"}, "2": {"action": "page-name"}, "3": {"action": "clock"}}
}
```

Different sounds from different speakers are one `scene` key with a `speaker` in each layer ([example](docs/LAYOUTS.md#sound-with-a-direction)).

A page for one program, with a hotkey and a macro (several steps on one key):

```json
{
  "pages": [
    {"name": "Meeting", "apps": ["teams.exe"], "keys": {
      "1": {"action": "hotkey", "label": "Mute", "settings": {"keys": "ctrl+shift+m"}},
      "2": {"action": "macro", "label": "Break", "color": "#9B59B6", "settings": {"steps": [
        {"action": "hotkey", "settings": {"keys": "ctrl+shift+m"}},
        {"action": "wait", "settings": {"seconds": 1}},
        {"action": "sound", "settings": {"files": ["demo/bell.wav"]}}
      ]}}
    }}
  ]
}
```

The full list of actions and settings is `soundboard actions`; more about the format is in `docs/LAYOUTS.md`.

## MCP

`soundboard mcp` is an MCP server over stdio. It starts the background server when needed. Its tools:
`guide` (read this first), `deck_status`, `see_deck` (returns a picture), `list_actions`, `list_sounds`, `get_layout`,
`set_keys`, `edit_pages`, `use_layout`, `show_page`, `find_speakers`, `get_settings`, `change_settings`, `add_files`,
`add_pack`, `press_key`, `run_action`, `play_test`, `stop_sounds`.

How to set up a deck for somebody, step by step, with ideas: [docs/ASSISTANTS.md](docs/ASSISTANTS.md). It is worth reading
also without MCP. `soundboard mcp --setup` prints the set-up below with the real paths filled in.

Start the soundboard once first (`soundboard open`). Replace `C:\path\to\Stream Dock Soundboard` with where this folder
really is.

Claude Code:

```
claude mcp add --transport stdio streamdock-soundboard "--" "C:\path\to\Stream Dock Soundboard\python\python.exe" -m soundboard mcp
```

Claude Desktop (`claude_desktop_config.json`, then restart the app):

```json
{
  "mcpServers": {
    "streamdock-soundboard": {
      "command": "C:\\path\\to\\Stream Dock Soundboard\\python\\python.exe",
      "args": ["-m", "soundboard", "mcp"]
    }
  }
}
```

With the setup version, the program is `.venv\Scripts\python.exe`, the arguments are `-P -m soundboard mcp`,
and the environment variable `PYTHONPATH` has to be the folder: the assistant starts it from somewhere else.

## Writing a plug-in

A new kind of key is a folder `plugins/<name>/` with a `plugin.py`. Folder name and id: small letters, digits, `-`, `_`.

```python
# plugins/coin/plugin.py
import random

from soundboard.action import Action, Field


class Flip(Action):
    id = "flip"                      # in layouts: "coin.flip"
    name = "Flip a coin"
    description = "Shows one of two words."
    step = False                     # a macro has no key to show the result on
    fields = (
        Field("heads", "text", "One side", "Yes", required=True),
        Field("tails", "text", "Other side", "No", required=True),
    )

    async def press(self):
        self.show(text=random.choice([self.settings["heads"], self.settings["tails"]]))
```

`soundboard actions coin.flip` shows whether it loaded (a broken plug-in is listed with the reason). A running server
needs `soundboard restart`, or the editor's button for reloading plug-ins. `plugins/dice/` is a fuller example, and
everything else (background work, live keys, checking settings) is in [docs/PLUGINS.md](docs/PLUGINS.md).

## Working on the code

Python 3.12+, only the standard library and `requirements.txt`. Tests:
`.venv\Scripts\python.exe -B -m pytest tests -q`. Tests and experiments must never send real key presses, search the
network, play on real speakers or touch the USB deck; setting `SOUNDBOARD_NO_DECK=1` and `SOUNDBOARD_SILENT=1` runs
the server without deck and sound.
